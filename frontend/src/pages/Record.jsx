import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, get, queue, record } from "../api.js";
import { useAsk, useToast } from "../components/Dialogs.jsx";
import { Chip, ErrorBox, Field, Loaded, Notice, Segmented, Select, Stepper } from "../components/ui.jsx";
import { kes, num, today } from "../format.js";
import { ledgerChanged, useApi, useDebounced, useSession, useSyncStatus } from "../hooks.js";

const REMOVALS = ["death", "theft", "cull", "transfer_out"];
const METHODS = [["cash", "Cash"], ["mpesa", "M-Pesa"], ["bank", "Bank"], ["credit", "On credit (not paid yet)"]];

// ---------------------------------------------------------------- shared

/** Open batches (cached on the phone, so forms work offline). */
function useOpenBatches() {
  return useApi("/api/batches?include_closed=0");
}

/** Birds alive for a batch, minus entries still waiting to sync on this phone. */
function aliveFor(card) {
  if (!card) return 0;
  let pending = 0;
  for (const item of queue.waiting()) {
    const b = item.body;
    if (item.url === `/api/batches/${encodeURIComponent(card.code)}/stock` && REMOVALS.includes(b.event_type)) pending += +b.count || 0;
    if (item.url === "/api/sales" && b.batch === card.code) pending += +b.birds || 0;
  }
  return card.stock.alive - pending;
}

function useDefaultBatch(batches) {
  const [params] = useSearchParams();
  const want = params.get("batch") || localStorage.getItem("pl.lastBatch");
  return (batches.find(b => b.code === want) || batches[0])?.code || "";
}

const remember = code => code && code !== "__overhead__" && localStorage.setItem("pl.lastBatch", code);

function BatchSelect({ batches, value, onChange, overhead = false }) {
  const options = [
    ...(overhead ? [["", "Choose a batch…"]] : []),
    ...batches.map(b => [b.code, `Batch ${b.code}`]),
    ...(overhead ? [["__overhead__", "General overhead (no batch)"]] : []),
  ];
  return <Select name="batch" options={options} value={value} onChange={onChange} />;
}

/** The balance chip (spec 5): alive birds, red when the count would exceed it. */
export function BalanceChip({ code, alive, count, removes }) {
  const over = removes && count > alive;
  return (
    <div className={`balance ${over ? "bad" : ""}`} role="status" aria-live="polite">
      <strong>Batch {code}</strong>{" · alive: "}<strong>{alive}</strong>
      {removes && count > 0 && !over && ` → ${alive - count} after this`}
      {over && <span>{` · Only ${alive} birds are alive in ${code}. Enter ${alive} or fewer.`}</span>}
    </div>
  );
}

/** Result of a save: queued offline, or saved with any warnings. */
function SavedNotice({ result }) {
  if (!result) return null;
  const { res, what } = result;
  if (res.queued) return <Notice>{what} saved on this phone. It will upload when you are back online.</Notice>;
  const warnings = res.warnings || [];
  return (
    <>
      {warnings.length ? <Notice>{warnings.map((w, i) => <div key={i}>{w}</div>)}</Notice>
        : <Notice tone="good">{what}: saved.</Notice>}
      {res.mpesa && <div style={{ marginBottom: 12 }}>M-Pesa: <Chip status={res.mpesa.matched ? "matched" : "unmatched"}>{res.mpesa.label}</Chip></div>}
    </>
  );
}

/** Save state shared by every form: busy flag, error, last result, toast. */
function useSave() {
  const toast = useToast();
  const ask = useAsk();
  const [state, setState] = useState({ busy: false, error: null, result: null });
  async function run(url, body, what, label = what) {
    setState({ busy: true, error: null, result: null });
    try {
      let res;
      try { res = await record(url, body, label); }
      catch (err) {
        // Spec 6: a repeated M-Pesa code saves only after confirmation.
        if (!(err instanceof ApiError && err.code === "duplicate_mpesa")) throw err;
        const yes = await ask({ title: "Possible duplicate", message: err.message, confirm: "Yes, save second entry" });
        if (!yes) { setState({ busy: false, error: null, result: null }); return null; }
        res = await record(url, { ...body, confirm_duplicate: true }, label);
      }
      toast(res.queued ? `${what}: waiting to sync` : `${what}: saved`);
      if (!res.queued) ledgerChanged();
      setState({ busy: false, error: null, result: { res, what } });
      return res;
    } catch (error) {
      setState({ busy: false, error, result: null });
      return null;
    }
  }
  return { ...state, run };
}

