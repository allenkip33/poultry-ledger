import { useState } from "react";
import { Link } from "react-router-dom";
import { queue, retry, send, signOut } from "../api.js";
import { FormModal, useAsk, useToast } from "../components/Dialogs.jsx";
import { Chip, ErrorBox, Field, Loaded, Select, Table } from "../components/ui.jsx";
import { fmtDate, fmtWhen, human } from "../format.js";
import { ledgerChanged, useApi, useLedgerChanged, useSession, useSyncStatus } from "../hooks.js";

const TONE = { gap: "bad", conflict: "bad", theft_report: "bad", unpaid: "warn", no_batch: "warn", duplicate: "warn", mortality: "warn" };
const ICON = { gap: "!", conflict: "≠", theft_report: "!", unpaid: "K", no_batch: "F", duplicate: "M", mortality: "D" };

// ---------------------------------------------------------------- fix dialogs

function TheftReference({ fix, onClose, onDone }) {
  const [to, setTo] = useState("police");
  const [ref, setRef] = useState("");
  return (
    <FormModal title="Add the theft report" onClose={onClose} onDone={onDone}
      onSubmit={() => send("POST", `/api/stock-events/${fix.event_id}/report`, { reported_to: to, report_reference: ref.trim() })}>
      <Field label="Reported to"><Select value={to} onChange={setTo} options={[["police", "Police"], ["chief", "Chief"]]} /></Field>
      <Field label="Reference number"><input required placeholder="OB number or reference" value={ref} onChange={e => setRef(e.target.value)} /></Field>
    </FormModal>
  );
}

function ResolveConflict({ item, onClose, onDone }) {
  const [keep, setKeep] = useState("false");
  const [reason, setReason] = useState("");
  return (
    <FormModal title="Resolve conflict" onClose={onClose} onDone={onDone}
      onSubmit={() => send("POST", `/api/stock-events/${item.fix.event_id}/resolve`, { keep: keep === "true", reason })}>
      <p>{item.title}</p>
      <p className="muted">{item.detail}</p>
      <Field label="Decision">
        <Select value={keep} onChange={setKeep} options={[["false", "Discard it (it was a mistake or a double entry)"],
          ["true", "Keep it (the ledger was wrong)"]]} />
      </Field>
      <Field label="Reason"><input required minLength={3} placeholder="Why" value={reason} onChange={e => setReason(e.target.value)} /></Field>
    </FormModal>
  );
}

function AssignBatch({ fix, onClose, onDone }) {
  const batches = useApi("/api/batches?include_closed=1");
  const [value, setValue] = useState("");
  return (
    <FormModal title="Assign to a batch" onClose={onClose} onDone={onDone} onSubmit={() => {
      if (!value) throw new Error("Choose a batch, or select General overhead.");
      const overhead = value === "__overhead__";
      return send("POST", `/api/expenses/${fix.expense_id}/assign`, { batch: overhead ? null : value, general_overhead: overhead });
    }}>
      <Field label="Batch">
        <Select value={value} onChange={setValue} options={[["", "Choose…"],
          ...(batches.data || []).map(b => [b.code, `Batch ${b.code}`]), ["__overhead__", "General overhead"]]} />
      </Field>
    </FormModal>
  );
}

function FixButton({ item, user, onOpen }) {
  const f = item.fix;
  const can = user.can_write, owner = user.role === "owner";
  const link = to => <Link className="btn small" to={to}>{f.label}</Link>;
  const btn = <button className="btn small" onClick={() => onOpen(item)}>{f.label}</button>;
  switch (f.action) {
    case "record_stock": return can && link(`/record/stock?batch=${f.batch}&type=${f.type}`);
    case "view_entries": return link(`/entries?batch=${f.batch}&kind=${f.kind}`);
    case "record_payment": return can && link(`/record/payment?sale_id=${f.sale_id}&amount=${f.amount}&buyer=${encodeURIComponent(f.buyer)}`);
    case "review_payments": return link(`/cash?code=${f.code}`);
    case "theft_reference": return can && btn;
    case "resolve_conflict":
    case "assign_batch": return owner && btn;
    default: return null;
  }
}

/** Needs attention rows (spec 4.8), each with a button to fix it. */
export function AttentionList({ items, compact = false, onChange }) {
  const user = useSession();
  const ask = useAsk();
  const toast = useToast();
  const [open, setOpen] = useState(null);
  const done = msg => () => { toast(msg); ledgerChanged(); onChange?.(); };

  async function dismiss(item) {
    const reason = await ask({ title: "Close this item?", input: true, confirm: "Close item",
      message: "Items close by themselves once fixed. Closing one by hand needs a reason, kept in the audit log." });
    if (!reason) return;
    try { await send("POST", "/api/attention/dismiss", { key: item.key, reason }); done("Closed")(); }
    catch (err) { toast(err.message); }
  }

  const close = () => setOpen(null);
  return (
    <>
      <ul className="list">{items.map(i => (
        <li key={i.key}>
          <div className={`icon ${TONE[i.kind]}`}>{ICON[i.kind]}</div>
          <div className="body">
            <div className="t"><span className={`chip ${TONE[i.kind]}`}>{i.chip}</span> {i.title}</div>
            {!compact && <div className="d">{i.detail} · {fmtDate(i.date)}</div>}
          </div>
          <FixButton item={i} user={user} onOpen={setOpen} />
          {!compact && i.dismissible && user.role === "owner" &&
            <button className="btn small" onClick={() => dismiss(i)}>Close</button>}
        </li>
      ))}</ul>
      {open?.fix.action === "theft_reference" && <TheftReference fix={open.fix} onClose={close} onDone={done("Reference saved")} />}
      {open?.fix.action === "resolve_conflict" && <ResolveConflict item={open} onClose={close} onDone={done("Conflict resolved")} />}
      {open?.fix.action === "assign_batch" && <AssignBatch fix={open.fix} onClose={close} onDone={done("Assigned")} />}
    </>
  );
}

