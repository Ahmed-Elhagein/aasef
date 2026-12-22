import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, subscribe } from "../api";
import { useAuth } from "../auth.jsx";
import { Badge, Card, Empty, ErrorNote, PageHead, TimeChart, fmt, label, num, useApi } from "../ui.jsx";

const CH = ["Power", "GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"];
const unitOf = (ch) => (ch === "Power" ? "kW" : "degC");
const KEEP = 432;                                       // 3 days of 10-minute readings
const WINDOWS = [[36, "6 h"], [144, "24 h"], [432, "3 days"]];
const SPEEDS = [[0.1, "10 records a second"], [0.5, "2 records a second"], [1, "1 record a second"], [2, "1 record every 2 s"], [5, "1 record every 5 s"], [600, "Real time (1 record every 10 min)"]];
const STATUS = { ok: ["low", "Normal"], watch: ["medium", "Watch"], alert: ["high", "Alert"], warming_up: ["", "Warming up"], not_scored: ["", "Not scored"] };
const STATE = { idle: "Not started", warming_up: "Loading history", running: "Live", finished: "Finished", stopped: "Stopped", failed: "Failed" };
const hhmm = (t) => (t ? `${t.slice(5, 10)} ${t.slice(11, 16)}` : "");
const addDays = (iso, n) => new Date(new Date(iso).getTime() + n * 864e5).toISOString().slice(0, 10);

