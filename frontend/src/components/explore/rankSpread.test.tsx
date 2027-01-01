import { columnLabel } from "../../lib/studyDisplay";
import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { cellText } from "./answerMeasures";
import { evidence } from "./evidence";

function spread(
  kind: "sd_pts" | "median_pts" | "avg_pts" = "sd_pts",
  cut = true,
) {
  const [, r] = ranking();
  const q = r.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.measures = ["avg_pts", "median_pts", "sd_pts"];
  q.rank = {
    column: kind,
    order: kind === "sd_pts" ? "asc" : "desc",
    percentile: true,
    ...(cut ? { top: 3 } : {}),
  };
  q.having = [{ column: "avg_pts", op: "ge", value: 15 }];
  const meta = r.stages[0];
  meta.inputs = 60;
  meta.excluded = {
    ...meta.excluded,
    calculated_filters: 8,
    ...(cut ? { below_cutoff: 49 } : {}),
  };
  if (cut) r.group_count = meta.groups = 3;
  Object.assign(r.columns, {
    median_pts: {
      unit: "PTS",
      label: "unrelated text",
      precision: 2,
      dimension: "PTS",
    },
    sd_pts: {
      unit: "PTS",
      label: "old copy",
      precision: 2,
      dimension: "PTS",
      denominator: "games",
    },
    percentile: {
      unit: "fraction",
      label: "arbitrary",
      dimension: "percentile:" + kind,
      denominator: "equal",
      precision: 2,
    },
  });
  for (const [i, row] of r.rows.entries()) {
    row.values.median_pts = i ? 21 : 23;
    row.values.sd_pts = i ? 7.71 : 7;
    row.values.percentile = 1 - (i + 0.5) / 52;
  }
  return { r, q, meta };
}
for (const kind of ["sd_pts", "median_pts", "avg_pts"] as const) {
  it(
    "retains the requested percentile and its full field beside " + kind,
    () => {
      const { r } = spread(kind);
      const plan = planStudy(r),
        a = plan.answer;
      expect(a.layout).toBe("ranking");
      expect(a.ranking?.chart).toHaveLength(2);
      expect(a.ranking?.standalone).toContain("52 players");
      expect(a.ranking?.standalone).toMatch(/percentile/i);
      expect(cellText(a, r.rows[0], "percentile")).toBe("99.0%");
      for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
        const node = render(
          <StudyHeadline result={r} plan={plan} wording="" style={style} />,
        ).container;
        for (const surface of [node, copyCard(node)]) {
          expect(surface).toHaveTextContent(/Pat Moss.*2 bench appearances/);
          expect(surface).toHaveTextContent(/52 players/);
          expect(surface).toHaveTextContent(/percentile.*99.0%/i);
          expect(surface).toHaveTextContent(/15.*points per game/);
          expect(surface).toHaveTextContent(/Small sample/);
          if (kind === "sd_pts")
            expect(surface).toHaveTextContent(
              /Lower values earn higher percentiles/,
            );
          expect(surface).not.toHaveTextContent(
            /arbitrary|old copy|unrelated text/,
          );
          if (style === "Classic" && kind !== "avg_pts")
            expect(surface).toHaveTextContent(
              kind === "sd_pts"
                ? /lowest standard deviation in points/i
                : /highest median number of points/i,
            );
        }
      }
      const table = evidence(r, undefined, plan).grid;
      expect(JSON.stringify(table)).toContain("99.0%");
    },
  );
}
it("handles tied leaders at the same midpoint, including on a first page", () => {
  const { r } = spread("median_pts", false);
  for (const x of r.rows) {
    x.values.median_pts = 23;
    x.values.percentile = 51 / 52;
    x.rank = x.evidence!.verified_rank = 1;
    x.tied = x.evidence!.verified_tied = 2;
  }
  const a = planStudy(r).answer;
  expect(a.ranking?.tied).toBe(2);
  expect(a.ranking?.story).toContain("2 players tied for the highest median");
  for (const row of a.ranking!.entries) expect(row.basis).toContain("98.1%");
});
it.each([
  "weight",
  "dimension",
  "order",
  "membership",
  "value",
  "size",
  "uncertain",
  "scale",
])(
  "keeps specialized or unreliable percentile results separate (%s)",
  (why) => {
    const { r, q, meta } = spread();
    if (why === "weight") q.rank!.weight = "games";
    if (why === "dimension")
      r.columns.percentile.dimension = "percentile:median_pts";
    if (why === "order") r.rows[0].values.percentile = 0.5 / 52;
    if (why === "membership") meta.membership_complete = false;
    if (why === "value") r.rows[0].values.percentile = null;
    if (why === "size") meta.excluded.below_cutoff = 48;
    if (why === "uncertain") r.rows[0].missing = ["percentile"];
    if (why === "scale") r.columns.percentile.denominator = "minutes";
    expect(planStudy(r).answer.ranking).toBeUndefined();
  },
);

