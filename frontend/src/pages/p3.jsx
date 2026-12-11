import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, download, qs } from "../api";
import { useAuth } from "../auth.jsx";
import { Async, Badge, Card, Empty, ErrorNote, PageHead, Pager, fmt, label, useApi } from "../ui.jsx";

export function Investigations() {
  const { canEdit } = useAuth();
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const status = sp.get("status") || "";
  const page = Number(sp.get("page") || 1);
  const list = useApi(`/investigations?${qs({ status, page, page_size: 20 })}`);
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ title: "", priority: "medium", alert_id: "" });
  const [err, setErr] = useState(null);
  const set = (k, v) => { const n = new URLSearchParams(sp); v ? n.set(k, v) : n.delete(k); if (k !== "page") n.delete("page"); setSp(n); };

  async function create(e) {
    e.preventDefault(); setErr(null);
    try { const i = await api("/investigations", { method: "POST", body: { title: f.title, priority: f.priority, alert_id: f.alert_id || null } }); nav(`/investigations/${i.id}`); }
    catch (x) { setErr(x.message); }
  }
  return (
    <>
      <PageHead title="Investigations" sub="Record what was checked and what was concluded for each alert.">
        {canEdit && <button className="btn" onClick={() => setOpen(!open)}>{open ? "Cancel" : "New investigation"}</button>}
      </PageHead>
      <div className="stack">
        {open && (
          <Card title="New investigation">
            <form onSubmit={create}><ErrorNote error={err} />
              <div className="row">
                <div className="field" style={{ flex: 3 }}><label htmlFor="t">Title</label><input id="t" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></div>
                <div className="field"><label htmlFor="pr">Priority</label><select id="pr" value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>{["low", "medium", "high"].map((p) => <option key={p}>{p}</option>)}</select></div>
                <div className="field"><label htmlFor="al">Alert ID (optional)</label><input id="al" placeholder="ALR-0001" value={f.alert_id} onChange={(e) => setF({ ...f, alert_id: e.target.value.trim() })} /></div>
                <button className="btn">Create investigation</button>
              </div></form>
          </Card>)}
        <Card>
          <div className="field" style={{ maxWidth: 220 }}><label htmlFor="s">Status</label>
            <select id="s" value={status} onChange={(e) => set("status", e.target.value)}><option value="">All</option>{["open", "in_review", "closed"].map((s) => <option key={s}>{s}</option>)}</select></div>
          <Async state={list}>{(d) => d.items.length === 0 ? <Empty title="No investigations yet">Open an alert and choose Start investigation to begin one.</Empty> : (
            <>
              <div className="tablewrap"><table className="cards"><thead><tr><th>#</th><th>Title</th><th>Alert</th><th>Priority</th><th>Status</th><th>Outcome</th><th>Updated</th></tr></thead>
                <tbody>{d.items.map((i) => (
                  <tr key={i.id}><td data-label="#"><Link to={`/investigations/${i.id}`}>{i.id}</Link></td><td data-label="Title">{i.title}</td><td data-label="Alert">{i.alert_id ? <Link to={`/alerts/${i.alert_id}`}>{i.alert_id}</Link> : "-"}</td>
                    <td data-label="Priority"><Badge kind={i.priority === "high" ? "high" : i.priority === "medium" ? "medium" : "low"}>{i.priority}</Badge></td><td data-label="Status"><Badge kind={i.status} /></td>
                    <td data-label="Outcome">{i.outcome.replace("_", " ")}</td><td data-label="Updated">{fmt(i.updated)}</td></tr>))}</tbody></table></div>
              <Pager page={page} total={d.total} size={20} onPage={(p) => set("page", String(p))} />
            </>)}</Async>
        </Card>
      </div>
    </>
  );
}