function MpesaCheck({ code }) {
  const term = useDebounced(code.trim(), 350);
  const [status, setStatus] = useState(null);
  useEffect(() => {
    if (term.length < 6) { setStatus(null); return; }
    get(`/api/payments/lookup?code=${encodeURIComponent(term)}`).then(setStatus).catch(() => setStatus(null));
  }, [term]);
  return status && <div style={{ marginTop: 4 }}><Chip status={status.matched ? "matched" : "unmatched"}>{status.label}</Chip></div>;
}

const NoBatches = () => <div className="card empty">There is no open batch to record against.</div>;

/** Load open batches, then render the form with them. */
function WithBatches({ children, allowEmpty = false }) {
  const batches = useOpenBatches();
  return <Loaded result={batches}>{list => (!list.length && !allowEmpty ? <NoBatches /> : children(list))}</Loaded>;
}

// ---------------------------------------------------------------- hub

export function RecordHub() {
  const user = useSession();
  const sync = useSyncStatus();
  const items = [["stock", "Death or loss", "✚"], ["feed", "Feed", "▤"], ["expense", "Expense", "⇣"],
    ["sale", "Sale", "⇡"], ["payment", "Payment", "M"], ["headcount", "Count birds", "#"]];
  return (
    <div className="form">
      <h1>Record</h1>
      {user.can_write ? (
        <div className="hub">{items.map(([id, label, ic]) => (
          <Link key={id} to={`/record/${id}`}><span className="ic" aria-hidden="true">{ic}</span>{label}</Link>
        ))}</div>
      ) : <div className="card empty">Your role can read the books but not record entries.</div>}
      {sync.count > 0 && <Link className="btn block" to="/sync" style={{ marginTop: 14 }}>{sync.count} entries waiting to sync</Link>}
    </div>
  );
}

// ---------------------------------------------------------------- stock event

const TYPES = [["death", "Death"], ["theft", "Theft"], ["sale", "Sale"], ["cull", "Cull"], ["transfer_out", "Transfer"]];
const CAUSES = [["disease", "Disease"], ["accident", "Accident"], ["sick", "Sick (recovered)"], ["unknown", "Unknown"]];
const NOUN = { death: ["death", "deaths"], theft: ["stolen bird", "stolen birds"], cull: ["cull", "culls"],
  transfer_out: ["transfer", "transfers"], sick_recovered: ["health event", "health events"] };

export const StockForm = () => <WithBatches>{batches => <StockFormInner batches={batches} />}</WithBatches>;

