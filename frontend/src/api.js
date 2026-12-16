const BASE = import.meta.env.VITE_API_URL || "";
let token = typeof sessionStorage !== "undefined" ? sessionStorage.getItem("aasef_token") : null;

export function setToken(t) {
  token = t;
  if (t) sessionStorage.setItem("aasef_token", t);
  else sessionStorage.removeItem("aasef_token");
}
export const hasToken = () => !!token;

export async function api(path, { method = "GET", body, form, blob, file } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload;
  if (file) { payload = new FormData(); payload.append("file", file); }   // browser sets the multipart boundary
  else if (form) { headers["Content-Type"] = "application/x-www-form-urlencoded"; payload = new URLSearchParams(form).toString(); }
  else if (body) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const r = await fetch(`${BASE}/api${path}`, { method, headers, body: payload });
  if (r.status === 401 && !path.startsWith("/auth/login")) {
    setToken(null);
    window.dispatchEvent(new Event("aasef-logout"));
  }
  if (!r.ok) {
    let msg;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : (j.detail || []).map((d) => d.msg).join("; ");
    } catch { /* not json */ }
    throw new Error(msg || `Request failed (${r.status})`);
  }
  return blob ? r.blob() : r.json();
}

export const qs = (o) =>
  new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null)).toString();

export async function download(path, filename) {
  const b = await api(path, { blob: true });
  const url = URL.createObjectURL(b); const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// Server-Sent Events over fetch, so the sign-in token travels in the Authorization header (EventSource
// cannot send headers, and a token in the URL ends up in logs). Reconnects after a dropped connection.
export function subscribe(path, onEvent, onState = () => {}) {
  const ctl = new AbortController();
  let retry = 3000;
  (async function run() {
    while (!ctl.signal.aborted) {
      try {
        onState("connecting");
        const r = await fetch(`${BASE}/api${path}`, { headers: token ? { Authorization: `Bearer ${token}`, Accept: "text/event-stream" } : {}, signal: ctl.signal });
        if (r.status === 401) { setToken(null); window.dispatchEvent(new Event("aasef-logout")); return; }
        if (!r.ok || !r.body) throw new Error(`Stream failed (${r.status})`);
        onState("open");
        const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
        let buf = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buf += value.replace(/\r\n/g, "\n");
          let i;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const block = buf.slice(0, i); buf = buf.slice(i + 2);
            let type = "message"; const data = [];
            for (const line of block.split("\n")) {
              if (line.startsWith("event:")) type = line.slice(6).trim();
              else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
              else if (line.startsWith("retry:")) retry = Number(line.slice(6)) || retry;
            }
            if (data.length) { try { onEvent(type, JSON.parse(data.join("\n"))); } catch { /* ignore a malformed message */ } }
          }
        }
      } catch (e) {
        if (ctl.signal.aborted) return;
      }
      onState("reconnecting");
      await new Promise((res) => setTimeout(res, retry));
    }
  })();
  return () => ctl.abort();
}
