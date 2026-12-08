import { lazy, Suspense, useEffect, useState } from "react";
import { HashRouter, Link, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { flush, get, login } from "./api.js";
import { AskProvider, ToastProvider } from "./components/Dialogs.jsx";
import { ErrorBox, Field } from "./components/ui.jsx";
import { useDebounced, useLedgerChanged, useSession, useSyncStatus } from "./hooks.js";
import Home from "./pages/Home.jsx";
import { ExpenseForm, FeedForm, HeadCountForm, PaymentForm, RecordHub, SaleForm, StockForm } from "./pages/Record.jsx";
import { BatchDetail, Batches, Entries, NewBatch } from "./pages/Batches.jsx";
// Owner and accountant screens load on first use; field phones rarely open them.
const Cash = lazy(() => import("./pages/Cash.jsx").then(m => ({ default: m.Cash })));
const MatchPayment = lazy(() => import("./pages/Cash.jsx").then(m => ({ default: m.MatchPayment })));
const Reports = lazy(() => import("./pages/Reports.jsx"));
import { Attention, Settings, SyncQueue } from "./pages/More.jsx";

const ICONS = {
  home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  record: "M12 5v14M5 12h14",
  batches: "M4 6h16M4 12h16M4 18h10",
  cash: "M3 7h18v10H3zM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  reports: "M5 20V10M12 20V4M19 20v-7",
  settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 12h2M18 12h2M12 4v2M12 18v2",
};
const Icon = ({ name }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d={ICONS[name]} />
  </svg>
);

// Which roles see which sections (spec section 2).
const ALL = ["owner", "attendant", "accountant"];
const NAV = [
  { id: "home", label: "Home", roles: ALL },
  { id: "record", label: "Record", roles: ["owner", "attendant"] },
  { id: "batches", label: "Batches", roles: ALL },
  { id: "cash", label: "Cash", roles: ["owner", "accountant"] },
  { id: "reports", label: "Reports", roles: ["owner", "accountant"] },
  { id: "settings", label: "Settings", roles: ALL },
];

const TITLES = [
  [/^\/home/, "Dashboard"], [/^\/record\/stock/, "Record stock event"], [/^\/record\/headcount/, "Count birds"],
  [/^\/record\/feed/, "Record feed"], [/^\/record\/expense/, "Record expense"], [/^\/record\/sale/, "Record sale"],
  [/^\/record\/payment/, "Record payment"], [/^\/record/, "Record"], [/^\/batches\/new/, "New batch"],
  [/^\/batches\/.+/, "Batch"], [/^\/batches/, "Batches"], [/^\/entries/, "Entries"], [/^\/cash\/match/, "Match payment"],
  [/^\/cash/, "Cash"], [/^\/reports/, "Reports"], [/^\/attention/, "Needs attention"], [/^\/settings/, "Settings"],
  [/^\/sync/, "Waiting to sync"],
];

function useAttentionCount(user) {
  const [count, setCount] = useState(0);
  const load = () => user && get("/api/attention").then(items => setCount(items.length)).catch(() => {});
  useEffect(() => { load(); }, [user?.id]);
  useLedgerChanged(load);
  return count;
}

function Nav({ user, attention }) {
  const { pathname } = useLocation();
  const section = pathname.startsWith("/sync") ? "record" : pathname.startsWith("/entries") ? "batches"
    : pathname.startsWith("/attention") ? "home" : pathname.split("/")[1];
  return (
    <nav className="nav" aria-label="Main">
      <div className="brand"><span>PL</span>Poultry Ledger</div>
      {NAV.filter(n => n.roles.includes(user.role)).map(n => (
        <NavLink key={n.id} to={`/${n.id}`} className={section === n.id ? "active" : ""}
          aria-current={section === n.id ? "page" : undefined}>
          <Icon name={n.id} /><span>{n.label}</span>
          {n.id === "home" && attention > 0 && <span className="badge" aria-label={`${attention} need attention`}>{attention}</span>}
        </NavLink>
      ))}
      <div className="nav-foot">{user.name}<br />{user.role}</div>
    </nav>
  );
}

function SyncChip() {
  const s = useSyncStatus();
  const text = { synced: "Synced", saving: "Saving…", offline: s.count ? `Offline (${s.count} waiting)` : "Offline",
    conflict: "Needs fixing" }[s.state];
  return <Link className={`sync ${s.state}`} to="/sync" title="Sync status"><span className="dot" />{text}</Link>;
}

function Search({ user }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const term = useDebounced(q.trim(), 250);
  useEffect(() => {
    if (term.length < 2) { setResults(null); return; }
    get(`/api/search?q=${encodeURIComponent(term)}`).then(setResults).catch(() => setResults([]));
  }, [term]);
  const href = r => r.type === "batch" ? `/batches/${r.code}` : r.type === "buyer" ? `/cash?buyer_id=${r.id}` : `/cash/match/${r.id}`;
  return (
    <div className="search">
      <input type="search" aria-label="Search" value={q} onChange={e => setQ(e.target.value)}
        placeholder={user.role === "attendant" ? "Search batch" : "Search batch, buyer, or M-Pesa code"} />
      {results && (
        <div className="search-results">
          {results.length ? results.map((r, i) => (
            <Link key={i} to={href(r)} onClick={() => { setQ(""); setResults(null); }}>{r.label}</Link>
          )) : <div className="empty">No match</div>}
        </div>
      )}
    </div>
  );
}

function Topbar({ user }) {
  const { pathname } = useLocation();
  const title = (TITLES.find(([re]) => re.test(pathname)) || [null, "Poultry Ledger"])[1];
  return (
    <header className="topbar">
      <div className="title">{title}</div>
      <Search user={user} />
      <SyncChip />
      <span className="role-pill">{user.role[0].toUpperCase() + user.role.slice(1)}</span>
    </header>
  );
}

function Login() {
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  return (
    <main id="view">
      <form className="card login" onSubmit={async e => {
        e.preventDefault(); setError(null);
        try { await login(phone.trim(), password); flush(); } catch (err) { setError(err); }
      }}>
        <h1>Sign in</h1>
        <ErrorBox error={error} />
        <Field label="Phone number">
          <input name="phone" type="tel" inputMode="tel" autoComplete="username" required autoFocus
            value={phone} onChange={e => setPhone(e.target.value)} />
        </Field>
        <Field label="Password">
          <input name="password" type="password" autoComplete="current-password" required
            value={password} onChange={e => setPassword(e.target.value)} />
        </Field>
        <button className="btn primary block" type="submit">Sign in</button>
      </form>
    </main>
  );
}

/** Route guard: a role without access is sent home. */
const Allow = ({ user, roles, children }) => (roles.includes(user.role) ? children : <Navigate to="/home" replace />);

function ScrollTop() {
  const { pathname, search } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname, search]);
  return null;
}