export function Live() {
  const { canEdit } = useAuth();
  const [conn, setConn] = useState("connecting");
  const [status, setStatus] = useState(null);
  const [readings, setReadings] = useState([]);
  const [alerts, setAlerts] = useState({});
  const [ch, setCh] = useState("GearOilTemp");
  const [win, setWin] = useState(144);

  useEffect(() => subscribe("/stream/events", (type, m) => {
    if (type === "snapshot") {
      setStatus(m.status); setReadings(m.readings.slice(-KEEP));
      setAlerts(Object.fromEntries(m.alerts.map((a) => [a.id, a])));
    } else if (type === "reading") {
      setReadings((r) => (r.length >= KEEP ? [...r.slice(r.length - KEEP + 1), m] : [...r, m]));
      setStatus((s) => s && { ...s, last_timestamp: m.t, processed: (s.processed || 0) + 1 });
    } else if (type === "alert") {
      setAlerts((a) => ({ ...a, [m.alert.id]: m.alert }));
    } else if (type === "status") {
      setStatus(m.status);
      if (m.status.state === "warming_up") { setReadings([]); setAlerts({}); }
    }
  }, setConn), []);

  const last = readings[readings.length - 1];
  const data = useMemo(() => readings.slice(-win).map((r) => {
    const c = r.channels[ch];
    return { t: r.t, actual: c.actual, expected: c.expected, z: c.z_smooth, hi: c.threshold, lo: -c.threshold };
  }), [readings, ch, win]);
  const alertList = Object.values(alerts).sort((a, b) => (a.start < b.start ? 1 : -1));
  const live = status && ["running", "warming_up"].includes(status.state);

  return (
    <>
      <PageHead title="Live monitoring" sub="Each new 10-minute reading is scored by the healthy-turbine models as it arrives.">
        <Badge kind={conn === "open" ? (live ? "low" : "") : "medium"}>{conn === "open" ? (live ? "Connected, live" : "Connected") : conn === "connecting" ? "Connecting..." : "Reconnecting..."}</Badge>
      </PageHead>
      <div className="stack">
        {canEdit && <Controls status={status} />}
        {status && (
          <Card>
            <dl className="kv">
              <dt>Stream</dt><dd><Badge kind={status.state === "running" ? "open" : status.state === "failed" ? "high" : ""}>{STATE[status.state] || status.state}</Badge>
                {status.config?.source && status.config.source !== "idle" && <span className="muted small"> &nbsp;{sourceText(status.config)}</span>}</dd>
              <dt>Latest reading</dt><dd>{fmt(status.last_timestamp)}</dd>
              <dt>Readings scored</dt><dd>{num(status.processed, 0)}{status.config?.records ? ` of ${num(status.config.records, 0)}` : ""}{status.skipped ? ` (${status.skipped} rejected)` : ""}</dd>
              <dt>Live alerts open</dt><dd>{alertList.filter((a) => a.state === "active").length}</dd>
            </dl>
            <ErrorNote error={status.error} />
          </Card>)}

        {!last ? (
          <Card><Empty title="No live readings yet">{canEdit ? "Start a stream above. Readings and model results appear here as they arrive." : "An engineer or administrator starts the stream. Results appear here as soon as it runs."}</Empty></Card>
        ) : (
          <>
            <div className="livegrid" role="group" aria-label="Signals">
              {CH.map((c) => <ChannelTile key={c} name={c} r={last.channels[c]} selected={c === ch} onClick={() => setCh(c)} />)}
            </div>
            <p className="muted small" style={{ margin: 0 }}>At {fmt(last.t)}: wind {num(last.inputs.WindSpeed)} m/s, power {num(last.inputs.Power, 0)} kW, ambient {num(last.inputs.EnvirTemp)} degC.
              {!last.operating && " The turbine is not operating (wind at or below 4 m/s or no power), so the models do not score this reading."}</p>
            <Card title={`${label(ch)}: measured and expected (${unitOf(ch)})`} action={
              <div className="chips" role="group" aria-label="Window">
                {WINDOWS.map(([n, t]) => <button key={n} className="chip" aria-pressed={win === n} onClick={() => setWin(n)}>{t}</button>)}
              </div>}>
              <TimeChart data={data} unit={unitOf(ch)} tickFmt={hhmm} lines={[{ key: "actual", name: "Measured", color: "#2463eb" }, { key: "expected", name: "Expected when healthy", color: "#5f6f82", dash: "5 4" }]} />
              <h3 style={{ marginTop: 14 }}>Deviation from expectation (smoothed, in standard deviations) and alert threshold</h3>
              <TimeChart height={170} data={data} tickFmt={hhmm} lines={[{ key: "z", name: "Deviation", color: "#ba3544" }, { key: "hi", name: "Threshold", color: "#b7791f", dash: "3 3", w: 1 }, { key: "lo", name: "Threshold (below)", color: "#b7791f", dash: "3 3", w: 1 }]} />
            </Card>
          </>
        )}

        <Card title="Live alerts">
          {alertList.length === 0 ? <p className="muted">No live alerts. An alert opens when a deviation stays beyond its threshold for at least 3 hours.</p> : (
            <div className="tablewrap"><table><thead><tr><th>Alert</th><th>Started</th><th>Raised at</th><th>Signal</th><th>Peak</th><th>Severity</th><th>State</th></tr></thead>
              <tbody>{alertList.map((a) => (
                <tr key={a.id}>
                  <td>{status?.config?.save_alerts ? <Link to={`/alerts/${a.id}`}>{a.id}</Link> : a.id}</td><td>{fmt(a.start)}</td><td>{fmt(a.detected_at)}</td>
                  <td>{label(a.primary_channel)}{Object.keys(a.channels).length > 1 ? ` +${Object.keys(a.channels).length - 1}` : ""}</td>
                  <td>{a.evidence ? `${num(a.evidence.actual)} vs ${num(a.evidence.expected)} ${a.evidence.unit}` : "-"}</td>
                  <td><Badge kind={a.severity} /></td><td><Badge kind={a.state === "active" ? "open" : "closed"}>{a.state === "active" ? "Active" : "Ended"}</Badge></td>
                </tr>))}</tbody></table></div>)}
          <p className="small muted" style={{ marginTop: 10 }}>Alerts are statistical deviations from a healthy baseline, not confirmed faults.
            {status?.config?.save_alerts ? " This stream also writes its alerts to the alert register." : " Replayed alerts stay on this screen; they are not added to the alert register."}</p>
        </Card>
      </div>
    </>
  );
}

function sourceText(c) {
  if (c.source === "ingest") return "receiving readings from an external system";
  const what = c.source === "import" ? "imported dataset" : "stored history";
  return `replaying ${what} from ${fmt(c.start).slice(0, 10)}, ${SPEEDS.find((s) => s[0] === c.interval_s)?.[1] || `1 record every ${c.interval_s} s`}`;
}

