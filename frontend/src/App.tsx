import { lazy, Suspense, useState, type ComponentType } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { LiveProvider } from "./hooks/LiveContext";
import { allowed, LockScreen, NAV, Shell } from "./components/Shell";
import { Empty, Loading } from "./components/ui";
import { Logo } from "./components/Logo";
import { ChangePassword, Login, Startup } from "./pages/Access";

const P = (f: () => Promise<any>, name: string) => lazy(() => f().then((m) => ({ default: m[name] as ComponentType })));
export const PAGES: Record<string, ComponentType> = {
  "/": P(() => import("./pages/CommandCentre"), "CommandCentre"),
  "/cockpit": P(() => import("./pages/Cockpit"), "Cockpit"),
  "/control": P(() => import("./pages/Control"), "Control"),
  "/safety-controller": P(() => import("./pages/SafetyController"), "SafetyController"),
  "/sense": P(() => import("./pages/Sense"), "Sense"),
  "/vital": P(() => import("./pages/Vital"), "Vital"),
  "/trust": P(() => import("./pages/Trust"), "Trust"),
  "/shield": P(() => import("./pages/Shield"), "Shield"),
  "/data-lab": P(() => import("./pages/DataLab"), "DataLab"),
  "/catalogue": P(() => import("./pages/Catalogue"), "Catalogue"),
  "/inspector": P(() => import("./pages/Inspector"), "Inspector"),
  "/fusion": P(() => import("./pages/Research"), "Fusion"),
  "/navigation": P(() => import("./pages/Research"), "Navigation"),
  "/qio": P(() => import("./pages/Research"), "QIO"),
  "/models": P(() => import("./pages/Models"), "Models"),
  "/experiments": P(() => import("./pages/Experiments"), "Experiments"),
  "/replay": P(() => import("./pages/Replay"), "Replay"),
  "/audit": P(() => import("./pages/Audit"), "Audit"),
  "/validation": P(() => import("./pages/Validation"), "Validation"),
  "/reports": P(() => import("./pages/Reports"), "Reports"),
  "/admin": P(() => import("./pages/Admin"), "Admin"),
  "/settings": P(() => import("./pages/Settings"), "Settings"),
  "/docs": P(() => import("./pages/Docs"), "Docs"),
};
const WINDOW_VIEWS: Record<string, ComponentType> = {
  pfd: P(() => import("./pages/Cockpit"), "PfdWindow"),
  environment: P(() => import("./pages/Cockpit"), "EnvWindow"),
  mfd: P(() => import("./pages/Cockpit"), "MfdWindow"),
  navigation: P(() => import("./components/windows"), "NavigationWindow"),
  terrain: P(() => import("./components/windows"), "TerrainWindow"),
  traffic: P(() => import("./components/windows"), "TrafficWindow"),
  weather: P(() => import("./components/windows"), "WeatherWindow"),
  systems: P(() => import("./components/windows"), "SystemsWindow"),
  link: P(() => import("./components/windows"), "LinkWindow"),
  notices: P(() => import("./components/windows"), "NoticesWindow"),
  timing: P(() => import("./components/windows"), "TimingWindow"),
  advisories: P(() => import("./components/windows"), "AdvisoriesWindow"),
};

function Guard({ path }: { path: string }) {
  const { can } = useAuth();
  const n = NAV.find((x) => x.to === path)!;
  const C = PAGES[path];
  if (!allowed(n, can)) return <Empty>Your role does not have access to {n.label}. Access decisions are enforced by the server and audited.</Empty>;
  return <C />;
}

function WindowView() {
  const { view = "" } = useParams();
  const { can } = useAuth();
  const n = NAV.find((x) => x.to === `/${view}`);
  const C = WINDOW_VIEWS[view] ?? (n && allowed(n, can) ? PAGES[n.to] : null);
  const label = n?.label ?? `PRISM-COCKPIT · ${view.toUpperCase()}`;
  return (
    <div className="window-root">
      <div className="topbar" style={{ minHeight: 36 }}><Logo size={22} /><b className="din">{label}</b><span className="spacer" /><span className="tag neutral dashed">LAB-SYNTHETIC · DETACHED WINDOW</span></div>
      <div style={{ flex: 1, overflow: "auto", padding: WINDOW_VIEWS[view] ? 0 : 12, display: "flex", flexDirection: "column" }}>
        {C ? <C /> : <Empty>Unknown or unauthorised view “{view}”.</Empty>}
      </div>
    </div>
  );
}

function Gate() {
  const { user, loading, locked } = useAuth();
  const [booted, setBooted] = useState(sessionStorage.getItem("prism.booted") === "1");
  if (!booted) return <Startup onDone={() => { sessionStorage.setItem("prism.booted", "1"); setBooted(true); }} />;
  if (loading) return <Loading what="session" />;
  if (!user) return <Login />;
  if (user.must_change_password) return <ChangePassword forced />;
  return (
    <LiveProvider>
      {locked && <LockScreen />}
      <Suspense fallback={<Loading what="module" />}>
        <Routes>
          <Route path="/window/:view" element={<WindowView />} />
          {Object.keys(PAGES).map((p) => <Route key={p} path={p} element={<Shell><Guard path={p} /></Shell>} />)}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </LiveProvider>
  );
}

export function App() { return <AuthProvider><Gate /></AuthProvider>; }
