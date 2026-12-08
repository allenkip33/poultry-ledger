import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { get, send } from "../api.js";
import { useAsk, useToast } from "../components/Dialogs.jsx";
import { Chip, ErrorBox, Loaded, Table } from "../components/ui.jsx";
import { kes } from "../format.js";
import { ledgerChanged, useApi, useSession } from "../hooks.js";
import { allocationsOf, MatchSheet } from "./Record.jsx";

function Receivables({ buyerId }) {
  const user = useSession();
  const rows = useApi(`/api/sales?status=open${buyerId ? `&buyer_id=${buyerId}` : ""}`);
  return <Loaded result={rows}>{list => (
    <div className="card">
      <h2>Receivables <small>{list.length} sales · {kes(list.reduce((a, r) => a + +r.balance, 0))} owed</small></h2>
      <Table rows={list} empty="Every sale is paid." columns={[
        { label: "Sold", key: "date" }, { label: "Buyer", key: "buyer" }, { label: "Batch", key: "batch" },
        { label: "Total", render: r => kes(r.total), right: true }, { label: "Owed", render: r => kes(r.balance), right: true },
        { label: "", render: r => <Chip status={r.status} /> },
        { label: "", render: r => user.can_write &&
          <Link className="btn small" to={`/record/payment?sale_id=${r.id}&amount=${r.balance}&buyer=${encodeURIComponent(r.buyer)}`}>Record payment</Link> },
      ]} />
    </div>
  )}</Loaded>;
}

function Receipts({ status, code }) {
  const navigate = useNavigate();
  const q = new URLSearchParams({ ...(status && { status }), ...(code && { code }) });
  const rows = useApi(`/api/payments?${q}`);
  return <Loaded result={rows}>{list => {
    const live = list.filter(r => !r.reversed);
    const sumBy = s => live.filter(r => r.status === s).reduce((a, r) => a + +r.unallocated, 0);
    return (
      <>
        <div className="grid kpis" style={{ marginBottom: 14 }}>
          <Link className="card kpi" to="/cash?status=unmatched"><div className="label">Unmatched</div>
            <div className="value">{kes(sumBy("unmatched"))}</div><div className="sub">received, not tied to a sale</div></Link>
          <Link className="card kpi" to="/cash?status=partial"><div className="label">Part matched</div>
            <div className="value">{kes(sumBy("partial"))}</div><div className="sub">still to split</div></Link>
          <Link className="card kpi" to="/cash"><div className="label">Receipts</div>
            <div className="value">{live.length}</div><div className="sub">{code ? `code ${code}` : status || "all"}</div></Link>
          <div className="card kpi"><div className="label">Total received</div>
            <div className="value">{kes(live.reduce((a, r) => a + +r.amount, 0))}</div><div className="sub">in this list</div></div>
        </div>
        <div className="card">
          <Table rows={list} empty="No receipts recorded." onRow={r => navigate(`/cash/match/${r.id}`)}
            rowClass={r => r.reversed ? "reversed" : ""} columns={[
              { label: "Date", key: "date" }, { label: "Code", render: r => r.mpesa_code || r.method },
              { label: "Paid by", render: r => r.payer || "" }, { label: "Amount", render: r => kes(r.amount), right: true },
              { label: "Status", render: r => r.reversed ? <Chip status="reversed" />
                : <>{<Chip status={r.status} />}{r.duplicate_confirmed && <> <Chip status="warn">Repeat code</Chip></>}</> },
            ]} />
        </div>
      </>
    );
  }}</Loaded>;
}

export function Cash() {
  const user = useSession();
  const [params] = useSearchParams();
  const tab = params.get("tab") || "receipts";
  const buyerId = params.get("buyer_id");
  return (
    <div>
      <div className="row between">
        <h1>Cash</h1>
        {user.can_write && <Link className="btn primary" to="/record/payment">Record payment</Link>}
      </div>
      <div className="tabs">
        {[["receipts", "M-Pesa receipts"], ["receivables", "Owed by buyers"]].map(([id, l]) => (
          <Link key={id} to={`/cash?tab=${id}`} className={tab === id && !buyerId ? "active" : ""}>{l}</Link>
        ))}
      </div>
      {tab === "receivables" || buyerId ? <Receivables buyerId={buyerId} />
        : <Receipts status={params.get("status") || ""} code={params.get("code") || ""} />}
    </div>
  );
}

export function MatchPayment() {
  const { id } = useParams();
  const user = useSession();
  const navigate = useNavigate();
  const ask = useAsk();
  const toast = useToast();
  const res = useApi(`/api/payments/${id}`);
  const p = res.data;
  const same = useApi(p?.mpesa_code ? `/api/payments?code=${encodeURIComponent(p.mpesa_code)}` : null);
  const [alloc, setAlloc] = useState(new Map());
  const [error, setError] = useState(null);
  useEffect(() => { if (p) setAlloc(new Map(p.allocations.map(a => [a.sale_id, +a.amount]))); }, [p]);

  async function saveMatch() {
    setError(null);
    try {
      const r = await send("PUT", `/api/payments/${p.id}/allocations`, { allocations: allocationsOf(alloc) });
      toast(`Saved: ${r.status}`); ledgerChanged(); navigate("/cash");
    } catch (err) { setError(err); }
  }
  async function keepBoth() {
    const reason = await ask({ title: "Both entries are genuine?", input: true, confirm: "Close the duplicate alert",
      message: "The same M-Pesa code is on more than one payment. Give the reason both should stay." });
    if (!reason) return;
    try {
      const key = (await get("/api/attention")).find(i => i.kind === "duplicate" && i.title.includes(p.mpesa_code))?.key;
      if (key) await send("POST", "/api/attention/dismiss", { key, reason });
      toast("Duplicate alert closed"); ledgerChanged();
    } catch (err) { setError(err); }
  }
  async function reverse() {
    const reason = await ask({ title: "Reverse payment", input: true, danger: true, confirm: "Reverse",
      message: "Use this for a payment entered by mistake. Any match to sales is released." });
    if (!reason) return;
    try { await send("POST", `/api/payments/${p.id}/reverse`, { reason }); toast("Payment reversed"); ledgerChanged(); navigate("/cash"); }
    catch (err) { setError(err); }
  }

  return <Loaded result={res}>{p => {
    const repeated = p.duplicate_confirmed || (same.data || []).filter(r => !r.reversed).length > 1;
    const remaining = +p.amount - [...alloc.values()].reduce((a, b) => a + b, 0);
    return (
      <div className="form">
        <h1>Payment {p.mpesa_code || p.method}</h1>
        <div className="card">
          <dl className="money">
            <dt>Amount</dt><dd>{kes(p.amount)}</dd><dt>Date</dt><dd>{p.date}</dd>
            <dt>Paid by</dt><dd>{p.payer || "Not given"}</dd>
            <dt>Status</dt><dd><Chip status={p.reversed ? "reversed" : p.status} /></dd>
          </dl>
        </div>
        <ErrorBox error={error} />
        {!p.reversed && user.can_write && (
          <div className="card">
            <MatchSheet amount={p.amount} payer={p.payer || ""} paymentId={p.id} value={alloc} onChange={setAlloc} />
            <button className="btn primary block" style={{ marginTop: 12 }} disabled={remaining < 0} onClick={saveMatch}>Save match</button>
          </div>
        )}
        {!p.reversed && user.role === "owner" && (
          <div className="row">
            {repeated && <button className="btn" onClick={keepBoth}>Keep both entries</button>}
            <button className="btn danger" onClick={reverse}>Reverse payment</button>
          </div>
        )}
      </div>
    );
  }}</Loaded>;
}
