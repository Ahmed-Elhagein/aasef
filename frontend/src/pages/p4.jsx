import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth.jsx";
import { Async, Badge, Bars, Card, Empty, ErrorNote, Kpi, PageHead, fmt, label, num, pct, useApi } from "../ui.jsx";
import { ImportedList } from "./p5.jsx";

export function Assistant() {
  const [sp] = useSearchParams();
  const { user } = useAuth();
  const [q, setQ] = useState("");
  const [alertId, setAlertId] = useState(sp.get("alert") || "");
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [idx, setIdx] = useState(null);
  const docs = useApi("/assistant/documents");
  const [upMsg, setUpMsg] = useState(null);

  async function upload(e) {
    const file = e.target.files[0]; e.target.value = "";
    if (!file) return;
    setUpMsg(null); setErr(null);
    try {
      const j = await api("/assistant/documents", { method: "POST", file });
      setUpMsg(`${j.name} added (${j.passages} passages).`); docs.reload();
    } catch (x) { setErr(x.message); }
  }
  async function removeDoc(name) {
    if (!window.confirm(`Remove ${name} from the approved documents?`)) return;
    try { await api(`/assistant/documents/${encodeURIComponent(name)}`, { method: "DELETE" }); docs.reload(); } catch (x) { setErr(x.message); }
  }

  async function ask(e) {
    e.preventDefault(); setBusy(true); setErr(null); setRes(null);
    try { setRes(await api("/assistant/query", { method: "POST", body: { question: q, alert_id: alertId || null } })); }
    catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  async function reindex() {
    try { setIdx(await api("/assistant/reindex", { method: "POST" })); } catch (x) { setErr(x.message); }
  }
  return (
    <>
      <PageHead title="Maintenance assistant" sub="Answers come only from the approved maintenance documents and always show their source.">
        {user.role === "admin" && <button className="btn secondary" onClick={reindex}>Re-read documents</button>}
      </PageHead>
      <div className="stack">
        {idx && <div className="note">{idx.chunks} passages from {idx.documents.length} document(s) are indexed.</div>}
        <ErrorNote error={err} />
        <Card>
          <form onSubmit={ask}>
            <div className="field"><label htmlFor="q">Your question</label>
              <textarea id="q" required minLength={3} maxLength={1000} value={q} onChange={(e) => setQ(e.target.value)} placeholder="For example: what should be checked when gearbox oil temperature runs high?" /></div>
            <div className="row">
              <div className="field" style={{ maxWidth: 240 }}><label htmlFor="a">Alert for context (optional)</label><input id="a" placeholder="ALR-0001" value={alertId} onChange={(e) => setAlertId(e.target.value.trim())} /></div>
              <button className="btn" disabled={busy}>{busy ? "Searching..." : "Ask"}</button>
            </div>
          </form>
        </Card>
        {res && (res.mode === "no_documents" || res.mode === "no_match") && <Empty title={res.mode === "no_documents" ? "No approved documents are indexed" : "Nothing in the documents answers this"}>{res.message}</Empty>}
        {res && res.answer && <Card title="Answer"><div style={{ whiteSpace: "pre-wrap" }}>{res.answer}</div></Card>}
        {res && res.mode === "extractive" && <div className="note warn">{res.message}</div>}
        {res && res.sources?.length > 0 && (
          <Card title="Sources">{res.sources.map((s, i) => (
            <div key={i} style={{ padding: "8px 0", borderBottom: "1px solid #edf1f6" }}><b>[{i + 1}] {s.doc}</b> <span className="muted small">page {s.page}, match {s.score}</span><p className="muted" style={{ margin: "4px 0 0" }}>{s.text}</p></div>))}</Card>)}
        {res && <p className="small muted">{res.disclaimer}</p>}
        <Card title="Approved documents">
          {upMsg && <div className="note" style={{ marginBottom: 12 }}>{upMsg}</div>}
          <Async state={docs}>{(list) => (<>
            {list.length === 0 ? <Empty title="No documents yet">{user.role === "admin" ? "Upload turbine manuals or maintenance guides (PDF, Markdown or text) so the assistant has something to answer from." : "An administrator needs to upload maintenance documents."}</Empty> : (
              <div className="tablewrap"><table><thead><tr><th>Document</th><th>Size</th><th>Passages</th>{user.role === "admin" && <th />}</tr></thead>
                <tbody>{list.map((d) => <tr key={d.name}><td>{d.name}</td><td>{d.size_kb} KB</td><td>{d.passages}</td>
                  {user.role === "admin" && <td className="right"><button className="btn secondary sm" onClick={() => removeDoc(d.name)}>Remove</button></td>}</tr>)}</tbody></table></div>)}
            {user.role === "admin" && <div className="field" style={{ marginTop: 14, maxWidth: 360 }}><label htmlFor="up">Add a document</label><input id="up" type="file" accept=".pdf,.md,.txt" onChange={upload} /><span className="muted small">PDF, Markdown or text, up to 25 MB. Scanned PDFs need OCR first.</span></div>}
          </>)}</Async>
        </Card>
      </div>
    </>
  );
}

export function Runs() {
  const { canEdit } = useAuth();
  const runs = useApi("/runs");
  const [f, setF] = useState({ start: "2014-01-01", end: "2014-12-31" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);

  async function go(e) {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const r = await api("/runs", { method: "POST", body: f }); setOpen(r.id); runs.reload(); } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  return (
    <>
      <PageHead title="Analysis history" sub="Run the trained models over a period and keep the result." />
      <div className="stack">
        {canEdit && <Card title="Run an analysis">
          <form onSubmit={go}><ErrorNote error={err} /><div className="row">
            <div className="field"><label htmlFor="s">From</label><input id="s" type="date" required value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></div>
            <div className="field"><label htmlFor="e">To</label><input id="e" type="date" required value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></div>
            <button className="btn" disabled={busy}>{busy ? "Running..." : "Run analysis"}</button></div></form>
        </Card>}
        <Card title="Past runs">
          <Async state={runs}>{(rs) => rs.length === 0 ? <Empty title="No runs yet">{canEdit ? "Choose a period above and run the first analysis." : "An engineer can run an analysis."}</Empty> : rs.map((r) => (
            <div key={r.id} style={{ borderBottom: "1px solid #edf1f6", padding: "10px 0" }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div><b>Run #{r.id}</b> <span className="muted">{r.params.start.slice(0, 10)} to {r.params.end.slice(0, 10)}</span> <Badge kind="acknowledged">{r.status}</Badge></div>
                <div><span className="muted small">{fmt(r.created)}, model {r.model_version} </span><button className="btn secondary sm" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide" : "Details"}</button></div>
              </div>
              {open === r.id && (<div className="tablewrap" style={{ marginTop: 10 }}>
                <p className="muted small">{num(r.summary.operating_rows_scored, 0)} operating records scored, {r.summary.total_events} alert event(s).</p>
                <table><thead><tr><th>Signal</th><th>Alert events</th><th>Records scored</th><th>Average error</th><th>Largest deviation</th></tr></thead>
                  <tbody>{Object.entries(r.summary.channels).map(([c, v]) => <tr key={c}><td>{label(c)}</td><td>{v.events}</td><td>{num(v.scored_rows, 0)}</td><td>{v.mae ?? "-"}</td><td>{v.max_abs_z ?? "-"}</td></tr>)}</tbody></table></div>)}
            </div>))}</Async>
        </Card>
      </div>
    </>
  );
}

export function Datasets() {
  const ds = useApi("/datasets");
  const { canEdit } = useAuth();
  return (
    <>
      <PageHead title="Datasets and quality" sub="What the models learn from, and where the data is weak.">
        {canEdit && <Link className="btn" to="/datasets/import">Import CSV</Link>}
      </PageHead>
      <Async state={ds}>{(list) => list.map((d) => (
        <div className="stack" key={d.id}>
          <h2 style={{ margin: 0 }}>{d.name}</h2>
          <div className="grid g4">
            <Kpi label="Raw records" value={num(d.rows_raw, 0)} note={`${num(d.rows_clean, 0)} after cleaning`} />
            <Kpi label="Period" value={`${d.start.slice(0, 4)} to ${d.end.slice(0, 4)}`} note={`${d.interval_min}-minute records`} />
            <Kpi label="Gaps over 10 minutes" value={num(d.gaps_over_10min, 0)} note={`Longest ${d.largest_gap_days} days`} />
            <Kpi label="Duplicate timestamps" value={d.duplicate_timestamps} note="Removed" />
          </div>
          <div className="grid g2">
            <Card title="Records per year"><Bars data={Object.entries(d.rows_per_year).map(([year, n]) => ({ year, n }))} x="year" y="n" color="#0f9d91" /></Card>
            <Card title="Missing data after cleaning">
              <div className="tablewrap"><table><thead><tr><th>Signal</th><th>Missing</th></tr></thead>
                <tbody>{Object.entries(d.missing_share_after_cleaning).map(([k, v]) => <tr key={k}><td>{label(k)}</td><td>{pct(v)}</td></tr>)}</tbody></table></div>
            </Card>
          </div>
          <Card title="Known issues">
            {d.constant_columns.length > 0 && <p>Constant columns (dead sensors): {d.constant_columns.join(", ")}</p>}
            <ul style={{ margin: 0, paddingLeft: 18 }}>{d.known_issues.map((k) => <li key={k}>{k}</li>)}</ul>
          </Card>
        </div>))}</Async>
      <div style={{ marginTop: 16 }}><ImportedList /></div>
    </>
  );
}

const DET = { nbm: "Healthy-turbine model", iforest: "Isolation Forest", static: "Fixed limit" };
export function ModelPerformance() {
  const m = useApi("/models/metrics");
  return (
    <>
      <PageHead title="Model performance" sub="How well the models describe a healthy turbine, and how they fare on faults we injected." />
      <Async state={m}>{(d) => (
        <div className="stack">
          <Card title="Healthy-turbine models">
            <p className="muted small">Trained on {d.split.train}, tuned on {d.split.validation}, scored on {d.split.test}. Lower error is better.</p>
            <div className="tablewrap"><table><thead><tr><th>Signal</th><th>Validation error</th><th>Test error</th><th>Test bias</th><th>Smoothing</th><th>Alert threshold</th><th>False alerts per month (test)</th></tr></thead>
              <tbody>{Object.entries(d.nbm).map(([c, v]) => <tr key={c}><td>{label(c)}</td><td>{v.val_MAE} {v.unit}</td><td>{v.test_MAE} {v.unit}</td><td>{v.test_bias} {v.unit}</td><td>{d.smoothing?.[c] || "6h"}</td><td>{d.thresholds[c]} sd</td><td>{d.false_alerts_per_month_test.nbm[c]}</td></tr>)}</tbody></table></div>
          </Card>
          {d.importance && <Card title="What each healthy-turbine model relies on">
            <p className="muted small">Inputs ranked by how much the model's error grows when that input is scrambled (validation data).</p>
            <div className="tablewrap"><table><thead><tr><th>Signal</th><th>Most important inputs</th></tr></thead>
              <tbody>{Object.entries(d.importance).map(([c, imp]) => <tr key={c}><td>{label(c)}</td><td>{Object.entries(imp).slice(0, 3).map(([f, v]) => `${f} (+${v})`).join(", ")}</td></tr>)}</tbody></table></div>
          </Card>}
          {d.smoothing_tuning_validation && <Card title="How the smoothing window was chosen">
            <p className="muted small">Chosen per signal on faults injected into the validation years only, with each threshold set to allow at most 12 false alerts in two years. The test years were not used for this choice.</p>
            <div className="tablewrap"><table><thead><tr><th>Signal</th><th>6 hours</th><th>24 hours</th><th>72 hours</th><th>Chosen</th></tr></thead>
              <tbody>{Object.entries(d.smoothing_tuning_validation).map(([c, t]) => <tr key={c}><td>{label(c)}</td>
                {["6h", "24h", "72h"].map((w) => <td key={w}>{pct(t[w].recall)} found</td>)}<td><b>{d.smoothing[c]}</b></td></tr>)}</tbody></table></div>
          </Card>}
          <Card title={`Fault-injection evaluation (${d.n_injections_per_type} faults per type)`}>
            <div className="note" style={{ marginBottom: 12 }}>{d.note}</div>
            <div className="tablewrap"><table><thead><tr><th>Injected fault</th>{Object.values(DET).map((n) => <th key={n}>{n}: found / median delay</th>)}</tr></thead>
              <tbody>{Object.entries(d.injection).map(([k, r]) => <tr key={k}><td>{k.replace(/_/g, " ")}</td>
                {Object.keys(DET).map((det) => <td key={det}>{r[det].recall == null ? <span className="muted">cannot detect</span> : `${pct(r[det].recall)} / ${r[det].median_delay_h == null ? "-" : r[det].median_delay_h + " h"}`}</td>)}</tr>)}</tbody></table></div>
            <p className="small muted" style={{ marginTop: 10 }}>Isolation Forest false alerts per month on test: {d.false_alerts_per_month_test.iforest}. Model version {d.version}.</p>
          </Card>
        </div>)}</Async>
    </>
  );
}
