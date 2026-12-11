import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, download, qs } from "../api";
import { useAuth } from "../auth.jsx";
import { Async, Badge, Card, Empty, ErrorNote, Kpi, PageHead, TimeChart, fmt, label, mergeSeries, num, pct, useApi } from "../ui.jsx";

const MODEL_CH = ["Power", "GearOilTemp", "GearBearTemp", "GenWindingTemp", "GenBearTemp"];
const UNIT_LABEL = { power: "Power unit", wind: "Wind speed unit", temp: "Temperature unit" };
const size = (b) => (b == null ? "-" : b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(1)} KB` : `${(b / 1048576).toFixed(1)} MB`);

/* ------------------------------------------------------------------ export button used on several screens */
export function ExportButton({ kind, params, children = "Export CSV", className = "btn secondary" }) {
  const [state, setState] = useState(null);
  async function go() {
    setState({ busy: true });
    try { const e = await api("/exports", { method: "POST", body: { kind, params } }); setState({ ok: e.id }); }
    catch (x) { setState({ err: x.message }); }
  }
  return (
    <span className="exportbtn">
      <button className={className} onClick={go} disabled={state?.busy}>{state?.busy ? "Starting..." : children}</button>
      {state?.ok && <span className="small" role="status">Export started. <Link to="/exports">See Exports</Link></span>}
      {state?.err && <span className="small err-text" role="alert">{state.err}</span>}
    </span>
  );
}

/* ------------------------------------------------------------------ CSV import wizard */
const STEPS = ["Choose file", "Map columns", "Review and import"];

export function ImportWizard() {
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [pv, setPv] = useState(null);
  const [map, setMap] = useState({});
  const [opt, setOpt] = useState({ name: "", units: { power: "kW", wind: "m/s", temp: "degC" }, timestamp_format: "", dayfirst: false });
  const [check, setCheck] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);

  async function pick(file) {
    if (!file) return;
    setErr(null); setBusy(true);
    try {
      const p = await api("/imports/preview", { method: "POST", file });
      setPv(p); setMap(p.suggested_mapping); setCheck(null);
      setOpt((o) => ({ ...o, name: p.filename.replace(/\.(csv|tsv|txt)$/i, "") }));
      setStep(1);
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }

  const problems = useMemo(() => {
    if (!pv) return [];
    const out = pv.fields.filter((f) => f.required && !map[f.name]).map((f) => `${f.label} is required.`);
    const used = {};
    Object.entries(map).forEach(([k, c]) => { if (c) (used[c] = used[c] || []).push(k); });
    Object.entries(used).filter(([, ks]) => ks.length > 1).forEach(([c]) => out.push(`Column "${c}" is mapped more than once.`));
    if (!opt.name.trim()) out.push("Give the dataset a name.");
    return out;
  }, [pv, map, opt.name]);

  const body = (dry) => ({ token: pv.token, name: opt.name.trim(), filename: pv.filename, mapping: map, units: opt.units,
    timestamp_format: opt.timestamp_format.trim() || null, dayfirst: opt.dayfirst, dry_run: dry });

  async function review() {
    setErr(null); setBusy(true);
    try { setCheck(await api("/imports", { method: "POST", body: body(true) })); setStep(2); }
    catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  async function commit() {
    setErr(null); setBusy(true);
    try { const d = await api("/imports", { method: "POST", body: body(false) }); nav(`/datasets/imports/${d.id}`); }
    catch (x) { setErr(x.message); setBusy(false); }
  }
  const prof = (c) => pv?.profiles.find((p) => p.name === c);

  return (
    <>
      <p className="small"><Link to="/datasets">Back to datasets</Link></p>
      <PageHead title="Import SCADA data from CSV" sub="Bring 10-minute (or faster) SCADA records from any export, map the columns onto AASEF signals and score them with the trained models." />
      <ol className="stepper" aria-label="Import steps">
        {STEPS.map((s, i) => <li key={s} aria-current={i === step ? "step" : undefined} className={i < step ? "done" : ""}><span>{i + 1}</span>{s}</li>)}
      </ol>
      <div className="stack">
        <ErrorNote error={err} />

        {step === 0 && (
          <Card>
            <label htmlFor="csv" className={`dropzone ${drag ? "over" : ""}`}
              onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files[0]); }}>
              <b>{busy ? "Reading the file..." : "Drop a CSV file here or choose one"}</b>
              <span className="muted small">CSV, TSV or TXT with a header row, up to 100 MB. Separators (comma, semicolon, tab) and decimal commas are detected automatically.</span>
              <input id="csv" type="file" accept=".csv,.tsv,.txt,text/csv" className="visually-hidden" onChange={(e) => { pick(e.target.files[0]); e.target.value = ""; }} disabled={busy} />
              <span className="btn secondary sm" aria-hidden="true">Choose file</span>
            </label>
            <p className="small muted" style={{ marginTop: 12 }}>You need at least a timestamp, wind speed and active power. Each healthy-turbine model runs only when all of its inputs are present; the review step shows which ones will run.</p>
          </Card>)}

        {step === 1 && pv && (<>
          <Card>
            <dl className="kv">
              <dt>File</dt><dd>{pv.filename}</dd>
              <dt>Rows</dt><dd>{num(pv.rows, 0)}</dd>
              <dt>Detected format</dt><dd>separator "{pv.delimiter}", decimal mark "{pv.decimal}"</dd>
            </dl>
          </Card>
          <Card title="Match each AASEF signal to a column in your file">
            <p className="muted small">Suggestions come from the column names. Check them against the sample values.</p>
            <div className="tablewrap"><table className="cards"><thead><tr><th>AASEF signal</th><th>Column in your file</th><th>Sample values</th></tr></thead>
              <tbody>{pv.fields.map((f) => {
                const p = prof(map[f.name]);
                return (
                  <tr key={f.name}>
                    <td data-label="AASEF signal"><b>{f.label}</b>{f.required && <span className="req"> required</span>}</td>
                    <td data-label="Column">
                      <select aria-label={`Column for ${f.label}`} value={map[f.name] || ""} onChange={(e) => setMap({ ...map, [f.name]: e.target.value })}>
                        <option value="">{f.required ? "Choose a column" : "Not in file"}</option>
                        {pv.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select></td>
                    <td data-label="Sample" className="muted small">{p ? <>{p.examples.join(", ") || "empty"}{f.name !== "Timestamps" && p.numeric_share < 0.9 && <span className="err-text"> {pct(p.numeric_share)} numeric</span>}</> : "-"}</td>
                  </tr>);
              })}</tbody></table></div>
          </Card>
          <Card title="Units and timestamps">
            <div className="row">
              {Object.entries(pv.unit_options).map(([k, opts]) => (
                <div className="field" key={k}><label htmlFor={`u-${k}`}>{UNIT_LABEL[k]}</label>
                  <select id={`u-${k}`} value={opt.units[k]} onChange={(e) => setOpt({ ...opt, units: { ...opt.units, [k]: e.target.value } })}>
                    {opts.map((o) => <option key={o}>{o}</option>)}</select></div>))}
            </div>
            <div className="row" style={{ marginTop: 14 }}>
              <div className="field"><label htmlFor="tf">Timestamp format (optional)</label>
                <input id="tf" placeholder="Automatic, or for example %d/%m/%Y %H:%M" value={opt.timestamp_format} onChange={(e) => setOpt({ ...opt, timestamp_format: e.target.value })} /></div>
              <label className="check"><input type="checkbox" checked={opt.dayfirst} onChange={(e) => setOpt({ ...opt, dayfirst: e.target.checked })} />Day comes before month</label>
            </div>
            <div className="field" style={{ marginTop: 14, maxWidth: 420 }}><label htmlFor="nm">Dataset name</label>
              <input id="nm" required maxLength={200} value={opt.name} onChange={(e) => setOpt({ ...opt, name: e.target.value })} /></div>
          </Card>
          {problems.length > 0 && <div className="note warn" role="status"><ul className="tight">{problems.map((p) => <li key={p}>{p}</li>)}</ul></div>}
          <div className="row actions">
            <button className="btn secondary" onClick={() => { setStep(0); setPv(null); }}>Choose another file</button>
            <button className="btn" onClick={review} disabled={busy || problems.length > 0}>{busy ? "Checking..." : "Check the data"}</button>
          </div>
        </>)}

        {step === 2 && check && (<>
          <div className="grid g4">
            <Kpi label="Usable 10-minute records" value={num(check.quality.rows_usable, 0)} note={`${num(check.quality.rows_in_file, 0)} rows in the file`} />
            <Kpi label="Period" value={`${check.quality.start.slice(0, 10)}`} note={`to ${check.quality.end.slice(0, 10)}`} />
            <Kpi label="Gaps over 10 minutes" value={num(check.quality.gaps_over_10min, 0)} note={`${check.quality.duplicate_timestamps} duplicate timestamps removed`} />
            <Kpi label="Operating share" value={pct(check.quality.operating_share)} note="Wind above cut-in with power produced" />
          </div>
          {check.quality.notes.map((n) => <div className="note" key={n}>{n}</div>)}
          <div className="grid g2">
            <Card title="Signals read from the file">
              <div className="tablewrap"><table className="cards"><thead><tr><th>Signal</th><th>Column</th><th>Read as numbers</th><th>Out of range</th><th>Missing</th></tr></thead>
                <tbody>{Object.entries(check.quality.fields).map(([k, v]) => <tr key={k}><td data-label="Signal">{label(k)}</td><td data-label="Column">{v.column}</td><td data-label="Numeric">{pct(v.parsed_share)}</td><td data-label="Out of range">{num(v.out_of_range, 0)}</td><td data-label="Missing">{pct(v.missing_share)}</td></tr>)}</tbody></table></div>
              <p className="small muted" style={{ marginTop: 8 }}>Out-of-range values (for example negative wind or temperatures above sensor limits) are treated as missing.</p>
            </Card>
            <Card title="Healthy-turbine models">
              <ChannelTable scoring={check.scoring} />
            </Card>
          </div>
          <div className="row actions">
            <button className="btn secondary" onClick={() => setStep(1)}>Back to mapping</button>
            <button className="btn" onClick={commit} disabled={busy}>{busy ? "Importing..." : "Import dataset"}</button>
          </div>
        </>)}
      </div>
    </>
  );
}

function ChannelTable({ scoring }) {
  return (
    <div className="tablewrap"><table className="cards"><thead><tr><th>Model</th><th>Result</th><th>Alert events</th></tr></thead>
      <tbody>{Object.entries(scoring.channels).map(([c, v]) => (
        <tr key={c}><td data-label="Model">{label(c)}</td>
          <td data-label="Result">{v.scored ? <>Scored {num(v.rows, 0)} records, average error {num(v.mae, 2)}</> : <span className="muted">Not run. {v.reason}.</span>}</td>
          <td data-label="Events">{v.scored ? v.events.length : "-"}</td></tr>))}</tbody></table></div>
  );
}

/* ------------------------------------------------------------------ imported dataset detail */
export function ImportDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canEdit } = useAuth();
  const ds = useApi(`/imports/${id}`);
  const [ch, setCh] = useState(null);
  const d = ds.data;
  const signals = d ? Object.keys(d.quality.fields) : [];
  const cur = ch || (d && (d.scored_channels[0] || signals[0]));
  const sig = useApi(d && cur ? `/imports/${id}/series?${qs({ name: cur })}` : null);
  const [err, setErr] = useState(null);
  const events = d ? Object.entries(d.scoring.channels).flatMap(([c, v]) => (v.events || []).map((e) => ({ ...e, channel: c }))).sort((a, b) => (a.start < b.start ? -1 : 1)) : [];

  async function remove() {
    if (!window.confirm(`Delete the imported dataset "${d.name}"? Its records and model results are removed. The original CSV on your computer is not affected.`)) return;
    try { await api(`/imports/${id}`, { method: "DELETE" }); nav("/datasets"); } catch (x) { setErr(x.message); }
  }
  return (
    <>
      <p className="small"><Link to="/datasets">Back to datasets</Link></p>
      <Async state={ds}>{() => (
        <div className="stack">
          <PageHead title={d.name} sub={`Imported ${fmt(d.created)} from ${d.filename}`}>
            <ExportButton kind="import_csv" params={{ dataset_id: d.id }}>Export with model results</ExportButton>
            {canEdit && <button className="btn danger" onClick={remove}>Delete</button>}
          </PageHead>
          <ErrorNote error={err} />
          <div className="grid g4">
            <Kpi label="10-minute records" value={num(d.rows, 0)} note={`${d.quality.start.slice(0, 10)} to ${d.quality.end.slice(0, 10)}`} />
            <Kpi label="Models run" value={`${d.scored_channels.length} of ${MODEL_CH.length}`} note={`Model version ${d.scoring.model_version}`} />
            <Kpi label="Alert events found" value={d.total_events} note="Deviations to review, not confirmed faults" />
            <Kpi label="Operating share" value={pct(d.quality.operating_share)} note={`${num(d.quality.gaps_over_10min, 0)} ${d.quality.gaps_over_10min === 1 ? "gap" : "gaps"} over 10 minutes`} />
          </div>
          <Card title="Signal against the healthy expectation" action={
            <select aria-label="Signal to show" value={cur || ""} onChange={(e) => setCh(e.target.value)} style={{ width: "auto" }}>
              {signals.map((s) => <option key={s} value={s}>{label(s)}</option>)}</select>}>
            <Async state={sig}>{(s) => {
              const hasModel = !!s.series[`${cur}.expected`];
              return (<>
                <TimeChart data={mergeSeries(s.series, hasModel ? [cur, `${cur}.expected`] : [cur])} unit={s.series[cur]?.unit}
                  lines={[{ key: cur, name: "Measured", color: "#2463eb" }, ...(hasModel ? [{ key: `${cur}.expected`, name: "Expected when healthy", color: "#5f6f82", dash: "5 4" }] : [])]} />
                {hasModel ? <><h3 style={{ marginTop: 14 }}>Deviation (standard deviations)</h3>
                  <TimeChart height={140} data={mergeSeries(s.series, [`${cur}.z_smooth`])} lines={[{ key: `${cur}.z_smooth`, name: "Deviation", color: "#ba3544" }]} /></>
                  : <p className="small muted">No healthy-turbine model ran for this signal.</p>}
              </>);
            }}</Async>
          </Card>
          <div className="grid g2">
            <Card title="Healthy-turbine models"><ChannelTable scoring={d.scoring} /></Card>
            <Card title="Column mapping">
              <dl className="kv">{Object.entries(d.mapping.columns).map(([k, c]) => <Fragment key={k}><dt>{k === "Timestamps" ? "Timestamp" : label(k)}</dt><dd>{c}</dd></Fragment>)}</dl>
              <p className="small muted" style={{ marginTop: 10 }}>Units: power {d.mapping.units.power}, wind {d.mapping.units.wind}, temperature {d.mapping.units.temp}.{d.mapping.timestamp_format ? ` Timestamp format ${d.mapping.timestamp_format}.` : ""}</p>
            </Card>
          </div>
          <Card title="Alert events in this dataset">
            {events.length === 0 ? <Empty title="No deviations found">No signal stayed away from its healthy expectation long enough to raise an event.</Empty> : (
              <div className="tablewrap"><table className="cards"><thead><tr><th>Signal</th><th>Severity</th><th>Started</th><th>Duration</th><th>Peak deviation</th></tr></thead>
                <tbody>{events.map((e, i) => <tr key={i}><td data-label="Signal">{label(e.channel)}</td><td data-label="Severity"><Badge kind={e.severity} /></td>
                  <td data-label="Started">{fmt(e.start)}</td><td data-label="Duration">{num(e.span_hours, 0)} h</td><td data-label="Peak">{e.peak_z > 0 ? "+" : ""}{e.peak_z} sd</td></tr>)}</tbody></table></div>)}
            <p className="small muted" style={{ marginTop: 10 }}>Events in imported data are kept with the dataset and do not enter the main alert list.</p>
          </Card>
        </div>)}</Async>
    </>
  );
}

export function ImportedList() {
  const { canEdit } = useAuth();
  const list = useApi("/imports");
  return (
    <Card title="Imported datasets">
      <Async state={list}>{(l) => l.length === 0 ? <Empty title="No imported datasets">{canEdit ? "Import a CSV export from a SCADA system to score new periods with the trained models." : "An engineer can import CSV exports from a SCADA system."}</Empty> : (
        <div className="tablewrap"><table className="cards"><thead><tr><th>Dataset</th><th>Period</th><th>Records</th><th>Models run</th><th>Alert events</th><th>Imported</th></tr></thead>
          <tbody>{l.map((d) => <tr key={d.id}><td data-label="Dataset"><Link to={`/datasets/imports/${d.id}`}>{d.name}</Link></td>
            <td data-label="Period">{d.start?.slice(0, 10)} to {d.end?.slice(0, 10)}</td><td data-label="Records">{num(d.rows, 0)}</td>
            <td data-label="Models run">{d.scored_channels.length}</td><td data-label="Events">{d.total_events}</td><td data-label="Imported">{fmt(d.created)}</td></tr>)}</tbody></table></div>)}</Async>
    </Card>
  );
}

/* ------------------------------------------------------------------ exports status screen */
const describe = (e) => {
  const p = e.params;
  if (e.kind === "alerts_csv") return Object.keys(p).length ? Object.entries(p).map(([k, v]) => `${k === "channel" ? "signal" : k}: ${k === "channel" ? label(v) : v}`).join(", ") : "All alerts";
  if (e.kind === "signals_csv") return `${p.names.map(label).join(", ")}, ${p.start.slice(0, 10)} to ${p.end.slice(0, 10)}${p.with_model ? ", with expectations" : ""}`;
  if (e.kind === "investigation_pdf") return `Investigation #${p.investigation_id}`;
  if (e.kind === "import_csv") return `Imported dataset ${p.dataset_id}`;
  return "";
};

