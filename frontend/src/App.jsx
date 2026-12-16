import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import { Loading } from "./ui.jsx";
import { AuthPage, Overview } from "./pages/p1.jsx";
import { Signals, Alerts, AlertDetail } from "./pages/p2.jsx";
import { Investigations, InvestigationDetail } from "./pages/p3.jsx";
import { Assistant, Runs, Datasets, ModelPerformance } from "./pages/p4.jsx";
import { Exports, ImportDetail, ImportWizard, Users } from "./pages/p5.jsx";
import { Help } from "./pages/p6.jsx";
import { Live } from "./pages/p7.jsx";

const NAV = [
  ["/", "Overview"], ["/live", "Live monitoring"], ["/signals", "Signal analysis"], ["/alerts", "Alerts"], ["/investigations", "Investigations"],
  ["/assistant", "Maintenance assistant"], ["/runs", "Analysis history"], ["/datasets", "Datasets and quality"], ["/models", "Model performance"],
  ["/exports", "Exports"], ["/help", "How AASEF works"],
];

export default function App() {
  const { user, ready, logout } = useAuth();
  const loc = useLocation();
  const [menu, setMenu] = useState(false);
  useEffect(() => setMenu(false), [loc.pathname]);                  // close the drawer after navigating
  useEffect(() => {
    if (!menu) return;
    const esc = (e) => e.key === "Escape" && setMenu(false);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [menu]);
  if (!ready) return <Loading />;
  if (!user) return loc.pathname === "/login" || loc.pathname === "/register" ? <AuthPage mode={loc.pathname.slice(1)} /> : <Navigate to="/login" replace />;
  const nav = user.role === "admin" ? [...NAV, ["/users", "Users and roles"]] : NAV;
  return (
    <div className={`shell ${menu ? "menu-open" : ""}`}>
      <header className="topbar">
        <button className="menubtn" aria-label={menu ? "Close menu" : "Open menu"} aria-expanded={menu} aria-controls="sidenav" onClick={() => setMenu(!menu)}>
          <span /><span /><span />
        </button>
        <div className="brand">AASEF<span>Wind Intelligence</span></div>
      </header>
      {menu && <div className="scrim" onClick={() => setMenu(false)} aria-hidden="true" />}
      <aside className="side" id="sidenav">
        <div className="brand">AASEF<span>Wind Intelligence</span></div>
        <nav className="nav" aria-label="Main">
          {nav.map(([to, text]) => <NavLink key={to} to={to} end={to === "/"}>{text}</NavLink>)}
        </nav>
        <div className="who"><b>{user.name}</b>{user.role}<br />
          <button className="btn quiet sm" style={{ marginTop: 8 }} onClick={logout}>Sign out</button></div>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/live" element={<Live />} />
          <Route path="/signals" element={<Signals />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/alerts/:id" element={<AlertDetail />} />
          <Route path="/investigations" element={<Investigations />} />
          <Route path="/investigations/:id" element={<InvestigationDetail />} />
          <Route path="/assistant" element={<Assistant />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/datasets" element={<Datasets />} />
          <Route path="/datasets/import" element={<ImportWizard />} />
          <Route path="/datasets/imports/:id" element={<ImportDetail />} />
          <Route path="/models" element={<ModelPerformance />} />
          <Route path="/exports" element={<Exports />} />
          <Route path="/users" element={<Users />} />
          <Route path="/help" element={<Help />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}
