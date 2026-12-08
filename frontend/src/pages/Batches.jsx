import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { send } from "../api.js";
import { Modal, useAsk, useToast } from "../components/Dialogs.jsx";
import { Chip, ErrorBox, Field, Loaded, Select, Table } from "../components/ui.jsx";
import { fmtDate, fmtWhen, human, kes, today } from "../format.js";
import { ledgerChanged, useApi, useSession } from "../hooks.js";
import { BatchCard } from "./Home.jsx";

export function Batches() {
  const user = useSession();
  const cards = useApi("/api/batches");
  return <Loaded result={cards}>{list => {
    const open = list.filter(c => c.status === "open"), closed = list.filter(c => c.status === "closed");
    return (
      <div>
        <div className="row between">
          <h1>Batches</h1>
          {user.role === "owner" && <Link className="btn primary" to="/batches/new">New batch</Link>}
        </div>
        {open.length ? <div className="grid two">{open.map(c => <BatchCard key={c.code} b={c} user={user} />)}</div>
          : <div className="card empty">No open batches.</div>}
        {closed.length > 0 && <>
          <h2 style={{ marginTop: 18 }}>Closed</h2>
          <div className="grid two">{closed.map(c => <BatchCard key={c.code} b={c} user={user} />)}</div>
        </>}
      </div>
    );
  }}</Loaded>;
}

export function NewBatch() {
  const navigate = useNavigate();
  const toast = useToast();
  const [f, setF] = useState({ code: "", placed_on: today(), chicks: "", cost: "400", target: "", supplier: "", method: "cash" });
  const [error, setError] = useState(null);
  const bind = k => ({ value: f[k], onChange: e => setF({ ...f, [k]: e.target.value }) });
  return (
    <form className="card form" onSubmit={async e => {
      e.preventDefault(); setError(null);
      try {
        const b = await send("POST", "/api/batches", {
          code: f.code.trim(), placed_on: f.placed_on, chicks_received: +f.chicks, cost_per_bird: +f.cost,
          target_price_per_bird: +f.target, supplier: f.supplier.trim() || null, chick_payment_method: f.method });
        toast(`Batch ${b.code} added`); ledgerChanged();
        navigate(`/batches/${b.code}`);
      } catch (err) { setError(err); }
    }}>
      <h1>New batch</h1>
      <ErrorBox error={error} />
      <Field label="Batch code"><input required placeholder="2026-B08" pattern="[A-Za-z0-9-]{2,20}" {...bind("code")} /></Field>
      <Field label="Chicks arrived on"><input type="date" required {...bind("placed_on")} /></Field>
      <Field label="Chicks received"><input type="number" inputMode="numeric" min={1} required {...bind("chicks")} /></Field>
      <div className="grid two">
        <Field label="Cost per chick (KES)"><input type="number" inputMode="decimal" min={1} step="any" required {...bind("cost")} /></Field>
        <Field label="Target price per bird (KES)"><input type="number" inputMode="decimal" min={1} step="any" required {...bind("target")} /></Field>
      </div>
      <Field label="Supplier"><input placeholder="Hatchery name (optional)" {...bind("supplier")} /></Field>
      <Field label="Chicks paid by" hint="The chick purchase is saved as the batch's first cost.">
        <Select value={f.method} onChange={v => setF({ ...f, method: v })}
          options={[["cash", "Cash"], ["mpesa", "M-Pesa"], ["bank", "Bank"], ["credit", "On credit"]]} />
      </Field>
      <button className="btn primary block" type="submit">Add batch</button>
    </form>
  );
}

