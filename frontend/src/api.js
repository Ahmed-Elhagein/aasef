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