function StockFormInner({ batches }) {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const initialType = params.get("type") && params.get("type") !== "sale" ? params.get("type") : "death";
  const [batch, setBatch] = useState(useDefaultBatch(batches));
  const [type, setType] = useState(initialType);
  const [count, setCount] = useState(1);
  const [cause, setCause] = useState("");
  const [reportedTo, setReportedTo] = useState("");
  const [reference, setReference] = useState("");
  const [date, setDate] = useState(today());
  const [note, setNote] = useState("");
  const [aliveNow, setAliveNow] = useState({});   // server answer after a save
  const save = useSave();

  const card = batches.find(b => b.code === batch);
  const alive = aliveNow[batch] ?? aliveFor(card);
  const eventType = type === "death" && cause === "sick" ? "sick_recovered" : type;
  const removes = REMOVALS.includes(eventType);
  const [one, many] = NOUN[eventType];
  const label = `${count} ${count === 1 ? one : many}`;
  const valid = !(removes && count > alive) && count >= 1 && !(type === "death" && !cause)
    && !(type === "theft" && !reportedTo) && !!date;

  async function submit(e) {
    e.preventDefault();
    const body = { event_type: eventType, count, occurred_on: date, note: note.trim() || null };
    if (eventType === "death") body.cause = cause;
    if (eventType === "theft") { body.reported_to = reportedTo; body.report_reference = reference.trim() || null; }
    const res = await save.run(`/api/batches/${encodeURIComponent(batch)}/stock`, body, label, `${label}, batch ${batch}`);
    if (!res) return;
    remember(batch);
    if (!res.queued) setAliveNow(a => ({ ...a, [batch]: res.alive }));
    setCount(1); setNote(""); setReference("");
  }

  return (
    <form className="card form" onSubmit={submit}>
      <h1>Record stock event</h1>
      <ErrorBox error={save.error} />
      <SavedNotice result={save.result} />
      <Field label="Batch"><BatchSelect batches={batches} value={batch} onChange={setBatch} /></Field>
      <BalanceChip code={batch} alive={alive} count={count} removes={removes} />
      <Field label="Type" group>
        <Segmented label="Type" options={TYPES} value={type} onChange={v => {
          if (v === "sale") navigate(`/record/sale?batch=${batch}`); else setType(v);
        }} />
      </Field>
      <Field label="Count" group><Stepper value={count} onChange={setCount} /></Field>
      {type === "death" && (
        <Field label="Cause" group hint="Sick (recovered) is a health record only: the bird is still alive.">
          <Segmented label="Cause" options={CAUSES} value={cause} onChange={setCause} />
        </Field>
      )}
      {type === "theft" && (
        <>
          <div className="muted" style={{ marginBottom: 8 }}>Theft report. The date below is the date the loss was discovered.</div>
          <Field label="Reported to" group>
            <Segmented label="Reported to" value={reportedTo} onChange={setReportedTo}
              options={[["police", "Police"], ["chief", "Chief"], ["not_reported", "Not reported"]]} />
          </Field>
          <Field label="Reference number" hint="Saving without a reference adds the theft to Needs attention.">
            <input maxLength={60} placeholder="OB number or chief's reference" value={reference}
              disabled={reportedTo === "not_reported"} onChange={e => setReference(e.target.value)} />
          </Field>
        </>
      )}
      <Field label="Date"><input type="date" value={date} max={today()} onChange={e => setDate(e.target.value)} /></Field>
      <Field label="Note"><input maxLength={500} placeholder="Optional" value={note} onChange={e => setNote(e.target.value)} /></Field>
      <button className="btn primary block" type="submit" disabled={!valid || save.busy}>Save {label}</button>
    </form>
  );
}

// ---------------------------------------------------------------- head count

export const HeadCountForm = () => <WithBatches>{batches => <HeadCountInner batches={batches} />}</WithBatches>;

function HeadCountInner({ batches }) {
  const [batch, setBatch] = useState(useDefaultBatch(batches));
  const [count, setCount] = useState("");
  const [date, setDate] = useState(today());
  const save = useSave();
  const stock = save.result && !save.result.res.queued && save.result.res.stock;
  return (
    <form className="card form" onSubmit={async e => {
      e.preventDefault();
      const res = await save.run(`/api/batches/${encodeURIComponent(batch)}/headcounts`,
        { count: +count, counted_on: date }, "Head count", `Head count ${count}, batch ${batch}`);
      if (res) remember(batch);
    }}>
      <h1>Count birds</h1>
      <p className="muted">Count the birds at the end of the day, after the day's deaths and sales are recorded.
        The ledger compares the count with its own number to find any gap.</p>
      <ErrorBox error={save.error} />
      {stock ? (stock.gap ? <div className="gapbar">{stock.gap_text}</div>
        : <Notice tone="good">Balanced: {stock.alive} birds, gap 0.</Notice>) : <SavedNotice result={save.result} />}
      <Field label="Batch"><BatchSelect batches={batches} value={batch} onChange={setBatch} /></Field>
      <Field label="Birds counted">
        <input type="number" inputMode="numeric" min={0} required value={count} onChange={e => setCount(e.target.value)} />
      </Field>
      <Field label="Date counted"><input type="date" value={date} max={today()} required onChange={e => setDate(e.target.value)} /></Field>
      <button className="btn primary block" type="submit" disabled={save.busy}>Save count</button>
    </form>
  );
}

// ---------------------------------------------------------------- feed

export const FeedForm = () => <WithBatches>{batches => <FeedInner batches={batches} />}</WithBatches>;