function TaskForm({ code, onAdded }) {
  const toast = useToast();
  const [title, setTitle] = useState("");
  const [due, setDue] = useState(today());
  const [kind, setKind] = useState("vaccine");
  return (
    <form className="row" style={{ marginTop: 10 }} onSubmit={async e => {
      e.preventDefault();
      try { await send("POST", `/api/batches/${code}/tasks`, { title, due_on: due, kind }); toast("Task added"); setTitle(""); onAdded(); }
      catch (err) { toast(err.message); }
    }}>
      <div style={{ flex: 2, minWidth: 160 }}><input required aria-label="Task" placeholder="e.g. Newcastle booster" value={title} onChange={e => setTitle(e.target.value)} /></div>
      <div style={{ flex: 1, minWidth: 120 }}><Select aria-label="Kind" value={kind} onChange={setKind} options={[["vaccine", "Vaccine"], ["feed", "Feed"], ["other", "Other"]]} /></div>
      <div style={{ flex: 1, minWidth: 140 }}><input type="date" aria-label="Due" required value={due} onChange={e => setDue(e.target.value)} /></div>
      <button className="btn" type="submit">Add task</button>
    </form>
  );
}

export function BatchDetail() {
  const { code } = useParams();
  const user = useSession();
  const ask = useAsk();
  const toast = useToast();
  const res = useApi(`/api/batches/${encodeURIComponent(code)}`);
  return <Loaded result={res}>{b => {
    const s = b.stock;
    const ent = kind => `/entries?batch=${encodeURIComponent(code)}&kind=${kind}`;
    const stockRows = [["Chicks received", s.received], ["Alive", s.alive], ["Dead", s.dead, "dead"], ["Stolen", s.stolen, "stolen"],
      ["Sold", s.sold, "sold"], ["Culled", s.culled, "culled"], ["Transferred out", s.transferred_out, "transferred"],
      ["Sick, recovered (not a loss)", s.sick_recovered, "health"]]
      .filter(([, n, k]) => n || !k || ["dead", "stolen", "sold"].includes(k));
    const closing = b.status === "open";
    const m = b.money;

    async function toggleStatus() {
      const reason = await ask({ title: closing ? `Close batch ${code}?` : `Reopen batch ${code}?`, input: true, danger: closing,
        confirm: closing ? "Close batch" : "Reopen",
        message: closing && s.alive ? `${s.alive} birds are still alive. Give a reason for closing anyway.` : "Give a reason." });
      if (!reason) return;
      try { await send("POST", `/api/batches/${code}/${closing ? "close" : "reopen"}`, { reason }); toast("Done"); ledgerChanged(); res.reload(); }
      catch (err) { toast(err.message); }
    }

    return (
      <div>
        <div className="row between">
          <h1>Batch {b.code}</h1>
          <div className="row"><Chip status={b.status} />{s.gap ? <Chip status="gap">Gap {s.gap}</Chip> : <Chip status="balanced" />}</div>
        </div>
        <p className="muted">Placed {fmtDate(b.placed_on, { day: "numeric", month: "short", year: "numeric" })} · day {b.age_days} ·
          mortality this week {b.mortality_week.pct}% ({b.mortality_week.deaths} deaths)</p>

        <div className="card">
          <h2>Stock</h2>
          {s.gap !== 0 && <div className="gapbar" role="alert">{s.gap_text}</div>}
          <dl className="money">
            {stockRows.map(([l, n, k]) => [<dt key={l + "t"}>{l}</dt>, <dd key={l + "d"}>{k ? <Link to={ent(k)}>{n}</Link> : n}</dd>])}
            <dt>Gap</dt>
            <dd style={{ color: s.gap ? "var(--bad)" : "var(--good)" }}>{s.gap} birds · {s.gap ? "Not balanced" : "Balanced"}</dd>
          </dl>
          <div className="muted" style={{ marginTop: 8 }}>{s.last_head_count
            ? `Last head count: ${s.last_head_count.count} birds on ${s.last_head_count.counted_on}.`
            : "No head count recorded yet. Count the birds to check for a gap."}</div>
          {user.can_write && b.status === "open" && (
            <div className="row" style={{ marginTop: 12 }}>
              <Link className="btn primary" to={`/record/stock?batch=${code}`}>Record death or loss</Link>
              <Link className="btn" to={`/record/headcount?batch=${code}`}>Count birds</Link>
              <Link className="btn" to={`/record/sale?batch=${code}`}>Record sale</Link>
            </div>
          )}
        </div>

        {user.sees_money && m && (
          <div className="card">
            <h2>Money <small>money actually received and paid</small></h2>
            <dl className="money">
              <dt>Sales confirmed (received)</dt><dd><Link to={ent("received")}>{kes(m.sales_received)} across {m.paying_buyers} buyers</Link></dd>
              <dt>Still owed by buyers</dt><dd><Link to={ent("open")}>{kes(m.receivable)}</Link></dd>
              <dt>Costs paid (chicks, feed, vaccines, labour, transport)</dt><dd><Link to={ent("costs")}>{kes(m.costs_paid)}</Link></dd>
              {+m.costs_owed > 0 && <><dt>Costs on credit (not yet paid)</dt><dd><Link to={ent("owed")}>{kes(m.costs_owed)}</Link></dd></>}
              <dt>Realized profit</dt><dd style={+m.realized_profit < 0 ? { color: "var(--bad)" } : undefined}>{kes(m.realized_profit)}</dd>
              <dt>Live birds at cost (not profit)</dt><dd>{s.alive} × {kes(b.cost_per_bird)} = {kes(m.live_birds_at_cost)}</dd>
              <dt>Projected profit</dt><dd>{kes(m.projected_profit)}</dd>
            </dl>
            <p className="muted">Projected = realized profit + money still owed + {s.alive} live birds at the target price
              ({kes(m.live_birds_at_price)}) − costs on credit.</p>
          </div>
        )}

        <div className="card">
          <h2>Scheduled tasks</h2>
          {b.tasks.length ? (
            <ul className="list">{b.tasks.map(t => (
              <li key={t.id}>
                <div className="icon">{t.kind === "vaccine" ? "V" : t.kind === "feed" ? "F" : "•"}</div>
                <div className="body"><div className="t">{t.title}</div><div className="d">Due {t.due_on}</div></div>
                <Chip status={t.done ? "done" : "due"} />
              </li>
            ))}</ul>
          ) : <div className="empty">No tasks scheduled.</div>}
          {user.role === "owner" && b.status === "open" && <TaskForm code={code} onAdded={res.reload} />}
        </div>

        {user.role === "owner" && (
          <div className="card">
            <h2>{closing ? "Close batch" : "Reopen batch"}</h2>
            <p className="muted">{closing ? "Closing hides the batch from attendants and stops new entries."
              : "Reopening lets entries be recorded again. The reason is kept in the history."}</p>
            <button className={`btn ${closing ? "danger" : ""}`} onClick={toggleStatus}>{closing ? "Close batch" : "Reopen batch"}</button>
          </div>
        )}
      </div>
    );
  }}</Loaded>;
}