function ChannelTile({ name, r, selected, onClick }) {
  const [kind, text] = STATUS[r.status] || ["", r.status];
  const share = r.z_smooth == null ? 0 : Math.min(1, Math.abs(r.z_smooth) / r.threshold);
  return (
    <button className={`card livetile ${selected ? "sel" : ""} st-${r.status}`} aria-pressed={selected} onClick={onClick}>
      <b className="nm">{label(name)}</b>
      <div className="lvrow"><div className="lv">{r.actual == null ? "-" : num(r.actual)} <span>{unitOf(name)}</span></div><Badge kind={kind}>{text}</Badge></div>
      <div className="muted small">Expected {r.expected == null ? "-" : num(r.expected)} {unitOf(name)}</div>
      <div className="bar" style={{ marginTop: 8 }} aria-hidden="true"><i style={{ width: `${share * 100}%`, background: share >= 1 ? "var(--danger)" : share >= 0.75 ? "var(--amber)" : "var(--teal)" }} /></div>
      <div className="muted small">Deviation {r.z_smooth == null ? "-" : `${r.z_smooth > 0 ? "+" : ""}${num(r.z_smooth, 2)}`} of threshold {num(r.threshold, 2)}</div>
    </button>
  );
}

function Controls({ status }) {
  const ov = useApi("/overview");
  const ds = useApi("/imports");
  const [f, setF] = useState({ source: "replay", start: "", dataset_id: "", interval_s: 1, save_alerts: false });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const init = useRef(false);
  useEffect(() => {
    if (!init.current && ov.data) { init.current = true; setF((x) => (x.start ? x : { ...x, start: addDays(ov.data.asset.data_end.slice(0, 10), -30) })); }
  }, [ov.data]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : k === "interval_s" ? Number(e.target.value) : e.target.value });
  const running = status && ["running", "warming_up"].includes(status.state);

  async function go(path, body) {
    setErr(null); setBusy(true);
    try { await api(path, { method: "POST", body }); } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  function start(e) {
    e.preventDefault();
    const body = { source: f.source, interval_s: f.interval_s, save_alerts: f.source === "ingest" ? true : f.save_alerts };
    if (f.source !== "ingest" && f.start) body.start = f.start;
    if (f.source === "import") body.dataset_id = f.dataset_id;
    if (running && status.config?.source === "ingest") {
      if (!window.confirm("The stream is receiving real readings from an external system. Starting a new stream stops receiving them. Continue?")) return;
      body.replace = true;
    }
    go("/stream/start", body);
  }
  return (
    <Card title="Stream">
      <ErrorNote error={err} />
      <form className="row" onSubmit={start}>
        <div className="field"><label htmlFor="src">Readings from</label>
          <select id="src" value={f.source} onChange={set("source")}>
            <option value="replay">Stored history (replay)</option>
            <option value="import">An imported dataset (replay)</option>
            <option value="ingest">An external system (live push)</option>
          </select></div>
        {f.source === "import" && <div className="field"><label htmlFor="ds">Dataset</label>
          <select id="ds" value={f.dataset_id} onChange={set("dataset_id")} required>
            <option value="">Choose...</option>
            {(ds.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select></div>}
        {f.source !== "ingest" && <>
          <div className="field"><label htmlFor="from">Start from</label><input id="from" type="date" value={f.start} onChange={set("start")} /></div>
          <div className="field"><label htmlFor="spd">Speed</label>
            <select id="spd" value={f.interval_s} onChange={set("interval_s")}>{SPEEDS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></div>
          <label className="check"><input type="checkbox" checked={f.save_alerts} onChange={set("save_alerts")} />Add alerts to the alert register</label>
        </>}
        <button className="btn" disabled={busy || (f.source === "import" && !f.dataset_id)}>{running ? "Restart" : "Start"}</button>
        <button type="button" className="btn secondary" disabled={busy || !running} onClick={() => go("/stream/stop")}>Stop</button>
      </form>
      {f.source === "ingest" && <p className="small muted" style={{ marginTop: 12 }}>After starting, send readings to <code>POST /api/stream/readings</code> with an engineer token, for example
        <code> {"{\"readings\": [{\"timestamp\": \"2026-12-16T10:00\", \"values\": {\"WindSpeed\": 8.2, \"Power\": 410, \"GearOilTemp\": 52.1}}]}"}</code>.
        Alerts from this source are added to the alert register.</p>}
    </Card>
  );
}