function FeedInner({ batches }) {
  const [params] = useSearchParams();
  const [batch, setBatch] = useState(useDefaultBatch(batches));
  const [feedType, setFeedType] = useState("starter");
  const [bags, setBags] = useState("1");
  const [price, setPrice] = useState("");
  const [supplier, setSupplier] = useState("");
  const [method, setMethod] = useState("cash");
  const [code, setCode] = useState("");
  const [date, setDate] = useState(today());
  const save = useSave();

  // Cost per bag pre-filled from the last purchase of this feed type (spec 4.4).
  useEffect(() => {
    get(`/api/expenses/feed-price?feed_type=${feedType}`)
      .then(r => r.cost_per_bag && setPrice(String(Number(r.cost_per_bag)))).catch(() => {});
  }, [feedType]);

  return (
    <form className="card form" onSubmit={async e => {
      e.preventDefault();
      const res = await save.run("/api/expenses", {
        batch, category: "feed", feed_type: feedType, bags: +bags, cost_per_bag: +price, supplier: supplier.trim() || null,
        payment_method: method, mpesa_code: code.trim() || null, spent_on: date,
        task_id: params.get("task_id") ? +params.get("task_id") : null,
      }, `Feed, ${bags} bags`, `Feed ${bags} bags, batch ${batch}`);
      if (res) remember(batch);
    }}>
      <h1>Record feed</h1>
      <ErrorBox error={save.error} />
      <SavedNotice result={save.result} />
      <Field label="Batch"><BatchSelect batches={batches} value={batch} onChange={setBatch} /></Field>
      <Field label="Feed type" group>
        <Segmented label="Feed type" value={feedType} onChange={setFeedType}
          options={[["starter", "Starter"], ["grower", "Grower"], ["finisher", "Finisher"]]} />
      </Field>
      <div className="grid two">
        <Field label="Bags"><input type="number" inputMode="decimal" min="0.5" step="0.5" required value={bags}
          onChange={e => setBags(e.target.value)} /></Field>
        <Field label="Cost per bag (KES)"><input type="number" inputMode="decimal" min={1} step="any" required value={price}
          onChange={e => setPrice(e.target.value)} /></Field>
      </div>
      <div className="total-line">Total {kes((+bags || 0) * (+price || 0))}</div>
      <Field label="Supplier"><input maxLength={100} placeholder="Optional" value={supplier} onChange={e => setSupplier(e.target.value)} /></Field>
      <Field label="Payment method"><Select options={METHODS} value={method} onChange={setMethod} /></Field>
      <Field label="M-Pesa code" hint={<MpesaCheck code={code} />}>
        <input placeholder="Optional, e.g. QWE1A2B3C4" maxLength={20} autoCapitalize="characters" value={code}
          onChange={e => setCode(e.target.value.toUpperCase())} />
      </Field>
      <Field label="Date"><input type="date" value={date} max={today()} required onChange={e => setDate(e.target.value)} /></Field>
      <button className="btn primary block" type="submit" disabled={save.busy}>Save feed</button>
    </form>
  );
}

// ---------------------------------------------------------------- expense

const CATEGORIES = [["vaccine", "Vaccine"], ["medicine", "Medicine"], ["labour", "Labour"], ["transport", "Transport"],
  ["equipment", "Equipment"], ["utilities", "Utilities"], ["chicks", "Chicks"], ["other", "Other"]];

export const ExpenseForm = () => <WithBatches allowEmpty>{batches => <ExpenseInner batches={batches} />}</WithBatches>;