// ---------------------------------------------------------------- drill-down

const KIND_TITLE = { dead: "Deaths", stolen: "Thefts", sold: "Birds sold", culled: "Culls", transferred: "Transfers out",
  health: "Health events", stock: "Stock entries", received: "Sales with money received", open: "Sales still owed",
  sales: "All sales", costs: "Costs paid", owed: "Costs on credit", expenses: "All expenses" };
const STOCK_KINDS = ["dead", "stolen", "sold", "culled", "transferred", "health", "stock"];
const SALE_KINDS = ["received", "open", "sales"];

function entriesSource(kind, batch) {
  const p = batch ? `batch=${encodeURIComponent(batch)}` : "";
  if (STOCK_KINDS.includes(kind)) return ["stock_event", `/api/stock-events?${p}&kind=${kind}`];
  if (SALE_KINDS.includes(kind)) return ["sale", `/api/sales?${p}${kind === "sales" ? "" : `&status=${kind}`}`];
  return ["expense", `/api/expenses?${p}${kind === "costs" ? "&paid=1" : kind === "owed" ? "&paid=0" : ""}`];
}

const COLUMNS = {
  stock_event: [
    { label: "Date", key: "date" }, { label: "Type", render: r => human(r.type) }, { label: "Count", key: "count", right: true },
    { label: "Detail", render: r => [r.cause, r.reported_to && `reported: ${human(r.reported_to)}`, r.report_reference, r.note].filter(Boolean).join(" · ") },
    { label: "By", render: r => r.recorded_by || "" },
    { label: "", render: r => r.reversed ? <Chip status="reversed" /> : r.conflict ? <Chip status="conflict" /> : "" }],
  sale: [
    { label: "Date", key: "date" }, { label: "Buyer", key: "buyer" }, { label: "Birds", key: "birds", right: true },
    { label: "Total", render: r => kes(r.total), right: true }, { label: "Received", render: r => kes(r.received), right: true },
    { label: "Status", render: r => <Chip status={r.reversed ? "reversed" : r.status} /> }],
  expense: [
    { label: "Date", key: "date" }, { label: "Category", render: r => r.category + (r.feed_type ? ` (${r.feed_type})` : "") },
    { label: "Detail", render: r => [r.bags && `${Number(r.bags)} bags × ${kes(r.cost_per_bag)}`, r.supplier, r.mpesa_code].filter(Boolean).join(" · ") },
    { label: "Amount", render: r => kes(r.amount), right: true },
    { label: "", render: r => r.reversed ? <Chip status="reversed" /> : r.paid ? "" : <Chip status="owed" /> }],
};

