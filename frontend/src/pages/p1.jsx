import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth.jsx";
import { Async, Badge, Bars, Card, ErrorNote, Kpi, PageHead, TimeChart, fmt, label, num, pct, useApi } from "../ui.jsx";

export function AuthPage({ mode }) {
  const { login } = useAuth();
  const nav = useNavigate();
  const reg = mode === "register";
  const [f, setF] = useState({ name: "", email: "", password: "" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      if (reg) await api("/auth/register", { method: "POST", body: f });
      await login(f.email, f.password);
      nav("/");
    } catch (x) { setErr(x.message); } finally { setBusy(false); }
  }
  return (
    <div className="authwrap">
      <div className="authhero">
        <h1>Engineering clarity. At every scale.</h1>
        <p>Review turbine behaviour against a healthy baseline, investigate deviations and keep a record of what was found.</p>
      </div>
      <div className="authform">
        <form onSubmit={submit} aria-label={reg ? "Create account" : "Sign in"}>
          <h1 style={{ fontSize: 22 }}>{reg ? "Create your account" : "Sign in to AASEF"}</h1>
          <p className="muted">{reg ? "New accounts can view data. An administrator grants edit rights." : "Use the account your administrator gave you."}</p>
          <ErrorNote error={err} />
          {reg && <div className="field"><label htmlFor="n">Full name</label><input id="n" required value={f.name} onChange={set("name")} autoComplete="name" /></div>}
          <div className="field"><label htmlFor="e">Email</label><input id="e" type="email" required value={f.email} onChange={set("email")} autoComplete="email" /></div>
          <div className="field"><label htmlFor="p">Password</label>
            <input id="p" type="password" required minLength={reg ? 8 : 1} value={f.password} onChange={set("password")} autoComplete={reg ? "new-password" : "current-password"} />
            {reg && <span className="muted small">At least 8 characters.</span>}</div>
          <button className="btn" style={{ width: "100%" }} disabled={busy}>{busy ? "Please wait..." : reg ? "Create account" : "Sign in"}</button>
          <p className="small muted" style={{ marginTop: 14 }}>{reg ? <>Already registered? <Link to="/login">Sign in</Link></> : <>No account? <Link to="/register">Create one</Link></>}</p>
        </form>
      </div>
    </div>
  );
}

export function Overview() {
  const ov = useApi("/overview");
  const recent = useApi("/alerts?severity=high&status=open&page_size=6");
  return (
    <>
      <PageHead title="Overview" sub="Condition of the monitored turbine against its healthy-turbine model." />
      <Async state={ov}>{(d) => (
        <div className="stack">
          <p className="muted small" style={{ margin: 0 }}>{d.asset.name}, {d.asset.rated_kw} kW. Data from {fmt(d.asset.data_start).slice(0, 10)} to {fmt(d.asset.data_end).slice(0, 10)}. Figures describe the last 12 months of that record.</p>
          <div className="grid g4">
            <Kpi label="Open alerts" value={d.kpis.open_alerts} note={`${d.open_alerts_by_severity.high} high, ${d.open_alerts_by_severity.medium} medium, ${d.open_alerts_by_severity.low} low`} />
            <Kpi label="Capacity factor" value={pct(d.kpis.capacity_factor_last_12m)} note="Average power divided by rated power" />
            <Kpi label="Operating share" value={pct(d.kpis.operating_share_last_12m)} note="Time above cut-in wind with power produced" />
            <Kpi label="10-minute records" value={num(d.kpis.records_total, 0)} note="After cleaning" />
          </div>
          <div className="grid g2">
            <Card title="Alerts per month"><Bars data={d.alerts_per_month} x="month" y="count" fmtX={(m) => m.slice(2)} /></Card>
            <Card title="Capacity factor per month">
              <TimeChart height={220} data={d.capacity_factor_monthly.map((r) => ({ t: r.month + "-01", cf: r.value }))} lines={[{ key: "cf", name: "Capacity factor", color: "#0f9d91" }]} />
            </Card>
          </div>
          <Card title="High-severity alerts waiting for review" action={<Link to="/alerts?status=open&severity=high">See all</Link>}>
            <Async state={recent}>{(r) => r.items.length === 0 ? <p className="muted">Nothing is waiting. High-severity alerts that need review will appear here.</p> : (
              <div className="tablewrap"><table><thead><tr><th>Alert</th><th>Started</th><th>Signal</th><th>Duration</th><th>Status</th></tr></thead>
                <tbody>{r.items.map((a) => (
                  <tr key={a.id}><td><Link to={`/alerts/${a.id}`}>{a.id}</Link></td><td>{fmt(a.start)}</td><td>{label(a.primary_channel)}</td>
                    <td>{num(a.span_hours, 0)} h</td><td><Badge kind={a.status} /></td></tr>))}</tbody></table></div>)}</Async>
          </Card>
          <p className="small muted">Alerts are statistical deviations from a healthy baseline. They are not confirmed faults. <Link to="/help">How AASEF works</Link></p>
        </div>)}</Async>
    </>
  );
}