export function InvestigationDetail() {
  const { id } = useParams();
  const { canEdit } = useAuth();
  const inv = useApi(`/investigations/${id}`);
  const [note, setNote] = useState("");
  const [summary, setSummary] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  async function patch(body) {
    setBusy(true); setErr(null);
    try { await api(`/investigations/${id}`, { method: "PATCH", body }); setSummary(null); inv.reload(); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function addNote(e) {
    e.preventDefault(); setBusy(true); setErr(null);
    try { await api(`/investigations/${id}/notes`, { method: "POST", body: { text: note } }); setNote(""); inv.reload(); } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  async function report() {
    try { await download(`/investigations/${id}/report.pdf`, `aasef-investigation-${id}.pdf`); } catch (e) { setErr(e.message); }
  }
  return (
    <>
      <p className="small"><Link to="/investigations">Back to investigations</Link></p>
      <Async state={inv}>{(d) => (
        <div className="stack">
          <PageHead title={`#${d.id} ${d.title}`} sub={`Updated ${fmt(d.updated)}`}>
            <Badge kind={d.status} /><button className="btn secondary" onClick={report}>Download PDF report</button>
          </PageHead>
          <ErrorNote error={err} />
          <div className="grid g2">
            <Card title="Decision">
              {canEdit ? (
                <div className="row">
                  <div className="field"><label htmlFor="st">Status</label><select id="st" value={d.status} onChange={(e) => patch({ status: e.target.value })} disabled={busy}>{["open", "in_review", "closed"].map((s) => <option key={s}>{s}</option>)}</select></div>
                  <div className="field"><label htmlFor="pr">Priority</label><select id="pr" value={d.priority} onChange={(e) => patch({ priority: e.target.value })} disabled={busy}>{["low", "medium", "high"].map((s) => <option key={s}>{s}</option>)}</select></div>
                  <div className="field"><label htmlFor="oc">Outcome</label><select id="oc" value={d.outcome} onChange={(e) => patch({ outcome: e.target.value })} disabled={busy}>{["unconfirmed", "confirmed_fault", "false_positive"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}</select></div>
                </div>) : <p>Status {d.status}, priority {d.priority}, outcome {d.outcome.replace("_", " ")}.</p>}
              <p className="small muted" style={{ marginTop: 12 }}>Closing as false positive dismisses the linked alert. Any other closed outcome marks it acknowledged.</p>
            </Card>
            <Card title="Linked alert">
              {d.alert ? (<><p><Link to={`/alerts/${d.alert.id}`}>{d.alert.id}</Link> <Badge kind={d.alert.severity} /> {label(d.alert.primary_channel)}</p>
                <p className="muted">{d.alert.explanation.summary}</p></>) : <p className="muted">This investigation is not linked to an alert.</p>}
            </Card>
          </div>
          <Card title="Summary">
            {canEdit ? (<>
              <textarea aria-label="Summary" value={summary ?? d.summary} onChange={(e) => setSummary(e.target.value)} maxLength={5000} />
              <button className="btn secondary" style={{ marginTop: 8 }} disabled={busy || summary === null || summary === d.summary} onClick={() => patch({ summary })}>Save summary</button></>) : <p style={{ whiteSpace: "pre-wrap" }}>{d.summary || "No summary."}</p>}
          </Card>
          <Card title="Notes">
            {d.notes.length === 0 ? <p className="muted">No notes yet. Record inspections, readings and decisions here.</p> :
              d.notes.map((n) => <div key={n.id} style={{ padding: "8px 0", borderBottom: "1px solid #edf1f6" }}><b>{n.author}</b> <span className="muted small">{fmt(n.created)}</span><p style={{ margin: "4px 0 0", whiteSpace: "pre-wrap" }}>{n.text}</p></div>)}
            {canEdit && <form onSubmit={addNote} style={{ marginTop: 12 }}><label htmlFor="nt">Add a note</label><textarea id="nt" required maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)} />
              <button className="btn" style={{ marginTop: 8 }} disabled={busy || !note.trim()}>Add note</button></form>}
          </Card>
        </div>)}</Async>
    </>
  );
}
