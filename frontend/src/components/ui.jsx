import { useId } from "react";

const CHIP = {
  matched: ["good", "Matched"], paid: ["good", "Paid"], balanced: ["good", "Balanced"], saved: ["good", "Saved"],
  done: ["good", "Done"], open: ["good", "Open"],
  unmatched: ["warn", "Unmatched"], partial: ["warn", "Part matched"], part_paid: ["warn", "Part paid"],
  unpaid: ["warn", "Unpaid"], waiting: ["warn", "Waiting to sync"], owed: ["warn", "On credit"], due: ["warn", "Due"],
  gap: ["bad", "Gap"], conflict: ["bad", "Conflict"], failed: ["bad", "Needs fixing"],
  reversed: ["neutral", "Reversed"], closed: ["neutral", "Closed"],
  good: ["good", ""], warn: ["warn", ""], bad: ["bad", ""], neutral: ["neutral", ""],
};

/** Status chip: colour always comes with text (spec section 5). */
export function Chip({ status, children }) {
  const [tone, label] = CHIP[status] || ["neutral", status];
  return <span className={`chip ${tone}`}>{children ?? label}</span>;
}

/**
 * A labelled form field. Use group for button sets (segmented, stepper): a
 * <label> would forward clicks on its text to the first button inside.
 */
export function Field({ label, hint, group = false, children }) {
  const id = useId();
  if (group) {
    return (
      <div className="field" role="group" aria-labelledby={id}>
        <span id={id}>{label}</span>
        {children}
        {hint && <div className="muted">{hint}</div>}
      </div>
    );
  }
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <div className="muted">{hint}</div>}
    </label>
  );
}

/** options: [[value, label], ...] */
export function Select({ options, value, onChange, ...rest }) {
  return (
    <select value={value} onChange={e => onChange(e.target.value)} {...rest}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
}

/** Large −/+ stepper with direct entry; 44px+ touch targets (spec section 5). */
export function Stepper({ value, onChange, min = 1, label = "Count" }) {
  const set = n => onChange(Math.max(min, Number.isFinite(n) ? n : min));
  return (
    <div className="stepper">
      <button type="button" aria-label="One less" onClick={() => set(value - 1)}>−</button>
      <input type="number" inputMode="numeric" min={min} aria-label={label} value={value}
        onChange={e => onChange(parseInt(e.target.value, 10) || 0)} />
      <button type="button" aria-label="One more" onClick={() => set(value + 1)}>+</button>
    </div>
  );
}

export function Segmented({ options, value, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, l]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>
      ))}
    </div>
  );
}

/** columns: [{ label, key?, render?, right? }] */
export function Table({ columns, rows, onRow, rowClass, empty = "Nothing recorded yet." }) {
  if (!rows?.length) return <div className="empty">{empty}</div>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{columns.map((c, i) => <th key={i} className={c.right ? "r" : ""}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, ri) => (
            <tr key={r.id ?? r.key ?? ri} className={[onRow ? "clickable" : "", rowClass?.(r) || ""].join(" ")}
              onClick={onRow ? () => onRow(r) : undefined}>
              {columns.map((c, i) => (
                <td key={i} className={c.right ? "r num" : ""}>{c.render ? c.render(r) : r[c.key]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const ErrorBox = ({ error }) =>
  error ? <div className="form-error" role="alert">{error.message || String(error)}</div> : null;

export const Notice = ({ tone = "warn", children }) =>
  <div className={tone === "good" ? "form-warn good" : "form-warn"} role="status">{children}</div>;

export const Loading = () => <div className="empty">Loading…</div>;

/** Render children with data once a useApi() result is ready. */
export function Loaded({ result, children }) {
  if (result.error) return <ErrorBox error={result.error} />;
  if (!result.data) return <Loading />;
  return children(result.data);
}
