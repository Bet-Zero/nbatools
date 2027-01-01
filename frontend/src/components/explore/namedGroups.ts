import { sideOrder } from "../../lib/splitDifference";
import { credits } from "../../api/metricTerms";
import { dateSpan } from "../../lib/displayDates";
import { sharedArt } from "./artwork";
import type { Facts, Sample } from "./answer";
import { groupAxis, splitAxes } from "./groupAxes";
import type { unrankedListing } from "./answerField";

// Separate subjects are not operands just because they share an axis.
// A few requested subjects can each show their whole breakdown. Labels,
// drills, sample sizes and numeric readings still come from the same rows.
export function namedGroups(
  a: Facts,
  listing: ReturnType<typeof unrankedListing>,
) {
  const splits = listing?.splits;
  if (
    !listing ||
    !splits ||
    !a.whole ||
    a.ids.length < 2 ||
    a.ids.length > 4 ||
    a.rows.length > 12 ||
    !a.ids.every((id) => a.rows.some((x) => x.id === id)) ||
    !a.validRecords ||
    a.measures.some((c) => c.extreme)
  )
    return;
  const axis = groupAxis(a) ?? splitAxes(a, true);
  const splitKey = a.by.find((k) => k !== a.subject);
  const heading =
    (axis?.categories?.length === 1
      ? axis.categories[0][0].toUpperCase() + axis.categories[0].slice(1)
      : axis?.caption) ??
    (splitKey ? splitKey[0].toUpperCase() + splitKey.slice(1) : "Split");
  const clusters = [];
  const label = (x: Sample) =>
    (axis?.peer && axis.name(x, true)) || splits.parts.get(x.drill)!;
  const order = (x: Sample) =>
    axis?.priority?.(x) ?? axis?.order?.indexOf(label(x));
  for (const id of a.ids) {
    const items = a.rows.filter((x) => x.id === id);
    const name = items[0].name;
    const names = new Set(items.map(label));
    if (
      names.size !== items.length ||
      items.some((x) => x.name !== name) ||
      items.length > 6
    )
      return;
    items.sort((x, y) => {
      const o = order(x);
      if (o != null) return o - order(y)!;
      return splitKey === "season" || splitKey === "month"
        ? String(x.groups[splitKey]).localeCompare(String(y.groups[splitKey]))
        : 0;
    });
    const art = sharedArt(items);
    const dates = items.flatMap((x) => x.dates ?? []).sort();
    const range =
      dates.length === 2 * items.length
        ? dateSpan(dates[0], dates.at(-1))
        : undefined;
    const rows = items.map((x) => ({
      x,
      label: label(x) + (!art.team && x.art.team ? " · " + x.art.team : ""),
    }));
    clusters.push({ id, name, art, range, rows });
  }
  return {
    title:
      ((listing.featured.length === 1 &&
        listing.featured[0].quotient?.phrase) ||
        listing.featured
          .slice(0, 2)
          .map((c) => c.label)
          .join(" & ")) +
      " by " +
      splits.category,
    summary: clusterSummary(a, clusters, listing.featured),
    heading,
    clusters,
    ordered: clusters.flatMap((x) => x.rows.map((y) => y.x)),
  };
}

function clusterSummary(
  a: Facts,
  blocks: { name: string; rows: { x: Sample }[] }[],
  featured: Facts["measures"],
) {
  const [c] = featured;
  if (
    a.by.length !== 2 ||
    !c ||
    !a.complete ||
    featured.length !== 1 ||
    a.period ||
    a.having.length ||
    a.floors.length ||
    a.steps.length
  )
    return;
  const d = a.by.find((k) => k !== a.subject);
  const where =
    d === "venue"
      ? ["at home", "on the road"]
      : d === "outcome"
        ? ["in wins", "in losses"]
        : d === "role"
          ? ["as starters", "off the bench"]
          : undefined;
  const field = credits[c.metric];
  const what =
    c.quotient && !c.quotient.share
      ? "had more " + c.quotient.phrase + " "
      : field && !c.derived && c.basis === "average"
        ? "averaged more " + field + " per game "
        : undefined;
  if (!where || !what || !d) return;
  const signs = blocks.map(({ rows }) => {
    if (rows.length !== 2) return;
    const [x, y] = rows.map((v) => v.x);
    const sides = sideOrder(d);
    if (!sides || x.groups[d] !== sides[0] || y.groups[d] !== sides[1]) return;
    const l = x.values[c.key],
      r = y.values[c.key];
    if (
      l.uncertain ||
      r.uncertain ||
      l.raw == null ||
      r.raw == null ||
      l.text === r.text ||
      l.raw === r.raw
    )
      return;
    return l.raw > r.raw ? 0 : 1;
  });
  const [x, y] = signs;
  if (x == null || y == null) return;
  if (signs.every((s) => s === x))
    return (
      (blocks.length === 2 ? "Both" : "All " + blocks.length) +
      " " +
      a.subject +
      "s " +
      what +
      where[x] +
      "."
    );
  if (blocks.length !== 2) return;
  if (d === "role") return;
  const [first, last] = blocks.map((t) => t.name);
  return (
    first +
    " " +
    what +
    where[x] +
    ", while " +
    last +
    " did so " +
    where[y] +
    "."
  );
}