function Shell({ user }) {
  const attention = useAttentionCount(user);
  const writers = ["owner", "attendant"], money = ["owner", "accountant"];
  return (
    <div className="shell">
      <Nav user={user} attention={attention} />
      <div className="main">
        <Topbar user={user} />
        <main id="view" tabIndex={-1}>
          <ScrollTop />
          <Suspense fallback={<div className="empty">Loading…</div>}>
          <Routes>
            <Route path="/home" element={<Home />} />
            <Route path="/record" element={<RecordHub />} />
            <Route path="/record/stock" element={<Allow user={user} roles={writers}><StockForm /></Allow>} />
            <Route path="/record/headcount" element={<Allow user={user} roles={writers}><HeadCountForm /></Allow>} />
            <Route path="/record/feed" element={<Allow user={user} roles={writers}><FeedForm /></Allow>} />
            <Route path="/record/expense" element={<Allow user={user} roles={writers}><ExpenseForm /></Allow>} />
            <Route path="/record/sale" element={<Allow user={user} roles={writers}><SaleForm /></Allow>} />
            <Route path="/record/payment" element={<Allow user={user} roles={writers}><PaymentForm /></Allow>} />
            <Route path="/batches" element={<Batches />} />
            <Route path="/batches/new" element={<Allow user={user} roles={["owner"]}><NewBatch /></Allow>} />
            <Route path="/batches/:code" element={<BatchDetail />} />
            <Route path="/entries" element={<Entries />} />
            <Route path="/cash" element={<Allow user={user} roles={money}><Cash /></Allow>} />
            <Route path="/cash/match/:id" element={<Allow user={user} roles={money}><MatchPayment /></Allow>} />
            <Route path="/reports" element={<Allow user={user} roles={money}><Reports /></Allow>} />
            <Route path="/attention" element={<Attention />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/sync" element={<SyncQueue />} />
            <Route path="*" element={<Navigate to="/home" replace />} />
          </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  const user = useSession();
  useEffect(() => { if (user) flush(); }, [user?.id]);
  return (
    <HashRouter>
      <ToastProvider>
        <AskProvider>
          {user ? <Shell user={user} /> : <Login />}
        </AskProvider>
      </ToastProvider>
    </HashRouter>
  );
}