it("identifies the distribution and its percentile in the accessible sort names", () => {
  const { r } = spread();
  expect(columnLabel(r, "sd_pts")).toBe("Population SD · points");
  expect(columnLabel(r, "median_pts")).toBe("Median · points");
  expect(columnLabel(r, "percentile")).toBe("Percentile");
});

function tiedOpening() {
  const { r, q, meta } = spread("sd_pts", false);
  delete q.rank!.percentile;
  delete r.columns.percentile;
  meta.complete = r.complete = false;
  meta.excluded.unresolved = 2;
  r.notes = [
    "A separate warning.",
    "We left out two rows.",
    "Some rows could change.",
  ];
  r.note_info = [
    null,
    { code: "excluded_support", count: 2 },
    { code: "marked_values" },
  ];
  for (const row of r.rows) {
    delete row.values.percentile;
    row.rank = row.evidence!.verified_rank = 1;
    row.tied = row.evidence!.verified_tied = 2;
    row.values.sd_pts = 0;
  }
  return r;
}

it("can settle a tied distribution headline even when lower values on later pages may change", () => {
  const r = tiedOpening();
  r.rows[0].values.games = 1;
  const plan = planStudy(r);
  const a = plan.answer;
  expect(a.ranking?.tied).toBe(2);
  expect(a.complete).toBe(false);
  expect(a.confirmed).toBeUndefined();
  expect(a.ranking?.story).toMatch(
    /2 players tied for the lowest standard deviation in points/i,
  );
  expect(a.ranking?.chart).toBeUndefined();
  expect(a.rankedSamples).toBeUndefined();
  const el = render(
    <StudyHeadline result={r} plan={plan} wording="" />,
  ).container;
  for (const surface of [el, copyCard(el)]) {
    expect(surface).toHaveTextContent(/Pat Moss.*Bonnie Foil/);
    expect(surface).toHaveTextContent(/0.+PTS SD/);
    expect(surface).toHaveTextContent(/shown ranks confirmed/i);
    expect(surface).toHaveTextContent(/2 unresolved/);
    expect(surface).toHaveTextContent(/A separate warning/);
    expect(surface).not.toHaveTextContent(/We left out|Some rows could change/);
    expect(surface).toHaveTextContent(/Other values may change/);
    expect(surface).toHaveTextContent(
      /population (standard deviation|SD).*one game.*always zero/i,
    );
  }
  const file = evidence(r, undefined, plan);
  expect(file.wording).toMatch(/shown ranks confirmed.*2 unresolved/i);
  expect(file.grid.rows).toHaveLength(2);
});
it("does not carry a settled opening over a changed rank, tie, sample or page", () => {
  for (const tamper of [
    "same rank, different values",
    "page",
    "position",
    "tying",
    "membership",
    "uncertain",
    "bounds",
    "missing",
    "provisional scope",
    "other entrants",
  ]) {
    const r = tiedOpening();
    const x = r.rows[1],
      e = x.evidence!;
    if (tamper === "page") r.offset = 2;
    if (tamper === "same rank, different values") x.values.sd_pts = 3;
    if (tamper === "position") e.position_complete = false;
    if (tamper === "tying") e.ties_complete = false;
    if (tamper === "membership") e.membership_complete = false;
    if (tamper === "uncertain") e.uncertain_measures = ["avg_pts"];
    if (tamper === "bounds") e.value_ranges = { sd_pts: [0, 1] };
    if (tamper === "missing") x.missing = ["avg_pts"];
    if (tamper === "provisional scope") r.stages[0].rank_complete = false;
    if (tamper === "other entrants") r.additional_possible_groups = 2;
    expect(planStudy(r).answer.ranking?.tied, tamper).toBeUndefined();
  }
});
