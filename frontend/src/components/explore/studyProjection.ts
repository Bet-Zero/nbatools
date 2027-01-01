import { sameFields } from "../../api/sameFields";
import type { StudyResult, StudyRow } from "../../api/study";
import { completePopulation } from "../../lib/collection";

// Derive retains each source group and can add calculation columns. A
// join, reduction, predicate or rank can alter membership or the question.
// Keep those studies on their own evidence path. Never rewrite the request.
function projectionChain(r: StudyResult) {
  const stages = r.request.stages;
  const source = stages[0];
  if (
    stages.length < 2 ||
    stages.at(-1)?.name !== r.view ||
    source.kind !== "games" ||
    source.member ||
    source.opposed ||
    source.boundary ||
    source.shots ||
    source.grid ||
    source.subtotals?.length ||
    source.bands?.length ||
    (source.basis && source.basis !== "game") ||
    r.stages.length !== stages.length ||
    !r.generation ||
    !r.complete ||
    !r.membership_complete ||
    !completePopulation(r)
  )
    return;
  const keys = source.by?.length ? source.by : [source.subject ?? "player"];
  const fields = new Set([
    "games",
    "first_date",
    "last_date",
    ...source.measures,
  ]);
  if (source.window) fields.add("slots");
  const names = new Set<string>();
  const compute = [];
  for (const [i, step] of stages.entries()) {
    const meta = r.stages[i],
      previous = stages[i - 1];
    if (
      !meta ||
      meta.name !== step.name ||
      meta.kind !== step.kind ||
      names.has(step.name) ||
      step.rank ||
      step.having?.length ||
      !meta.complete ||
      !meta.membership_complete ||
      meta.rank_complete === false ||
      meta.additional_possible_groups ||
      meta.groups !== r.group_count ||
      !sameFields(meta.keys, keys) ||
      !sameFields(meta.parents, i ? [previous.name] : []) ||
      (i &&
        (step.kind !== "derive" ||
          step.source !== previous.name ||
          meta.inputs !== r.group_count))
    )
      return;
    names.add(step.name);
    for (const f of step.compute ?? []) {
      if (fields.has(f.id) || !Object.hasOwn(r.columns, f.id)) return;
      compute.push(f);
      fields.add(f.id);
    }
  }
  return { source, compute, parents: stages.slice(0, -1).reverse() };
}
export type Projection = NonNullable<ReturnType<typeof projectionChain>>;

export function gameProjection(r: StudyResult) {
  const p = projectionChain(r);
  if (!p) return;
  if (r.drill == null) return r.support ? undefined : p;
  if (
    Number.isSafeInteger(r.drill) &&
    r.drill >= 0 &&
    r.drill < r.group_count &&
    r.rows.length === 1 &&
    retainedParents(p, r, r, r.rows[0])
  )
    return p;
}

// A derived drill links each retained parent once, in addition to the
// dated games. Validate the original credits before adding any log page.
export function retainedParents(
  p: Projection,
  parent: StudyResult,
  page: StudyResult,
  row: StudyRow,
) {
  const support = page.support;
  if (
    !support ||
    support.scope ||
    !completePopulation(page) ||
    support.linked_groups !== p.parents.length ||
    support.links.length !== p.parents.length ||
    support.records.some((e) => e.links?.length) ||
    !sameFields(parent.stages, page.stages)
  )
    return false;
  const values = { ...row.values };
  return p.parents.every((input, i, list) => {
    const pos = list.length - 1 - i;
    const link = support.links.find((x) => x.stage === input.name);
    if (!link) return false;
    for (const f of parent.request.stages[pos + 1].compute ?? [])
      delete values[f.id];
    const x = link.row;
    return (
      sameFields(x.keys, row.keys) &&
      sameFields(x.labels, row.labels) &&
      sameFields(x.values, values) &&
      sameFields(x.rate_inputs, row.rate_inputs) &&
      sameFields(x.missing, row.missing) &&
      sameFields(x.evidence, row.evidence) &&
      x.rank === row.rank &&
      x.tied === row.tied &&
      (sameFields(x.context, row.context) ||
        (!pos &&
          !!p.source.window &&
          sameFields(x.context, {
            ...row.context,
            window_size: values.slots + " of " + p.source.window.size,
          })))
    );
  });
}
