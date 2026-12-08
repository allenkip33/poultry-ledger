// Dashboard charts in plain SVG/HTML. One blue sequential ramp for magnitude;
// red is reserved for theft, amber for weeks over the mortality line, and both
// always come with a glyph or text.
import { useState } from "react";
import { fmtDate, kes, num, pct } from "../format.js";

function useTip() {
  const [tip, setTip] = useState(null);
  const bind = text => ({
    onMouseEnter: e => show(e.currentTarget, text), onFocus: e => show(e.currentTarget, text),
    onMouseLeave: () => setTip(null), onBlur: () => setTip(null),
  });
  const show = (el, text) => {
    const r = el.getBoundingClientRect();
    setTip({ text, x: r.left + r.width / 2, y: r.top });
  };
  const node = tip && <div className="tip" role="tooltip" style={{ left: tip.x, top: tip.y }}>{tip.text}</div>;
  return [bind, node];
}

const level = n => (n === 0 ? 0 : n === 1 ? 1 : n <= 3 ? 2 : 3);
const dayLabel = d => fmtDate(d, { weekday: "short", day: "numeric", month: "short" });

/** Deaths per day, one row per week (Mon–Sun), with the week's mortality %. */
export function MortalityHeat({ grid }) {
  const [bind, tipNode] = useTip();
  return (
    <div>
      <div className="heat" role="grid" aria-label="Deaths per day, last 8 weeks">
        <span />
        {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => <span key={i} className="h">{d}</span>)}
        <span className="h">Week</span>
        {grid.weeks.map(w => [
          <span key={w.week} className="wk">{fmtDate(w.start)}</span>,
          ...w.days.map(d => {
            const off = d.future || d.before_placement;
            const label = off ? `${dayLabel(d.date)}: no data`
              : `${dayLabel(d.date)}: ${d.deaths} death${d.deaths === 1 ? "" : "s"}${d.theft ? ", theft recorded" : ""}`;
            return (
              <span key={d.date} role="gridcell" aria-label={label} tabIndex={off ? undefined : 0}
                className={`cell ${off ? "void" : "l" + level(d.deaths)} ${d.theft ? "theft" : ""}`}
                {...(off ? {} : bind(label))} />
            );
          }),
          <span key={w.week + "p"} className={`pct ${w.over ? "over" : ""}`} title={w.over ? `Over ${grid.threshold}%` : undefined}>
            {w.over ? "▲ " : ""}{pct(w.pct)}
          </span>,
        ])}
      </div>
      <div className="legend">
        <span><i style={{ background: "var(--seq-0)" }} />0</span>
        <span><i style={{ background: "var(--seq-1)" }} />1</span>
        <span><i style={{ background: "var(--seq-2)" }} />2 to 3</span>
        <span><i style={{ background: "var(--seq-3)" }} />4+</span>
        <span style={{ color: "var(--warn)" }}>▲ week over {grid.threshold}%</span>
        <span><i style={{ boxShadow: "inset 0 0 0 2px var(--bad)" }} />T theft</span>
      </div>
      {tipNode}
    </div>
  );
}

function niceStep(raw) {
  const p = 10 ** Math.floor(Math.log10(raw || 1));
  return [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= raw) || p * 10;
}

/** Weekly sales in KES: one series, so no legend; hover or focus for exact values. */
export function SalesBars({ weeks }) {
  const [bind, tipNode] = useTip();
  const W = 560, H = 200, padL = 46, padB = 24, padT = 10;
  const max = Math.max(...weeks.map(w => +w.total), 1);
  const step = niceStep(max / 3);
  const top = Math.ceil(max / step) * step;
  const y = v => padT + (H - padT - padB) * (1 - v / top);
  const band = (W - padL) / weeks.length, bw = Math.min(36, band * 0.55);
  const ticks = [];
  for (let v = 0; v <= top; v += step) ticks.push(v);
  const peak = weeks.reduce((a, b) => (+b.total > +a.total ? b : a), weeks[0]);

  return (
    <div className="bars">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Sales by week in KES">
        <g className="grid">
          {ticks.map(v => (
            <g key={v}>
              <line x1={padL} x2={W} y1={y(v)} y2={y(v)} />
              <text x={padL - 6} y={y(v) + 4} textAnchor="end">{v >= 1000 ? `${num(v / 1000)}k` : num(v)}</text>
            </g>
          ))}
        </g>
        {weeks.map((w, i) => {
          const x = padL + band * i + (band - bw) / 2, v = +w.total, yt = y(v), yb = y(0);
          const r = Math.min(4, yb - yt);
          const label = `Week of ${fmtDate(w.start)}: ${kes(v)} · ${w.birds} birds`;
          return (
            <g key={w.week}>
              <rect className="hit" x={padL + band * i} y={padT} width={band} height={H - padT - padB}
                fill="transparent" tabIndex={0} aria-label={label} {...bind(label)} />
              {v > 0 && <path className="bar"
                d={`M${x},${yb}V${yt + r}Q${x},${yt} ${x + r},${yt}H${x + bw - r}Q${x + bw},${yt} ${x + bw},${yt + r}V${yb}Z`} />}
              <text x={x + bw / 2} y={H - 6} textAnchor="middle">{fmtDate(w.start)}</text>
            </g>
          );
        })}
      </svg>
      {+peak.total > 0 && <div className="muted">Best week: {fmtDate(peak.start)}, {kes(peak.total)}</div>}
      <details className="muted" style={{ marginTop: 6 }}>
        <summary>Show as table</summary>
        <table><tbody>{weeks.map(w => (
          <tr key={w.week}><td>Week of {fmtDate(w.start)}</td><td className="r num">{kes(w.total)}</td>
            <td className="r num">{w.birds} birds</td></tr>
        ))}</tbody></table>
      </details>
      {tipNode}
    </div>
  );
}
