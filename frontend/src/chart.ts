/** A `Table` with a `ChartHint` becomes a Vega-Lite spec: one mark, x and y from the hint, colour from `series`.
 * A pure function of the table, so the console and the embed page draw the same chart. Also built on its own as
 * `dist/chart.js` (see vite.chart.config.ts) for the embed page, which loads nothing from a third party. */
import embed, { type VisualizationSpec } from "vega-embed";
import { expressionInterpreter } from "vega-interpreter";

import type { Column, Table } from "./Analysis";

const TYPES: Record<Column["type"], "quantitative" | "temporal" | "nominal"> = { number: "quantitative", date: "temporal", text: "nominal", bool: "nominal" };

export function spec(table: Table, colors: { ink: string; line: string; accent: string }): VisualizationSpec | null {
  const c = table.chart;
  if (!c) return null;
  const type = (name: string) => TYPES[table.columns.find((col) => col.name === name)?.type ?? "text"];
  const values = table.rows.map((r) => Object.fromEntries(table.columns.map((col, i) => [col.name, r[i]])));
  return {
    $schema: "https://vega.github.io/schema/vega-lite/v6.json",
    data: { values },
    mark: c.mark === "line" ? { type: "line", point: true } : { type: c.mark },
    width: "container",
    height: 200,
    encoding: {
      x: { field: c.x, type: type(c.x), sort: null, axis: { labelAngle: 0 } },
      y: { field: c.y, type: type(c.y) },
      ...(c.series ? { color: { field: c.series, type: "nominal" } } : {}),
    },
    config: {
      background: "transparent",
      axis: { labelColor: colors.ink, titleColor: colors.ink, gridColor: colors.line, domainColor: colors.line, tickColor: colors.line },
      legend: { labelColor: colors.ink, titleColor: colors.ink },
      view: { stroke: null },
      bar: { color: colors.accent },
      line: { color: colors.accent },
      point: { color: colors.accent, filled: true },
    },
  };
}

/** Draw `table`'s chart into `el`; colours are read from the element's computed style (`--ink`, `--line`, `--accent`). */
export async function draw(el: HTMLElement, table: Table): Promise<void> {
  const style = getComputedStyle(el);
  const read = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  const s = spec(table, { ink: read("--ink", style.color), line: read("--line", "#ccc"), accent: read("--accent", style.color) });
  if (!s) return;
  // the interpreter keeps Vega off `new Function`, so the console's CSP (`script-src 'self'`) allows it
  await embed(el, s, { actions: false, renderer: "svg", ast: true, expr: expressionInterpreter });
}