export function Exports() {
  const list = useApi("/exports");
  const { reload } = list;
  const pending = (list.data || []).some((e) => e.status === "queued" || e.status === "running");
  useEffect(() => { if (!pending) return; const t = setInterval(reload, 2000); return () => clearInterval(t); }, [pending, reload]);
  const [err, setErr] = useState(null);

  async function remove(e) {
    try { await api(`/exports/${e.id}`, { method: "DELETE" }); reload(); } catch (x) { setErr(x.message); }
  }
  async function get(e) {
    try { await download(`/exports/${e.id}/download`, e.filename); } catch (x) { setErr(x.message); }
  }
  return (
    <>
      <PageHead title="Exports" sub="Files you requested. Large exports are prepared in the background; this page updates by itself." />
      <div className="stack">
        <NewExport onDone={reload} />
        <ErrorNote error={err} />
        <Card title="Your exports">
          <Async state={list}>{(l) => l.length === 0 ? <Empty title="No exports yet">Use Export on the Alerts, Signal analysis or imported dataset screens, or create one above.</Empty> : (
            <div className="tablewrap"><table className="cards"><thead><tr><th>Export</th><th>Details</th><th>Requested</th><th>Status</th><th>File</th><th /></tr></thead>
              <tbody>{l.map((e) => (
                <tr key={e.id}>
                  <td data-label="Export"><b>{e.kind_label}</b></td>
                  <td data-label="Details" className="small">{describe(e)}</td>
                  <td data-label="Requested">{fmt(e.created)}</td>
                  <td data-label="Status"><Badge kind={{ completed: "acknowledged", failed: "high", running: "open", queued: "dismissed" }[e.status]}>{e.status}</Badge>
                    {e.error && <div className="small err-text">{e.error}</div>}</td>
                  <td data-label="File" className="small">{e.status === "completed" ? <>{size(e.size_bytes)}{e.rows != null && `, ${num(e.rows, 0)} rows`}<div className="muted">Kept until {e.expires.slice(0, 10)}</div></> : "-"}</td>
                  <td className="right nowrap">
                    {e.status === "completed" && <button className="btn sm" onClick={() => get(e)}>Download</button>}{" "}
                    {e.status !== "running" && <button className="btn secondary sm" onClick={() => remove(e)} aria-label={`Delete export ${e.id}`}>Delete</button>}
                  </td>
                </tr>))}</tbody></table></div>)}</Async>
        </Card>
      </div>
    </>
  );
}