function ExpenseInner({ batches }) {
  const [params] = useSearchParams();
  // General overhead is an explicit choice, never a default (spec 4.4).
  const [batch, setBatch] = useState(params.get("batch") || "");
  const [category, setCategory] = useState(params.get("category") || "vaccine");
  const [amount, setAmount] = useState("");
  const [supplier, setSupplier] = useState("");
  const [method, setMethod] = useState("cash");
  const [code, setCode] = useState("");
  const [date, setDate] = useState(today());
  const [note, setNote] = useState(params.get("note") || "");
  const [localError, setLocalError] = useState(null);
  const save = useSave();

  async function submit(e) {
    e.preventDefault(); setLocalError(null);
    if (!batch) return setLocalError(new Error("Choose a batch, or select General overhead."));
    if (!(+amount > 0)) return setLocalError(new Error("Enter an amount above 0. To undo an expense, use Reverse entry."));
    const overhead = batch === "__overhead__";
    const res = await save.run("/api/expenses", {
      batch: overhead ? null : batch, general_overhead: overhead, category, amount: +amount,
      supplier: supplier.trim() || null, payment_method: method, mpesa_code: code.trim() || null, spent_on: date,
      note: note.trim() || null, task_id: params.get("task_id") ? +params.get("task_id") : null,
    }, `Expense ${kes(amount)}`, `${category} ${kes(amount)}`);
    if (res) { remember(batch); setAmount(""); }
  }

  return (
    <form className="card form" onSubmit={submit}>
      <h1>Record expense</h1>
      <ErrorBox error={localError || save.error} />
      <SavedNotice result={save.result} />
      <Field label="Batch" hint="General overhead is for costs that belong to no single batch.">
        <BatchSelect batches={batches} value={batch} onChange={setBatch} overhead />
      </Field>
      <Field label="Category"><Select options={CATEGORIES} value={category} onChange={setCategory} /></Field>
      <Field label="Amount (KES)"><input type="number" inputMode="decimal" min={1} step="any" required value={amount}
        onChange={e => setAmount(e.target.value)} /></Field>
      <Field label="Supplier"><input maxLength={100} placeholder="Optional" value={supplier} onChange={e => setSupplier(e.target.value)} /></Field>
      <Field label="Payment method"><Select options={METHODS} value={method} onChange={setMethod} /></Field>
      <Field label="M-Pesa code" hint={<MpesaCheck code={code} />}>
        <input placeholder="Optional" maxLength={20} autoCapitalize="characters" value={code}
          onChange={e => setCode(e.target.value.toUpperCase())} />
      </Field>
      <Field label="Date"><input type="date" value={date} max={today()} required onChange={e => setDate(e.target.value)} /></Field>
      <Field label="Note"><input maxLength={500} placeholder="Optional" value={note} onChange={e => setNote(e.target.value)} /></Field>
      <button className="btn primary block" type="submit" disabled={save.busy}>Save expense</button>
    </form>
  );
}

// ---------------------------------------------------------------- sale

function BuyerList() {
  const buyers = useApi("/api/buyers");
  return <datalist id="buyers">{(buyers.data || []).map(b => <option key={b.id} value={b.name} />)}</datalist>;
}

/** Birds from amount ÷ price; spec 6 blocks a fractional result. */
export function birdsFromAmount(amount, price) {
  if (!amount) return { n: 0 };
  const n = (+amount || 0) / (+price || 1);
  if (Math.abs(n - Math.round(n)) > 1e-9) {
    return { n, error: `This calculation gives ${n.toFixed(2)} birds. Check the amount or the price per bird.` };
  }
  return { n: Math.round(n) };
}

export const SaleForm = () => <WithBatches>{batches => <SaleInner batches={batches} />}</WithBatches>;

