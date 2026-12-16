import { useEffect, useState, useCallback } from "react";
import { ResponsiveContainer, LineChart, Line, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, Legend } from "recharts";
import { api } from "./api";

export const fmt = (iso) => (iso ? iso.replace("T", " ").slice(0, 16) : "-");
export const pct = (v) => (v == null ? "-" : `${(v * 100).toFixed(1)}%`);
export const num = (v, d = 1) => (v == null ? "-" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d }));
export const label = (s) => ({ GearOilTemp: "Gearbox oil temperature", GearBearTemp: "Gearbox bearing temperature",
  GenWindingTemp: "Generator winding temperature", GenBearTemp: "Generator bearing temperature", Power: "Active power",
  WindSpeed: "Wind speed", Pitch: "Blade pitch", GenRPM: "Generator speed", RotorRPM: "Rotor speed", EnvirTemp: "Ambient temperature",
  NacelTemp: "Nacelle temperature", GenPh1Temp: "Generator phase 1 temperature", GenPh2Temp: "Generator phase 2 temperature",
  GenPh3Temp: "Generator phase 3 temperature", StdDevWindSpeed: "Wind speed variability (std dev)",
  WindDirRel: "Wind direction relative to nacelle" }[s] || s);

export function useApi(path, deps = []) {
  const [state, set] = useState({ data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    if (!path) { set({ data: null, error: null, loading: false }); return; }
    set((s) => ({ ...s, loading: true, error: null }));
    api(path).then((d) => live && set({ data: d, error: null, loading: false }))
      .catch((e) => live && set({ data: null, error: e.message, loading: false }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, tick, ...deps]);
  return { ...state, reload: useCallback(() => setTick((t) => t + 1), []) };
}

export const Badge = ({ kind, children }) => <span className={`badge ${kind || ""}`}>{children ?? kind}</span>;
export const Card = ({ title, children, className = "", action }) => (
  <section className={`card ${className}`}>
    {(title || action) && <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>{title && <h2 style={{ margin: 0 }}>{title}</h2>}{action}</div>}
    {children}
  </section>
);
export const Kpi = ({ label: l, value, note }) => (
  <div className="card kpi"><div className="l">{l}</div><div className="v">{value}</div>{note && <div className="n">{note}</div>}</div>
);
export const PageHead = ({ title, sub, children }) => (
  <div className="pagehead"><div><h1>{title}</h1>{sub && <p>{sub}</p>}</div><div className="row">{children}</div></div>
);
export const Empty = ({ title, children }) => <div className="empty"><b>{title}</b>{children}</div>;
export const Loading = () => <div className="empty" role="status">Loading...</div>;
export const ErrorNote = ({ error }) => (error ? <div className="note err" role="alert">{error}</div> : null);
export function Async({ state, children }) {
  if (state.error) return <ErrorNote error={state.error} />;
  if (!state.data) return <Loading />;   // loading, or waiting for the request path to be known
  return children(state.data);
}

export function mergeSeries(series, names) {
  const map = new Map();
  names.forEach((n) => {
    const s = series[n]; if (!s) return;
    s.timestamps.forEach((t, i) => { const r = map.get(t) || { t }; r[n] = s.values[i]; map.set(t, r); });
  });
  return [...map.values()].sort((a, b) => (a.t < b.t ? -1 : 1));
}

const tick = (t) => (t ? t.slice(2, 10) : "");
const compact = (v) => (Math.abs(v) >= 1000 ? `${Number((v / 1000).toFixed(1))}k` : Number(Number(v).toFixed(2)));
export function TimeChart({ data, lines, unit, height = 260, tickFmt = tick }) {
  if (!data.length) return <Empty title="No data in this range">Pick a different period. Models only score operating hours.</Empty>;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#e6ecf3" vertical={false} />
        <XAxis dataKey="t" tickFormatter={tickFmt} minTickGap={48} stroke="#5f6f82" fontSize={12} />
        <YAxis stroke="#5f6f82" fontSize={12} width={unit ? 66 : 48} tickFormatter={(v) => `${compact(v)}${unit ? ` ${unit}` : ""}`} domain={["auto", "auto"]} />
        <Tooltip labelFormatter={fmt} formatter={(v) => (v == null ? "-" : Number(v).toFixed(2))} />
        {lines.length > 1 && <Legend />}
        {lines.map((l) => <Line key={l.key} dataKey={l.key} name={l.name} stroke={l.color} strokeWidth={l.w || 1.6}
          strokeDasharray={l.dash} dot={false} isAnimationActive={false} connectNulls={false} />)}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function Bars({ data, x, y, color = "#2463eb", height = 220, fmtX }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#e6ecf3" vertical={false} />
        <XAxis dataKey={x} tickFormatter={fmtX} minTickGap={32} stroke="#5f6f82" fontSize={12} />
        <YAxis stroke="#5f6f82" fontSize={12} width={44} allowDecimals={false} tickFormatter={compact} />
        <Tooltip />
        <Bar dataKey={y} fill={color} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Pager({ page, total, size, onPage }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="pager">
      <span className="muted small">{total} results</span>
      <div className="row">
        <button className="btn secondary sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span className="small">Page {page} of {pages}</span>
        <button className="btn secondary sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </div>
  );
}