function NewExport({ onDone }) {
  const [kind, setKind] = useState("alerts_csv");
  const [f, setF] = useState({ status: "", severity: "", channel: "", names: ["GearOilTemp"], start: "2014-01-01", end: "2014-01-31", with_model: true });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const cat = useApi("/signals/catalog");
  async function go(e) {
    e.preventDefault(); setErr(null); setBusy(true);
    const params = kind === "alerts_csv" ? { status: f.status, severity: f.severity, channel: f.channel }
      : { names: f.names, start: f.start, end: f.end, with_model: f.with_model };
    try { await api("/exports", { method: "POST", body: { kind, params } }); onDone(); } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  const toggle = (n) => setF({ ...f, names: f.names.includes(n) ? f.names.filter((x) => x !== n) : [...f.names, n] });
  const sel = (k, opts, lbl) => (
    <div className="field"><label htmlFor={`x-${k}`}>{lbl}</label><select id={`x-${k}`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}>
      <option value="">All</option>{opts.map((o) => <option key={o} value={o}>{k === "channel" ? label(o) : o}</option>)}</select></div>);
  return (
    <Card title="New export">
      <form onSubmit={go}>
        <ErrorNote error={err} />
        <div className="chips" role="radiogroup" aria-label="Export type" style={{ marginBottom: 14 }}>
          {[["alerts_csv", "Alerts"], ["signals_csv", "Signals"]].map(([k, l]) => <button type="button" key={k} role="radio" className="chip" aria-checked={kind === k} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}
        </div>
        {kind === "alerts_csv" ? (
          <div className="row">{sel("status", ["open", "investigating", "acknowledged", "dismissed"], "Status")}{sel("severity", ["high", "medium", "low"], "Severity")}{sel("channel", MODEL_CH, "Signal")}
            <button className="btn" disabled={busy}>Export alerts</button></div>
        ) : (<>
          <Async state={cat}>{(c) => <div className="chips" role="group" aria-label="Signals to export">{c.map((s) => <button type="button" key={s.name} className="chip" aria-pressed={f.names.includes(s.name)} onClick={() => toggle(s.name)}>{label(s.name)}</button>)}</div>}</Async>
          <div className="row" style={{ marginTop: 14 }}>
            <div className="field"><label htmlFor="x-s">From</label><input id="x-s" type="date" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></div>
            <div className="field"><label htmlFor="x-e">To</label><input id="x-e" type="date" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></div>
            <label className="check"><input type="checkbox" checked={f.with_model} onChange={(e) => setF({ ...f, with_model: e.target.checked })} />Include healthy expectation</label>
            <button className="btn" disabled={busy || !f.names.length}>Export signals</button>
          </div>
          <p className="small muted" style={{ marginTop: 8 }}>10-minute records, up to 400 days per export.</p>
        </>)}
      </form>
    </Card>
  );
}

/* ------------------------------------------------------------------ user administration */
export function Users() {
  const { user } = useAuth();
  const list = useApi("/users");
  const [err, setErr] = useState(null);
  const [saved, setSaved] = useState(null);
  async function setRole(u, role) {
    setErr(null); setSaved(null);
    try { await api(`/users/${u.id}/role`, { method: "PATCH", body: { role } }); setSaved(`${u.name}'s role is now ${role}.`); list.reload(); }
    catch (x) { setErr(x.message); list.reload(); }
  }
  if (user.role !== "admin") return <Empty title="Administrators only">Ask an administrator to change roles.</Empty>;
  return (
    <>
      <PageHead title="Users and roles" sub="New sign-ups can only view. Give engineers edit rights for alerts, investigations, analyses and imports." />
      <div className="stack">
        <ErrorNote error={err} />
        {saved && <div className="note" role="status">{saved}</div>}
        <Card>
          <Async state={list}>{(l) => (
            <div className="tablewrap"><table className="cards"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Joined</th></tr></thead>
              <tbody>{l.map((u) => <tr key={u.id}><td data-label="Name"><span>{u.name}{u.id === user.id && <span className="muted"> (you)</span>}</span></td><td data-label="Email">{u.email}</td>
                <td data-label="Role"><select aria-label={`Role for ${u.name}`} value={u.role} onChange={(e) => setRole(u, e.target.value)} style={{ width: "auto" }}>
                  {["viewer", "engineer", "admin"].map((r) => <option key={r} value={r}>{r}</option>)}</select></td>
                <td data-label="Joined">{fmt(u.created).slice(0, 10)}</td></tr>)}</tbody></table></div>)}</Async>
          <dl className="kv small" style={{ marginTop: 16 }}>
            <dt>Viewer</dt><dd>Reads every screen, asks the assistant, creates exports.</dd>
            <dt>Engineer</dt><dd>Also changes alerts, runs investigations and analyses, imports CSV data.</dd>
            <dt>Administrator</dt><dd>Also manages users and the assistant's approved documents.</dd>
          </dl>
        </Card>
      </div>
    </>
  );
}
