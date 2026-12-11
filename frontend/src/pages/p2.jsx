import { Fragment, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, qs } from "../api";
import { useAuth } from "../auth.jsx";
import { Async, Badge, Card, Empty, ErrorNote, PageHead, Pager, TimeChart, fmt, label, mergeSeries, num, useApi } from "../ui.jsx";
import { ExportButton } from "./p5.jsx";

const COLORS = ["#2463eb", "#0f9d91", "#b7791f", "#ba3544", "#5b45b0", "#5f6f82"];
const MODEL_CH = ["Power", "GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"];
const day = (iso) => iso.slice(0, 10);
const addDays = (iso, n) => new Date(new Date(iso).getTime() + n * 864e5).toISOString().slice(0, 10);

export function Signals() {
  const ov = useApi("/overview");
  const cat = useApi("/signals/catalog");
  const [sel, setSel] = useState(["GearOilTemp"]);
  const [withModel, setWithModel] = useState(true);
  const end0 = ov.data ? day(ov.data.asset.data_end) : "";
  const [range, setRange] = useState(null);
  const r = range || (end0 ? { start: addDays(end0, -45), end: end0 } : null);
  const [draft, setDraft] = useState(null);
  const d = draft || r;
  const path = r && sel.length ? `/signals?${qs({ names: sel.join(","), start: r.start, end: addDays(r.end, 1), with_model: withModel })}` : null;
  const sig = useApi(path);
  const toggle = (n) => setSel((s) => (s.includes(n) ? s.filter((x) => x !== n) : s.length < 4 ? [...s, n] : s));

  return (
    <>
      <PageHead title="Signal analysis" sub="Compare measured signals with what a healthy turbine would show in the same conditions.">
        {r && sel.length > 0 && <ExportButton key={path} kind="signals_csv" params={{ names: sel, start: r.start, end: addDays(r.end, 1), with_model: withModel }} />}
      </PageHead>
      <div className="stack">
        <Card>
          <Async state={cat}>{(c) => (
            <>
              <h3>Signals (up to 4)</h3>
              <div className="chips" role="group" aria-label="Signals">
                {c.map((s) => <button key={s.name} className="chip" aria-pressed={sel.includes(s.name)} onClick={() => toggle(s.name)}>{label(s.name)}</button>)}
              </div>
            </>)}</Async>
          {d && (
            <div className="row" style={{ marginTop: 16 }}>
              <div className="field"><label htmlFor="s">From</label><input id="s" type="date" value={d.start} onChange={(e) => setDraft({ ...d, start: e.target.value })} /></div>
              <div className="field"><label htmlFor="e">To</label><input id="e" type="date" value={d.end} onChange={(e) => setDraft({ ...d, end: e.target.value })} /></div>
              <label className="check">
                <input type="checkbox" checked={withModel} onChange={(e) => setWithModel(e.target.checked)} />Show healthy-turbine expectation
              </label>
              <button className="btn" onClick={() => draft && setRange(draft)} disabled={!draft || draft.start > draft.end}>Apply period</button>
            </div>)}
        </Card>
        {!sel.length && <Empty title="Choose a signal">Select at least one signal above to draw it.</Empty>}
        {sel.length > 0 && <Async state={sig}>{(s) => sel.map((n, i) => {
          const hasModel = withModel && MODEL_CH.includes(n);
          const data = mergeSeries(s.series, hasModel ? [n, `${n}.expected`] : [n]);
          const z = hasModel ? mergeSeries(s.series, [`${n}.z_smooth`]) : [];
          const unit = s.series[n]?.unit;
          return (
            <Card key={n} title={`${label(n)}${unit ? ` (${unit})` : ""}`}>
              <TimeChart data={data} unit={unit} lines={[{ key: n, name: "Measured", color: COLORS[i % 6] }, ...(hasModel ? [{ key: `${n}.expected`, name: "Expected when healthy", color: "#5f6f82", dash: "5 4" }] : [])]} />
              {hasModel && <><h3 style={{ marginTop: 14 }}>Deviation from expectation (smoothed, in standard deviations)</h3>
                <TimeChart height={140} data={z} lines={[{ key: `${n}.z_smooth`, name: "Deviation", color: "#ba3544" }]} /></>}
            </Card>);
        })}</Async>}
        <p className="small muted">Expectation lines exist for operating hours only (wind above 4 m/s and power produced).</p>
      </div>
    </>
  );
}