function SaleInner({ batches }) {
  const [batch, setBatch] = useState(useDefaultBatch(batches));
  const card = batches.find(b => b.code === batch);
  const [buyer, setBuyer] = useState("");
  const [date, setDate] = useState(today());
  const [byAmount, setByAmount] = useState(false);
  const [birds, setBirds] = useState(1);
  const [total, setTotal] = useState("");
  const [price, setPrice] = useState(String(Number(card?.target_price_per_bird || 0) || ""));
  const [status, setStatus] = useState("paid");
  const [received, setReceived] = useState("");
  const [method, setMethod] = useState("mpesa");
  const [code, setCode] = useState("");
  const [aliveNow, setAliveNow] = useState({});
  const save = useSave();

  const calc = byAmount ? birdsFromAmount(total, price) : { n: birds };
  const alive = aliveNow[batch] ?? aliveFor(card);
  const valid = !calc.error && calc.n > 0 && calc.n <= alive && +price > 0 && buyer.trim();

  async function submit(e) {
    e.preventDefault();
    const body = { batch, buyer_name: buyer.trim(), sold_on: date, price_per_bird: +price, payment_status: status,
      payment_method: status === "unpaid" ? null : method,
      mpesa_code: status !== "unpaid" && method === "mpesa" ? code.trim() || null : null };
    if (byAmount) body.total_amount = +total; else body.birds = calc.n;
    if (status === "part_paid") body.amount_received = +received;
    const res = await save.run("/api/sales", body, `Sale of ${calc.n} birds`, `Sale ${calc.n} birds to ${body.buyer_name}`);
    if (!res) return;
    remember(batch);
    if (!res.queued) setAliveNow(a => ({ ...a, [batch]: res.alive }));
    setBuyer(""); setCode(""); setReceived(""); setTotal(""); setBirds(1);
  }

  return (
    <form className="card form" onSubmit={submit}>
      <h1>Record sale</h1>
      <BuyerList />
      <ErrorBox error={save.error} />
      <SavedNotice result={save.result} />
      <Field label="Batch"><BatchSelect batches={batches} value={batch} onChange={v => {
        setBatch(v); setPrice(String(Number(batches.find(b => b.code === v)?.target_price_per_bird || 0) || ""));
      }} /></Field>
      <BalanceChip code={batch} alive={alive} count={calc.n} removes />
      <Field label="Buyer"><input list="buyers" required maxLength={100} placeholder="Type a name or pick a past buyer"
        value={buyer} onChange={e => setBuyer(e.target.value)} /></Field>
      <Field label="Date"><input type="date" value={date} max={today()} required onChange={e => setDate(e.target.value)} /></Field>
      <Field label="Count by" group>
        <Segmented label="Count by" options={[["birds", "Number of birds"], ["amount", "Amount paid"]]}
          value={byAmount ? "amount" : "birds"} onChange={v => setByAmount(v === "amount")} />
      </Field>
      {byAmount
        ? <Field label="Total amount received for the birds (KES)">
            <input type="number" inputMode="decimal" min={1} step="any" value={total} onChange={e => setTotal(e.target.value)} />
          </Field>
        : <Field label="Number of birds" group><Stepper value={birds} onChange={setBirds} /></Field>}
      <Field label="Price per bird (KES)" hint="Pre-filled from the batch target price.">
        <input type="number" inputMode="decimal" min={1} step="any" required value={price} onChange={e => setPrice(e.target.value)} />
      </Field>
      <div className="total-line">
        {calc.error ? <span className="err">{calc.error}</span>
          : `${num(calc.n)} birds × ${kes(price)} = ${kes(calc.n * (+price || 0))}`}
      </div>
      <Field label="Payment" group>
        <Segmented label="Payment" value={status} onChange={setStatus}
          options={[["paid", "Paid in full"], ["part_paid", "Part paid"], ["unpaid", "Not yet paid"]]} />
      </Field>
      {status === "part_paid" && (
        <Field label="Amount received now (KES)">
          <input type="number" inputMode="decimal" min={1} step="any" value={received} onChange={e => setReceived(e.target.value)} />
        </Field>
      )}
      {status !== "unpaid" && <>
        <Field label="Paid by"><Select options={METHODS.slice(0, 3)} value={method} onChange={setMethod} /></Field>
        {method === "mpesa" && (
          <Field label="M-Pesa code" hint="Leave blank if the receipt has not arrived yet.">
            <input maxLength={20} autoCapitalize="characters" placeholder="e.g. QWE1A2B3C4" value={code}
              onChange={e => setCode(e.target.value.toUpperCase())} />
          </Field>
        )}
      </>}
      <button className="btn primary block" type="submit" disabled={!valid || save.busy}>
        Save sale of {num(calc.n)} bird{calc.n === 1 ? "" : "s"}
      </button>
    </form>
  );
}

// ---------------------------------------------------------------- payment & matching

/**
 * Matching sheet (spec 4.6), shared with the Cash screen: suggested open sales
 * (same amount first, then the same buyer), pick one or split across several.
 * `value` is a Map sale_id -> amount, owned by the parent.
 */
