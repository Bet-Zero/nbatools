import type { Facts, Sample } from "./answer";
import { sampleFields } from "./sampleAxis";
import { sideOrder } from "../../lib/splitDifference";
import { sampleCategory } from "./groupAxes";
import { sameFields } from "../../api/sameFields";

// A grid can contain a detail, an empty combination or a separately
// recomputed subtotal. Only the detail rows represent distinct samples.
// A subtotal never becomes another category, trial or comparison operand.
export function gridSamples(a: Facts) {
  const { scope: q, source: r, subject, rows } = a;
  if (
    !q ||
    !("kind" in q) ||
    !("view" in r) ||
    r.stages.length !== 1 ||
    !q.by?.includes(subject) ||
    (!q.grid && !q.subtotals?.length && !q.bands?.length) ||
    q.rank ||
    q.window ||
    q.period === "quarters" ||
    q.period === "halves" ||
    a.floors.length ||
    q.compute?.length ||
    q.by.includes("game")
  )
    return;
  const frame = sampleFields(a);
  const bands = frame?.bands ?? new Map();
  const fields = frame?.keys ?? q.by;
  const axes = fields.filter((k) => k !== subject);
  const rollup = q.subtotals ?? [];
  if (
    !axes.length ||
    axes.length > 3 ||
    new Set(fields).size !== fields.length ||
    bands.size !== (q.bands?.length ?? 0) ||
    !sameFields(r.stages[0].keys, fields) ||
    !rollup.every((k) => axes.includes(k)) ||
    [...bands.values()].some((b) => !b)
  )
    return;
  const title = (k: string) =>
    frame?.label(k) ??
    (k === "outcome" ? (a.period ? "final result" : "result") : k);
  const cell = (x: Sample, key: string) => {
    if (x.groups[key] === "All" && rollup.includes(key))
      return "All " + title(key);
    return frame
      ? frame.category(x, key, true)
      : sampleCategory(a, x, key, true);
  };
  const empty = new Set<Sample>(),
    detail = new Set<Sample>();
  for (const x of rows) {
    const row = x.row;
    if (
      !("keys" in row) ||
      !sameFields(Object.keys(x.groups).sort(), [...fields].sort())
    )
      return;
    const subtotal =
      !!rollup.length && rollup.every((k) => x.groups[k] === "All");
    if (
      subtotal !== !!row.context.subtotal ||
      (!subtotal && rollup.some((k) => x.groups[k] === "All")) ||
      axes.some((k) => !cell(x, k))
    )
      return;
    if (row.context.empty) {
      if (
        !q.grid ||
        subtotal ||
        x.games !== 0 ||
        x.dates ||
        row.evidence.uncertain_measures.length ||
        a.measures.some(
          (c) => c.metric !== "games" && row.values[c.key] != null,
        )
      )
        return;
      empty.add(x);
    } else if (!subtotal) detail.add(x);
  }
  const axis = axes.find((k) => sideOrder(k));
  const order = sideOrder(axis);
  function preview<T extends { x: Sample }>(items: T[], limit: number) {
    const shown = items.filter((o) => detail.has(o.x));
    if (!shown.length) return items.slice(0, limit);
    if (!order || !axis) return shown.slice(0, limit);
    const pairs = new Map<string, T[]>();
    for (const o of shown) {
      const key = JSON.stringify(
        fields.filter((k) => k !== axis).map((k) => o.x.groups[k]),
      );
      const part = pairs.get(key) ?? [];
      part.push(o);
      pairs.set(key, part);
    }
    // Prefer examples covering both sides, then the larger samples.
    // Choose by GP only, never by the result being studied.
    const size = (g: T[]) => g.reduce((s, o) => s + (o.x.games ?? 0), 0);
    const side = (o: T) => order.indexOf(String(o.x.groups[axis!]));
    const sorted = [...pairs.values()].sort(
      (a, b) => b.length - a.length || size(b) - size(a),
    );
    const first = new Map<number, T[]>();
    for (const pair of sorted) {
      const id = pair[0].x.id;
      if (id && !first.has(id)) first.set(id, pair);
    }
    const visible: T[] = [];
    for (const group of new Set([...first.values(), ...sorted])) {
      if (visible.length + group.length > limit) continue;
      visible.push(...group.sort((a, b) => side(a) - side(b)));
    }
    return visible;
  }
  return {
    fields,
    cell,
    empty,
    detail,
    preview,
    title,
    subtotal: !!rollup.length,
  };
}
