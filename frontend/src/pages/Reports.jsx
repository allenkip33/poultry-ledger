import { Fragment } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { session } from "../api.js";
import { useToast } from "../components/Dialogs.jsx";
import { Loaded, Select, Table } from "../components/ui.jsx";
import { kes } from "../format.js";
import { useApi, useSession } from "../hooks.js";

const TABS = [["weekly", "Weekly summary"], ["pnl", "Batch P&L"], ["losses", "Loss report"], ["cashflow", "Cash flow"]];
const n = v => (v == null ? "" : Number(v).toLocaleString("en-KE", { maximumFractionDigits: 2 }));
const neg = v => (+v < 0 ? { color: "var(--bad)" } : undefined);

/** CSV with the header the server writes: date, user and filter (spec 4.9). */
async function downloadCsv(name, batch, toast) {
  const url = `/api/reports/${name}?format=csv${batch ? `&batch=${encodeURIComponent(batch)}` : ""}`;
  const res = await fetch(url, { headers: { Authorization: `Bearer ${session.token}` } }).catch(() => null);
  if (!res?.ok) { toast("Export failed. Check your connection."); return; }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = (res.headers.get("content-disposition") || "").match(/filename="(.+)"/)?.[1] || `${name}.csv`;
  document.body.append(a); a.click(); a.remove();
}

const Pairs = ({ rows }) => (
  <dl className="money">{rows.filter(Boolean).map(([k, v, style]) => (
    <Fragment key={k}><dt>{k}</dt><dd style={style}>{v}</dd></Fragment>
  ))}</dl>
);

const RENDER = {
  weekly: rows => <Table rows={rows} empty="No activity yet." columns={[
    { label: "Week", key: "week_start" }, { label: "Feed bags", render: r => n(r.feed_bags), right: true },
    { label: "Feed cost", render: r => kes(r.feed_cost), right: true }, { label: "Deaths", key: "deaths", right: true },
    { label: "Mortality", render: r => `${r.mortality_pct}%`, right: true }, { label: "Sold", key: "birds_sold", right: true },
    { label: "Received", render: r => kes(r.received), right: true }, { label: "Costs", render: r => kes(r.costs), right: true },
    { label: "Cost / bird sold", render: r => r.cost_per_bird_sold ? kes(r.cost_per_bird_sold) : "–", right: true },
    { label: "Margin", render: r => <span style={neg(r.margin)}>{kes(r.margin)}</span>, right: true },
  ]} />,

  pnl: d => (
    <div className="grid two">
      <div>
        <h2>Expenses, {d.batch}</h2>
        <Table rows={d.categories.map(c => ({ ...c, id: c.category }))} empty="No costs recorded." columns={[
          { label: "Category", key: "category" }, { label: "Paid", render: r => kes(r.paid), right: true },
          { label: "On credit", render: r => +r.owed ? kes(r.owed) : "–", right: true },
          { label: "Total", render: r => kes(r.total), right: true }]} />
        <Pairs rows={[
          ["Total costs", kes(d.costs_total)],
          [`Per bird received (${d.birds_received})`, d.cost_per_bird_received ? kes(d.cost_per_bird_received) : "–"],
          [`Per bird sold (${d.birds_sold})`, d.cost_per_bird_sold ? kes(d.cost_per_bird_sold) : "–"],
          d.general_overhead != null && ["General overhead (not in batches)", kes(d.general_overhead)],
        ]} />
      </div>
      <div>
        <h2>Profit</h2>
        <Pairs rows={[
          ["Sales", kes(d.sales_total)], ["Received", kes(d.sales_received)], ["Still owed", kes(d.receivable)],
          ["Costs paid", kes(d.costs_paid)], ["Realized profit", kes(d.realized_profit), neg(d.realized_profit)],
          [`Live birds at cost (${d.live_birds}, not profit)`, kes(d.live_birds_at_cost)],
          ["Projected profit", kes(d.projected_profit), neg(d.projected_profit)],
        ]} />
      </div>
    </div>
  ),

  losses: d => (
    <div>
      <div className="grid two" style={{ marginBottom: 14 }}>
        <div><h2>By cause</h2><Pairs rows={Object.entries(d.by_cause)} /></div>
        <div><h2>By recorded-by</h2><Pairs rows={Object.entries(d.by_recorded_by)} /></div>
      </div>
      <h2>Entries</h2>
      <Table rows={d.rows} empty="No losses recorded." columns={[
        { label: "Date", key: "date" }, { label: "Batch", key: "batch" }, { label: "Type", key: "type" },
        { label: "Cause / report", render: r => r.type === "theft"
          ? `${(r.reported_to || "").replace("_", " ")} ${r.report_reference || ""}` : r.cause || "" },
        { label: "Count", key: "count", right: true }, { label: "Recorded by", render: r => r.recorded_by || "" }]} />
    </div>
  ),

  cashflow: rows => <Table rows={rows.map(r => ({ ...r, id: r.week }))} empty="No money recorded yet." columns={[
    { label: "Week", key: "week_start" }, { label: "Money in", render: r => kes(r.money_in), right: true },
    { label: "Money out", render: r => kes(r.money_out), right: true },
    { label: "Net", render: r => <span style={neg(r.net)}>{kes(r.net)}</span>, right: true },
    { label: "Receipts", render: r => `${r.receipts_matched} matched${r.receipts_partial ? `, ${r.receipts_partial} part` : ""}`
      + `${r.receipts_unmatched ? `, ${r.receipts_unmatched} unmatched` : ""}` }]} />,
};

export default function Reports() {
  const user = useSession();
  const toast = useToast();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const tab = params.get("tab") || "weekly";
  const batch = params.get("batch") || "";
  const batches = useApi("/api/batches");
  const filtered = batch && tab !== "cashflow";
  const data = useApi(`/api/reports/${tab}${filtered ? `?batch=${encodeURIComponent(batch)}` : ""}`);
  const go = (t, b) => navigate(`/reports?tab=${t}${b ? `&batch=${encodeURIComponent(b)}` : ""}`);
  return (
    <div>
      <h1>Reports</h1>
      <div className="tabs no-print" role="tablist">
        {TABS.map(([id, l]) => (
          <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""}
            onClick={() => go(id, batch)}>{l}</button>
        ))}
      </div>
      <div className="row no-print" style={{ marginBottom: 14 }}>
        {tab !== "cashflow" && (
          <div style={{ minWidth: 200 }}>
            <Select aria-label="Filter by batch" value={batch} onChange={v => go(tab, v)}
              options={[["", "All batches"], ...(batches.data || []).map(b => [b.code, `Batch ${b.code}`])]} />
          </div>
        )}
        <span className="spacer" />
        <button className="btn" onClick={() => downloadCsv(tab, filtered ? batch : "", toast)}>Export CSV</button>
        <button className="btn" onClick={() => window.print()}>Print or save as PDF</button>
      </div>
      <p className="muted">Generated {new Date().toLocaleString("en-GB")} by {user.name} · {filtered ? `batch ${batch}` : "all batches"}</p>
      <div className="card"><Loaded result={data}>{RENDER[tab]}</Loaded></div>
    </div>
  );
}