export function Alerts() {
  const [sp, setSp] = useSearchParams();
  const f = { status: sp.get("status") || "", severity: sp.get("severity") || "", channel: sp.get("channel") || "", page: Number(sp.get("page") || 1) };
  const set = (k, v) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); if (k !== "page") n.delete("page"); setSp(n); };
  const list = useApi(`/alerts?${qs({ ...f, page_size: 20 })}`);
  const sel = (k, opts) => (
    <div className="field"><label htmlFor={k}>{k === "channel" ? "Signal" : k[0].toUpperCase() + k.slice(1)}</label>
      <select id={k} value={f[k]} onChange={(e) => set(k, e.target.value)}><option value="">All</option>
        {opts.map((o) => <option key={o} value={o}>{k === "channel" ? label(o) : o}</option>)}</select></div>);
  return (
    <>
      <PageHead title="Alerts" sub="Periods when a signal stayed away from the healthy-turbine expectation.">
        <ExportButton key={sp.toString()} kind="alerts_csv" params={{ status: f.status, severity: f.severity, channel: f.channel }} />
      </PageHead>
      <Card>
        <div className="row">
          {sel("status", ["open", "investigating", "acknowledged", "dismissed"])}
          {sel("severity", ["high", "medium", "low"])}
          {sel("channel", MODEL_CH)}
        </div>
        <Async state={list}>{(d) => d.items.length === 0 ? <Empty title="No alerts match these filters">Clear a filter to see more.</Empty> : (
          <>
            <div className="tablewrap" style={{ marginTop: 12 }}><table className="cards"><thead><tr><th>Alert</th><th>Severity</th><th>Signal</th><th>Started</th><th>Duration</th><th>Measured vs expected</th><th>Status</th></tr></thead>
              <tbody>{d.items.map((a) => (
                <tr key={a.id}><td data-label="Alert"><Link to={`/alerts/${a.id}`}>{a.id}</Link></td><td data-label="Severity"><Badge kind={a.severity} /></td><td data-label="Signal">{label(a.primary_channel)}</td>
                  <td data-label="Started">{fmt(a.start)}</td><td data-label="Duration">{num(a.span_hours, 0)} h</td><td data-label="Measured vs expected">{a.evidence.actual} / {a.evidence.expected} {a.evidence.unit}</td><td data-label="Status"><Badge kind={a.status} /></td></tr>))}</tbody></table></div>
            <Pager page={d.page} total={d.total} size={d.page_size} onPage={(p) => set("page", String(p))} />
          </>)}</Async>
      </Card>
    </>
  );
}