export function Entries() {
  const user = useSession();
  const [params] = useSearchParams();
  const batch = params.get("batch") || "";
  const kind = params.get("kind") || "stock";
  const [entity, url] = entriesSource(kind, batch);
  const rows = useApi(url);
  const [open, setOpen] = useState(null);
  return <Loaded result={rows}>{list => {
    const live = list.filter(r => !r.reversed);
    const sum = entity === "stock_event" ? `${live.reduce((a, r) => a + r.count, 0)} birds`
      : entity === "sale" ? kes(live.reduce((a, r) => a + +(kind === "received" ? r.received : kind === "open" ? r.balance : r.total), 0))
      : kes(live.reduce((a, r) => a + +r.amount, 0));
    return (
      <div>
        <h1>{KIND_TITLE[kind] || "Entries"}{batch ? `, batch ${batch}` : ""}</h1>
        <p className="muted">{live.length} entries · total {sum}. Tap an entry for its history.</p>
        <div className="card">
          <Table columns={COLUMNS[entity]} rows={list} onRow={setOpen} rowClass={r => r.reversed ? "reversed" : ""} />
        </div>
        {open && <EntryDialog entity={entity} row={open} user={user} onClose={() => setOpen(null)} onChanged={rows.reload} />}
      </div>
    );
  }}</Loaded>;
}

const REVERSE_PATH = { stock_event: "stock-events", sale: "sales", expense: "expenses", payment: "payments" };

/** The History link every record has (spec 5), with Reverse for the owner. */
export function EntryDialog({ entity, row, user, onClose, onChanged }) {
  const ask = useAsk();
  const toast = useToast();
  const hist = useApi(`/api/history/${entity}/${row.id}`);
  const canReverse = user.role === "owner" && !row.reversed && !(entity === "stock_event" && row.sale_id);

  async function reverse() {
    onClose();
    const reason = await ask({ title: "Reverse entry", input: true, danger: true, confirm: "Reverse",
      message: "The entry stays in the books, marked reversed, and drops out of every total." });
    if (!reason) return;
    try { await send("POST", `/api/${REVERSE_PATH[entity]}/${row.id}/reverse`, { reason }); toast("Entry reversed"); ledgerChanged(); onChanged(); }
    catch (err) { toast(err.message); }
  }

  return (
    <Modal title="History" onClose={onClose}>
      {row.reversal_reason && <div className="form-warn">Reversed: {row.reversal_reason}</div>}
      <Loaded result={hist}>{events => (
        <ul className="list">{events.map(e => (
          <li key={e.id}><div className="body">
            <div className="t">{human(e.action)} by {e.user || "system"}</div>
            <div className="d">{fmtWhen(e.at)}{Object.entries(e.details).filter(([, v]) => typeof v !== "object")
              .map(([k, v]) => ` · ${k}: ${v}`).join("")}</div>
          </div></li>
        ))}</ul>
      )}</Loaded>
      {entity === "stock_event" && row.sale_id && <p className="muted">This entry belongs to a sale. Reverse the sale instead.</p>}
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
        {canReverse && <button className="btn danger" onClick={reverse}>Reverse entry</button>}
        <button className="btn" onClick={onClose}>Close</button>
      </div>
    </Modal>
  );
}