export function Attention() {
  const items = useApi("/api/attention");
  useLedgerChanged(items.reload);
  return <Loaded result={items}>{list => (
    <div>
      <h1>Needs attention ({list.length})</h1>
      <p className="muted">Newest first. Items clear automatically when the problem is fixed.</p>
      <div className="card">
        {list.length ? <AttentionList items={list} onChange={items.reload} />
          : <div className="empty">Nothing needs attention. The books balance.</div>}
      </div>
    </div>
  )}</Loaded>;
}

// ---------------------------------------------------------------- sync queue

export function SyncQueue() {
  useSyncStatus();                       // re-render whenever the queue changes
  const ask = useAsk();
  const items = queue.all();
  return (
    <div className="form">
      <h1>Waiting to sync</h1>
      <p className="muted">{navigator.onLine ? "Online. Entries upload in the order they were made."
        : "Offline. Entries are kept on this phone and upload when the connection returns."}</p>
      {!items.length ? <div className="card empty">Everything is synced.</div> : (
        <div className="card"><ul className="list">{items.map(i => (
          <li key={i.id}>
            <div className="body">
              <div className="t">{i.label || i.url}</div>
              <div className="d">{fmtWhen(i.at)}</div>
              {i.error && <div className="err">{i.error}</div>}
            </div>
            <Chip status={i.state} />
            {i.state === "failed" && <>
              {i.code === "duplicate_mpesa"
                ? <button className="btn small" onClick={() => retry(i.id, { confirm_duplicate: true })}>Save anyway</button>
                : <button className="btn small" onClick={() => retry(i.id)}>Retry</button>}
              <button className="btn small danger" onClick={async () => {
                if (await ask({ title: "Discard this entry?", danger: true, confirm: "Discard",
                  message: "It has not reached the books. Discarding deletes it from this phone." })) queue.remove(i.id);
              }}>Discard</button>
            </>}
          </li>
        ))}</ul></div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- settings

function People({ me }) {
  const toast = useToast();
  const users = useApi("/api/users");
  const [f, setF] = useState({ full_name: "", phone: "", password: "", role: "attendant" });
  const [error, setError] = useState(null);
  const bind = k => ({ value: f[k], onChange: e => setF({ ...f, [k]: e.target.value }) });
  return (
    <div className="card">
      <h2>People</h2>
      <Loaded result={users}>{list => <Table rows={list} columns={[
        { label: "Name", key: "name" }, { label: "Phone", key: "phone" }, { label: "Role", key: "role" },
        { label: "", render: u => u.id === me.id ? "you" : (
          <button className="btn small" onClick={async () => {
            try { await send("PATCH", `/api/users/${u.id}`, { is_active: !u.is_active }); users.reload(); }
            catch (err) { toast(err.message); }
          }}>{u.is_active ? "Disable" : "Enable"}</button>) },
      ]} />}</Loaded>
      <form style={{ marginTop: 14 }} onSubmit={async e => {
        e.preventDefault(); setError(null);
        try {
          await send("POST", "/api/users", f);
          toast("User added"); setF({ full_name: "", phone: "", password: "", role: "attendant" }); users.reload();
        } catch (err) { setError(err); }
      }}>
        <h2>Add a person</h2>
        <ErrorBox error={error} />
        <div className="grid two">
          <Field label="Name"><input required {...bind("full_name")} /></Field>
          <Field label="Phone"><input required type="tel" {...bind("phone")} /></Field>
          <Field label="Password"><input required type="password" minLength={6} {...bind("password")} /></Field>
          <Field label="Role"><Select value={f.role} onChange={v => setF({ ...f, role: v })}
            options={[["attendant", "Attendant"], ["accountant", "Accountant"], ["owner", "Owner"]]} /></Field>
        </div>
        <button className="btn primary" type="submit">Add</button>
      </form>
    </div>
  );
}

function AuditLog() {
  const log = useApi("/api/audit?limit=100");
  return (
    <div className="card">
      <h2>Audit log <small>latest 100 changes</small></h2>
      <Loaded result={log}>{rows => <Table rows={rows} columns={[
        { label: "When", render: e => fmtWhen(e.at) }, { label: "Who", render: e => e.user || "system" },
        { label: "What", render: e => `${human(e.action)} ${human(e.entity)} #${e.entity_id}` },
        { label: "Detail", render: e => Object.entries(e.details).filter(([, v]) => typeof v !== "object")
          .map(([k, v]) => `${k}: ${v}`).join(", ") },
      ]} />}</Loaded>
    </div>
  );
}

export function Settings() {
  const user = useSession();
  return (
    <div>
      <h1>Settings</h1>
      <div className="card">
        <div className="row between">
          <div><strong>{user.name}</strong><div className="muted">{user.phone} · {user.role}</div></div>
          <button className="btn" onClick={signOut}>Sign out</button>
        </div>
      </div>
      {user.role === "owner" && <People me={user} />}
      {user.sees_money && <AuditLog />}
    </div>
  );
}