export function MatchSheet({ amount, payer, paymentId, value, onChange }) {
  const debAmount = useDebounced(amount, 400);
  const debPayer = useDebounced(payer, 400);
  const url = useMemo(() => {
    if (!(+debAmount > 0)) return null;
    const p = new URLSearchParams({ amount: debAmount });
    if (debPayer) p.set("payer", debPayer);
    if (paymentId) p.set("payment_id", paymentId);
    return `/api/payments/suggest?${p}`;
  }, [debAmount, debPayer, paymentId]);
  const rows = useApi(url);
  const remaining = (+amount || 0) - [...value.values()].reduce((a, b) => a + b, 0);
  const set = (id, amt) => {
    const next = new Map(value);
    if (amt > 0) next.set(id, amt); else next.delete(id);
    onChange(next);
  };

  if (!url) return <div className="muted">Enter the amount to see suggested sales.</div>;
  if (rows.error) return <div className="muted">Suggestions need a connection. You can keep it unmatched and match it later in Cash.</div>;
  if (!rows.data) return <div className="muted">Finding open sales…</div>;
  return (
    <div>
      <h2>Suggested matches <small>same amount first, then the same buyer</small></h2>
      {rows.data.length ? (
        <ul className="list">{rows.data.map(r => (
          <li key={r.sale_id}>
            <input type="checkbox" style={{ width: 22, minHeight: 22 }} aria-label={`Use sale to ${r.buyer}`}
              checked={value.has(r.sale_id)}
              onChange={e => set(r.sale_id, e.target.checked ? (Math.min(+r.balance, Math.max(remaining, 0)) || +r.balance) : 0)} />
            <div className="body">
              <div className="t">{r.buyer} · batch {r.batch}{" "}
                {r.exact ? <Chip status="matched">Same amount</Chip> : r.same_buyer && <Chip status="neutral">Same buyer</Chip>}</div>
              <div className="d">{r.birds} birds on {r.sold_on} · owes {kes(r.balance)} of {kes(r.total)}</div>
            </div>
            <input type="number" inputMode="decimal" min={1} step="any" style={{ width: 120 }}
              aria-label={`Amount for sale to ${r.buyer}`} value={value.get(r.sale_id) ?? ""}
              onChange={e => set(r.sale_id, +e.target.value)} />
          </li>
        ))}</ul>
      ) : <div className="empty">No open sales. Keep it unmatched.</div>}
      <div className="total-line">
        {remaining === 0 && value.size ? <Chip status="matched">Fully matched</Chip> : `Left to match: ${kes(remaining)}`}
        {remaining < 0 && <span className="err"> · the split is more than the payment</span>}
      </div>
    </div>
  );
}

export const allocationsOf = map => [...map.entries()].map(([sale_id, amount]) => ({ sale_id, amount }));

export function PaymentForm() {
  const [params] = useSearchParams();
  const [code, setCode] = useState("");
  const [amount, setAmount] = useState(params.get("amount") || "");
  const [date, setDate] = useState(today());
  const [payer, setPayer] = useState(params.get("buyer") || "");
  const [alloc, setAlloc] = useState(() => new Map(params.get("sale_id") && params.get("amount")
    ? [[+params.get("sale_id"), +params.get("amount")]] : []));
  const [localError, setLocalError] = useState(null);
  const save = useSave();
  const remaining = (+amount || 0) - [...alloc.values()].reduce((a, b) => a + b, 0);

  async function submit(match) {
    setLocalError(null);
    if (!code || !(+amount > 0)) return setLocalError(new Error("Enter the M-Pesa code and an amount above 0."));
    const res = await save.run("/api/payments", {
      mpesa_code: code, amount: +amount, paid_on: date, payer: payer.trim() || null,
      allocations: match ? allocationsOf(alloc) : [],
    }, `Payment ${kes(amount)}`, `Payment ${kes(amount)} ${code}`);
    if (res && !res.queued) { setCode(""); setAmount(""); setPayer(""); setAlloc(new Map()); }
  }

  const saved = save.result && !save.result.res.queued && save.result.res;
  return (
    <form className="card form" onSubmit={e => { e.preventDefault(); submit(true); }}>
      <h1>Record payment</h1>
      <BuyerList />
      <ErrorBox error={localError || save.error} />
      {saved ? <Notice tone="good">Payment {saved.mpesa_code} saved. <Chip status={saved.status} /></Notice>
        : <SavedNotice result={save.result} />}
      <Field label="M-Pesa code">
        <input required maxLength={20} autoCapitalize="characters" placeholder="QWE1A2B3C4" value={code}
          onChange={e => setCode(e.target.value.toUpperCase().replace(/\s/g, ""))} />
      </Field>
      <div className="grid two">
        <Field label="Amount (KES)"><input type="number" inputMode="decimal" min={1} step="any" required value={amount}
          onChange={e => setAmount(e.target.value)} /></Field>
        <Field label="Date"><input type="date" value={date} max={today()} required onChange={e => setDate(e.target.value)} /></Field>
      </div>
      <Field label="Paid by"><input list="buyers" maxLength={100} placeholder="Name on the M-Pesa message" value={payer}
        onChange={e => setPayer(e.target.value)} /></Field>
      <MatchSheet amount={amount} payer={payer.trim()} value={alloc} onChange={setAlloc} />
      <div className="stack" style={{ marginTop: 12 }}>
        <button className="btn primary block" type="submit" disabled={!alloc.size || remaining < 0 || save.busy}>Match to sale</button>
        <button className="btn block" type="button" disabled={save.busy} onClick={() => submit(false)}>Keep unmatched</button>
      </div>
    </form>
  );
}