export function AlertDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canEdit } = useAuth();
  const a = useApi(`/alerts/${id}`);
  const d = a.data;
  const ch = d?.primary_channel;
  const sig = useApi(d ? `/signals?${qs({ names: ch, start: d.window.start, end: d.window.end, with_model: true })}` : null);
  const [status, setStatus] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const data = useMemo(() => (sig.data ? mergeSeries(sig.data.series, [ch, `${ch}.expected`]) : []), [sig.data, ch]);
  const z = useMemo(() => (sig.data ? mergeSeries(sig.data.series, [`${ch}.z_smooth`]) : []), [sig.data, ch]);

  async function save() {
    setBusy(true); setErr(null);
    try { await api(`/alerts/${id}`, { method: "PATCH", body: { status } }); a.reload(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function investigate() {
    setBusy(true); setErr(null);
    try { const i = await api("/investigations", { method: "POST", body: { title: `${label(ch)} deviation (${id})`, alert_id: id, priority: d.severity } }); nav(`/investigations/${i.id}`); }
    catch (e) { setErr(e.message); setBusy(false); }
  }
  return (
    <>
      <p className="small"><Link to="/alerts">Back to alerts</Link></p>
      <Async state={a}>{() => (
        <div className="stack">
          <PageHead title={`${d.id}: ${label(ch)}`} sub={`${fmt(d.start)} to ${fmt(d.end)}, ${num(d.span_hours, 0)} hours`}>
            <Badge kind={d.severity} /><Badge kind={d.status} />
          </PageHead>
          <ErrorNote error={err} />
          <div className="note">{d.explanation.summary}</div>
          <Card title={`${label(ch)} around the alert`}>
            <Async state={sig}>{() => (<>
              <TimeChart data={data} unit={sig.data.series[ch]?.unit} lines={[{ key: ch, name: "Measured", color: "#2463eb" }, { key: `${ch}.expected`, name: "Expected when healthy", color: "#5f6f82", dash: "5 4" }]} />
              <h3 style={{ marginTop: 14 }}>Deviation (standard deviations)</h3>
              <TimeChart height={140} data={z} lines={[{ key: `${ch}.z_smooth`, name: "Deviation", color: "#ba3544" }]} /></>)}</Async>
          </Card>
          <div className="grid g2">
            <Card title="Evidence">
              <dl className="kv">
                <dt>Measured at peak</dt><dd>{d.evidence.actual} {d.evidence.unit}</dd>
                <dt>Expected when healthy</dt><dd>{d.evidence.expected} {d.evidence.unit}</dd>
                <dt>Difference</dt><dd>{d.evidence.residual > 0 ? "+" : ""}{d.evidence.residual} {d.evidence.unit}</dd>
                {Object.entries(d.explanation.operating_context_at_peak).map(([k, v]) => <Fragment key={k}><dt>{label(k)} at peak</dt><dd>{num(v, 1)}</dd></Fragment>)}
              </dl>
              <h3 style={{ marginTop: 14 }}>Signals that deviated</h3>
              <table><thead><tr><th>Signal</th><th>Peak deviation</th><th>At</th></tr></thead>
                <tbody>{Object.entries(d.channels_detail).map(([c, v]) => <tr key={c}><td>{label(c)}</td><td>{v.peak_z > 0 ? "+" : ""}{v.peak_z}</td><td>{fmt(v.peak_time)}</td></tr>)}</tbody></table>
            </Card>
            <Card title="What the healthy expectation depends on">
              {d.explanation.model_drivers.length === 0 ? <p className="muted">No driver information for this alert.</p> : (<>
                <p className="muted small">The inputs the healthy-turbine model relies on most for this signal, with their values at the peak. This shows how the expectation is formed, not what caused the deviation.</p>
                <table><thead><tr><th>Input</th><th>Value at peak</th><th>Weight in the model</th></tr></thead>
                  <tbody>{(() => { const mx = Math.max(...d.explanation.model_drivers.map((x) => x.importance)) || 1;
                    return d.explanation.model_drivers.map((x) => <tr key={x.feature}><td>{x.label}</td><td>{num(x.value, 1)}</td>
                      <td style={{ width: "40%" }}><div className="bar" aria-label={`weight ${x.importance}`}><i style={{ width: `${Math.max(4, (x.importance / mx) * 100)}%` }} /></div></td></tr>); })()}</tbody></table></>)}
            </Card>
            <Card title="Before you act">
              <ul style={{ margin: 0, paddingLeft: 18 }}>{d.explanation.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
              {d.investigations.length > 0 && <p style={{ marginTop: 12 }}>Investigations: {d.investigations.map((i) => <Link key={i} to={`/investigations/${i}`} style={{ marginRight: 8 }}>#{i}</Link>)}</p>}
              <div className="row" style={{ marginTop: 16 }}>
                <Link className="btn secondary" to={`/assistant?alert=${d.id}`}>Ask the maintenance assistant</Link>
                {canEdit && <button className="btn" onClick={investigate} disabled={busy}>Start investigation</button>}
              </div>
              {canEdit && (
                <div className="row" style={{ marginTop: 16 }}>
                  <div className="field"><label htmlFor="st">Alert status</label>
                    <select id="st" value={status || d.status} onChange={(e) => setStatus(e.target.value)}>
                      {["open", "investigating", "acknowledged", "dismissed"].map((s) => <option key={s}>{s}</option>)}</select></div>
                  <button className="btn secondary" onClick={save} disabled={busy || !status || status === d.status}>Save status</button>
                </div>)}
            </Card>
          </div>
        </div>)}</Async>
    </>
  );
}
