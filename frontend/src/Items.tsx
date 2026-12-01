/** A reply's items under its bubble: a table (and the chart its shape allows) or a listing. A selectable listing's
 * entries are buttons that send the entry's key or number as the user's text, exactly what a text channel asks for. */
import { useEffect, useRef } from "react";

import type { Item, Listing, Table } from "./Analysis";

const cell = (v: string | number | boolean | null) => (v === null ? "" : typeof v === "number" ? v.toLocaleString() : String(v));

function Chart({ table }: { table: Table }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let gone = false;
    import("./chart").then((m) => (gone ? undefined : m.draw(el, table))).catch(() => el.replaceChildren());
    return () => { gone = true; };
  }, [table]);
  return <div className="chart" ref={ref} />;
}

function TableView({ table }: { table: Table }) {
  const numeric = new Set(table.columns.filter((c) => c.type === "number").map((c) => c.name));
  return (
    <div className="item table">
      <div className="item-title">{table.title} · {table.row_count.toLocaleString()} rows</div>
      {table.chart && <Chart table={table} />}
      <div className="scroll">
        <table>
          <thead><tr>{table.columns.map((c) => <th key={c.name} className={numeric.has(c.name) ? "num" : ""}>{c.name}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className={numeric.has(table.columns[j].name) ? "num" : ""}>{cell(v)}</td>)}</tr>)}</tbody>
        </table>
      </div>
      {table.row_count > table.rows.length && <div className="muted small">… and {(table.row_count - table.rows.length).toLocaleString()} more</div>}
    </div>
  );
}

function ListView({ list, onPick }: { list: Listing; onPick?: (text: string) => void }) {
  const pick = list.select !== "none" && onPick;
  return (
    <div className="item list">
      {list.title && <div className="item-title">{list.title}</div>}
      <ol className={list.entries.some((e) => e.key) ? "keyed" : ""}>
        {list.entries.map((e, i) => {
          const key = e.key ?? String(i + 1);
          const body = <>{e.url ? <a href={e.url} target="_blank" rel="noreferrer">{e.label}</a> : e.label}{e.detail && <span className="muted"> — {e.detail}</span>}</>;
          return <li key={i}>{pick ? <button type="button" onClick={() => onPick(key)}>{e.key ? `(${e.key}) ` : ""}{body}</button> : body}</li>;
        })}
      </ol>
    </div>
  );
}

export default function Items({ items, onPick }: { items: Item[]; onPick?: (text: string) => void }) {
  if (!items.length) return null;
  return <>{items.map((it, i) => (it.kind === "table" ? <TableView key={i} table={it} /> : <ListView key={i} list={it} onPick={onPick} />))}</>;
}
