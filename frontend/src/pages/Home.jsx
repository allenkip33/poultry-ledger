import { useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { MortalityHeat, SalesBars } from "../components/Charts.jsx";
import { Chip, Loaded, Select } from "../components/ui.jsx";
import { fmtWhen, kes, pct, titleCase } from "../format.js";
import { useApi, useLedgerChanged, useSession } from "../hooks.js";
import { AttentionList } from "./More.jsx";

export function StockBlock({ code, s }) {
  const share = n => `${(100 * n / s.received).toFixed(1)}%`;
  const cells = [["Alive", s.alive], ["Dead", s.dead, "dead"], ["Stolen", s.stolen, "stolen"], ["Sold", s.sold, "sold"], ["Gap", s.gap]];
  return (
    <div>
      {s.gap !== 0 && <div className="gapbar" role="alert">Gap: {s.gap_text}</div>}
      <div className="stockrow">
        {cells.map(([label, n, kind]) => {
          const body = <>
            <div className="n" style={label === "Gap" && n ? { color: "var(--bad)" } : undefined}>{n}</div>
            <div className="l">{label}</div>
          </>;
          return kind
            ? <Link key={label} to={`/entries?batch=${encodeURIComponent(code)}&kind=${kind}`}>{body}</Link>
            : <div key={label} className="cellbox">{body}</div>;
        })}
      </div>
      <div className="progress" role="img" aria-label={`Alive ${s.alive}, dead ${s.dead}, stolen ${s.stolen}, sold ${s.sold}`}>
        <span style={{ width: share(s.sold), background: "var(--seq-3)" }} />
        <span style={{ width: share(s.dead + s.culled + s.transferred_out), background: "var(--seq-2)" }} />
        <span style={{ width: share(s.stolen), background: "var(--bad)" }} />
      </div>
      <div className="legend">
        <span><i style={{ background: "var(--seq-3)" }} />Sold</span>
        <span><i style={{ background: "var(--seq-2)" }} />Dead or culled</span>
        <span><i style={{ background: "var(--bad)" }} />Stolen</span>
        <span><i style={{ background: "var(--seq-0)" }} />Alive</span>
      </div>
      <div className="muted" style={{ marginTop: 6 }}>
        Sold and removed: {s.removed} of {s.received} birds ({Math.round(100 * s.removed / s.received)}%)
        {s.last_head_count ? ` · last head count ${s.last_head_count.count} on ${s.last_head_count.counted_on}` : " · no head count yet"}
      </div>
    </div>
  );
}

export function BatchCard({ b, user }) {
  const s = b.stock;
  return (
    <Link className="card" to={`/batches/${encodeURIComponent(b.code)}`}>
      <div className="row between">
        <strong>Batch {b.code}</strong>
        <span className="row">{s.gap ? <Chip status="gap">Gap {s.gap}</Chip> : <Chip status="balanced" />}
          {b.status === "closed" && <Chip status="closed" />}</span>
      </div>
      <div className="row" style={{ marginTop: 8, gap: 22 }}>
        <div className="kpi"><div className="value">{s.alive}</div><div className="sub">alive of {s.received}</div></div>
        <div className="kpi"><div className="value">{pct(b.mortality_week.pct)}</div>
          <div className="sub">mortality this week ({b.mortality_week.deaths})</div></div>
        <div className="kpi"><div className="value">{b.age_days}d</div><div className="sub">age</div></div>
      </div>
      {user.sees_money && b.money && (
        <div className="muted" style={{ marginTop: 6 }}>
          Realized profit <strong style={+b.money.realized_profit < 0 ? { color: "var(--bad)" } : undefined}>
            {kes(b.money.realized_profit)}</strong> · live birds at cost {kes(b.money.live_birds_at_cost)}
        </div>
      )}
    </Link>
  );
}

const STOCK_LABEL = { death: "Death", theft: "Theft", cull: "Cull", transfer_out: "Transfer out", sale: "Sold",
  sick_recovered: "Sick, recovered" };
const ENTRY_ICON = { stock: "D", sale: "S", payment: "P", expense: "E" };

export function EntryLine({ e }) {
  let title, detail, status = null;
  if (e.kind === "stock") {
    title = `${STOCK_LABEL[e.type]} · ${e.count}`;
    detail = [e.cause, fmtWhen(e.created_at), e.recorded_by].filter(Boolean).join(" · ");
    if (e.conflict) status = <Chip status="conflict" />;
  } else if (e.kind === "sale") {
    title = `Sale · ${e.birds} birds`; detail = `${e.buyer} · ${kes(e.total)}`; status = <Chip status={e.status} />;
  } else if (e.kind === "payment") {
    title = `Payment · ${kes(e.amount)}`; detail = [e.mpesa_code, e.payer].filter(Boolean).join(" · ") || e.method;
    status = <Chip status={e.status} />;
  } else {
    title = `${titleCase(e.category)} · ${kes(e.amount)}`;
    detail = [e.batch ? `Batch ${e.batch}` : e.overhead ? "General overhead" : "No batch", e.supplier].filter(Boolean).join(" · ");
  }
  if (e.reversed) status = <Chip status="reversed" />;
  return (
    <li>
      <div className="icon">{ENTRY_ICON[e.kind]}</div>
      <div className="body"><div className="t">{title}</div><div className="d">{detail}</div></div>
      {status}
    </li>
  );
}

function TodayCard({ tasks, canWrite }) {
  if (!tasks.length) return null;
  const formFor = t => t.kind === "feed" ? `/record/feed?batch=${t.batch}&task_id=${t.id}`
    : `/record/expense?batch=${t.batch}&category=${t.kind === "vaccine" ? "vaccine" : "other"}&task_id=${t.id}&note=${encodeURIComponent(t.title)}`;
  return (
    <div className="card">
      <h2>Today</h2>
      <ul className="list">{tasks.map(t => (
        <li key={t.id}>
          <div className="icon">{t.kind === "vaccine" ? "V" : t.kind === "feed" ? "F" : "•"}</div>
          <div className="body"><div className="t">{t.title}</div>
            <div className="d">Batch {t.batch}{t.overdue ? ` · overdue since ${t.due_on}` : ""}</div></div>
          {canWrite && <Link className="btn small" to={formFor(t)}>Mark done</Link>}
        </li>
      ))}</ul>
    </div>
  );
}

function summarize(items, count) {
  const counts = {};
  for (const i of items) counts[i.chip] = (counts[i.chip] || 0) + 1;
  const text = Object.entries(counts).map(([k, n]) => `${n} ${k.toLowerCase()}`).join(" · ");
  return count > items.length ? `${text} · and more` : text;
}

function Kpi({ to, label, value, sub, negative }) {
  const body = <>
    <div className="label">{label}</div>
    <div className={`value ${negative ? "neg" : ""}`}>{value}</div>
    <div className="sub">{sub}</div>
  </>;
  return to ? <Link className="card kpi" to={to}>{body}</Link> : <div className="card kpi">{body}</div>;
}

export default function Home() {
  const user = useSession();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const code = params.get("batch") || localStorage.getItem("pl.lastBatch") || "";
  const dash = useApi(`/api/dashboard${code ? `?batch=${encodeURIComponent(code)}` : ""}`);
  const multi = dash.data && dash.data.batches.length > 1;
  const cards = useApi(multi ? "/api/batches?include_closed=0" : null);
  useLedgerChanged(dash.reload);

  // A remembered batch that was closed or removed: forget it and show the default.
  const missing = dash.error?.status === 404 && code;
  useEffect(() => {
    if (!missing) return;
    localStorage.removeItem("pl.lastBatch");
    if (params.get("batch")) navigate("/home", { replace: true }); else dash.reload();
  }, [missing]);

  return <Loaded result={dash}>{d => {
    const b = d.batch;
    return (
      <div>
        {d._stale && <div className="form-warn">You are offline. Showing the last figures saved on this phone.</div>}
        {d.attention.count > 0 && (
          <Link className="banner" to="/attention">
            <span className="count">{d.attention.count}</span>
            <div><strong>Needs attention</strong>
              <div className="muted" style={{ color: "inherit" }}>{summarize(d.attention.items, d.attention.count)}</div></div>
          </Link>
        )}
        {!b ? (
          <div className="card empty">No open batches yet.{" "}
            {user.role === "owner" ? <Link to="/batches/new">Add the first batch</Link> : "Ask the owner to add one."}</div>
        ) : (
          <>
            <div className="row between" style={{ marginBottom: 12 }}>
              <h1 style={{ margin: 0 }}>{user.sees_money ? "Dashboard" : "Today on the farm"}</h1>
              {d.batches.length > 1
                ? <Select style={{ width: "auto" }} aria-label="Batch" value={b.code}
                    options={d.batches.map(c => [c, `Batch ${c}`])}
                    onChange={v => { localStorage.setItem("pl.lastBatch", v); navigate(`/home?batch=${v}`); }} />
                : <span className="role-pill">Batch {b.code}</span>}
            </div>

            <div className="grid kpis" style={{ marginBottom: 14 }}>
              <Kpi to={`/batches/${b.code}`} label="Birds alive" value={b.stock.alive} sub={`of ${b.stock.received} received`} />
              {user.sees_money && d.money ? <>
                <Kpi to={`/entries?batch=${b.code}&kind=received`} label="Sales received" value={kes(d.money.sales_received)}
                  sub={`${d.money.paying_buyers} buyers · ${d.money.birds_sold} birds sold`} />
                <Kpi to={`/entries?batch=${b.code}&kind=costs`} label="Costs paid" value={kes(d.money.costs_paid)}
                  sub="chicks, feed, vaccines, labour, transport" />
                <Kpi label="Realized profit" value={kes(d.money.realized_profit)} negative={+d.money.realized_profit < 0}
                  sub={`excludes ${b.stock.alive} live birds (${kes(d.money.live_birds_at_cost)} at cost)`} />
              </> : <>
                <Kpi label="Mortality this week" value={pct(b.mortality_week.pct)} sub={`${b.mortality_week.deaths} deaths`} />
                <Kpi label="Survival" value={pct(b.stock.survival_pct)} sub={`${b.stock.dead} deaths since day 1`} />
                <Kpi to={`/record/stock?batch=${b.code}`} label="Quick entry" value="＋" sub="Record a death or loss" />
              </>}
            </div>

            <div className="grid dash">
              <div className="stack">
                <div className="card">
                  <h2>Batch {b.code} stock {b.stock.gap ? <Chip status="gap" /> : <Chip status="balanced" />}
                    <span className="spacer" /><span className="kpi"><strong>{pct(b.stock.survival_pct)}</strong> survival</span></h2>
                  <StockBlock code={b.code} s={b.stock} />
                </div>
                <div className="card">
                  <h2>Mortality, last 8 weeks <small>deaths per day</small></h2>
                  <MortalityHeat grid={d.mortality_grid} />
                </div>
              </div>
              <div className="stack">
                {user.sees_money && d.sales_by_week && (
                  <div className="card"><h2>Sales by week <small>KES</small></h2><SalesBars weeks={d.sales_by_week} /></div>
                )}
                {d.attention.count > 0 && (
                  <div className="card">
                    <h2>Needs attention <small>{d.attention.count} open</small><span className="spacer" /><Link to="/attention">See all</Link></h2>
                    <AttentionList items={d.attention.items} compact onChange={dash.reload} />
                  </div>
                )}
                <TodayCard tasks={d.today} canWrite={user.can_write} />
                <div className="card">
                  <h2>Recent entries</h2>
                  {d.recent.length
                    ? <ul className="list">{d.recent.map(e => <EntryLine key={`${e.kind}${e.id}`} e={e} />)}</ul>
                    : <div className="empty">Nothing recorded yet.</div>}
                  {user.can_write && <Link className="btn primary block" to="/record" style={{ marginTop: 10 }}>Record entry</Link>}
                </div>
              </div>
            </div>

            {multi && cards.data && (
              <>
                <h2 style={{ marginTop: 18 }}>All open batches</h2>
                <div className="grid two">{cards.data.map(c => <BatchCard key={c.code} b={c} user={user} />)}</div>
              </>
            )}
          </>
        )}
      </div>
    );
  }}</Loaded>;
}
