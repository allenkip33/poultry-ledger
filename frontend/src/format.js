const nf = new Intl.NumberFormat("en-KE", { maximumFractionDigits: 2 });

export const num = n => nf.format(Number(n || 0));

/** KES with thousands separators; negatives with a true minus sign. */
export function kes(value) {
  const n = Number(value || 0);
  return `${n < 0 ? "−" : ""}KES ${nf.format(Math.abs(n))}`;
}

export const pct = n => `${Number(n || 0).toFixed(1).replace(/\.0$/, "")}%`;

/** Today as YYYY-MM-DD in local time. */
export const today = () => new Date().toLocaleDateString("en-CA");

export function fmtDate(iso, opts = { day: "numeric", month: "short" }) {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso);
  return d.toLocaleDateString("en-GB", opts);
}

export function fmtWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === now.toDateString() ? `today, ${time}` : `${fmtDate(iso)}, ${time}`;
}

export const titleCase = s => (s ? s[0].toUpperCase() + s.slice(1) : "");
export const human = s => (s || "").replaceAll("_", " ");
