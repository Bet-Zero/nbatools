import type {
  GameStage,
  StudyResult,
  SummaryStage,
  Test,
} from "../../api/study";
import { metricLabels, type Metric, type Threshold } from "../../api/search";
import { studyTeam } from "../../lib/studyTeams";
import { sampleCount } from "./split";
import { conditionStat, sampleParts, thresholdAction } from "./gameScope";
import { studyValue } from "./studyCard";
import type { StudyStory } from "./studyStory";

export type GameFrequency = {
  matched: string;
  eligible: string;
  hits: number;
  rate: number;
  action: string;
  when: string;
};

// Resolve the links back to the per-game tests. Only a count of one
// eligible trial per game can support a game log with this denominator.
function gameTrials(s: GameStage, end: SummaryStage) {
  const ratio = end.compute?.[0];
  if (
    end.metrics.length !== 2 ||
    end.metrics.some((m) => m.op !== "sum" || m.weight) ||
    end.compute?.length !== 1 ||
    ratio?.op !== "share" ||
    ratio.args?.length !== 2
  )
    return;
  const [hit, base] = ratio.args;
  if (typeof hit !== "string" || typeof base !== "string" || hit === base)
    return;
  function input(id: string) {
    const key = end.metrics.find((m) => m.id === id)?.column;
    return s.compute?.find((c) => c.id === key && c.op === "count_if");
  }
  const success = input(hit),
    eligible = input(base);
  const test = eligible?.tests?.[0],
    match = success?.tests?.[0];
  if (
    !success ||
    !eligible ||
    eligible === success ||
    eligible.tests?.length !== 1 ||
    test?.column !== "games" ||
    test.value !== 1 ||
    test.op !== "eq" ||
    !match ||
    success.tests?.length !== 1
  )
    return;
  const combined = s.compute?.find((c) => c.id === match.column);
  if (
    combined &&
    (combined.op !== "count_if" ||
      !combined.tests?.length ||
      match.op !== "eq" ||
      match.value !== combined.tests.length)
  )
    return;
  const tests = combined?.tests ?? [match];
  if (
    s.compute?.length !== (combined ? 3 : 2) ||
    s.measures.some((m) => !tests.some((t) => t.column === m))
  )
    return;
  return {
    hit,
    base,
    ratio: ratio.id,
    matched: "test_" + success.id,
    eligible: "test_" + eligible.id,
    tests,
  };
}

function threshold(test: Test, stage: GameStage): Threshold | undefined {
  const { column, op, value } = test;
  const stat = column.replace(/^total_/, "") as Metric;
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    !stage.measures.includes(column) ||
    !Object.hasOwn(metricLabels, stat) ||
    !["gt", "ge", "lt", "le", "eq"].includes(op) ||
    !(
      column.startsWith("total_") ||
      ["fg_pct", "fg3_pct", "ft_pct"].includes(column)
    )
  )
    return;
  return {
    stat,
    min_value: op === "lt" || op === "le" ? null : value,
    max_value: op === "gt" || op === "ge" ? null : value,
    strict_min: op === "gt",
    strict_max: op === "lt",
  };
}

// A last-N step is safe here only when it is the entire selection.
// Keep unfamiliar orderings, restricted denominators and rankings in the
// detailed study so a shorter sentence cannot change their meaning.
function population(s: GameStage, total: number) {
  const steps = s.steps ?? [];
  const opponent = s.opponent_ids?.[0];
  const club = opponent && studyTeam(opponent, s);
  if (s.opponent_ids?.length && (s.opponent_ids.length !== 1 || !club)) return;
  const first = steps[0];
  const recent = steps.length === 1 && "last" in first && first.last === total;
  const parts = sampleParts(recent ? [] : steps, {});
  if (!parts || !steps.every((t) => "wl" in t || "venue" in t || recent))
    return;
  return {
    unit: "of " + parts.noun,
    when: recent ? "of" : "during",
    group: [
      recent ? (s.subject === "team" ? "their last" : "his last") : "",
      sampleCount(total, parts.noun),
      club && "against " + club,
    ]
      .filter(Boolean)
      .join(" "),
  };
}

export function frequencyStory(
  r: StudyResult,
  stage: GameStage,
  end: SummaryStage,
): StudyStory | undefined {
  const row = r.rows[0];
  if (
    stage.name !== end.source ||
    end.rank ||
    end.having?.length ||
    end.count_empty ||
    stage.window ||
    stage.member ||
    stage.minimums?.length
  )
    return;
  const subject = stage.subject ?? "player";
  const ids = subject === "team" ? stage.team_ids : stage.player_ids;
  if (
    ids?.length !== 1 ||
    ids[0] !== row.keys[subject] ||
    !row.labels[subject] ||
    (subject === "team" ? stage.player_ids : stage.team_ids)?.length ||
    end.by.join() !== subject ||
    stage.by?.join() !== subject + ",game"
  )
    return;
  const spec = gameTrials(stage, end);
  if (!spec) return;
  const rate = row.values[spec.ratio],
    hits = row.values[spec.hit],
    games = row.values[spec.base];
  if (
    r.columns[spec.ratio]?.unit !== "fraction" ||
    r.columns[spec.hit]?.unit !== "tests" ||
    r.columns[spec.base]?.unit !== "tests" ||
    typeof hits !== "number" ||
    !Number.isSafeInteger(hits) ||
    hits < 0 ||
    typeof games !== "number" ||
    !Number.isSafeInteger(games) ||
    games <= 0 ||
    hits > games ||
    r.stages.find((x) => x.name === stage.name)?.groups !== games ||
    typeof rate !== "number" ||
    !Number.isFinite(rate) ||
    Math.abs(rate - hits / games) > Number.EPSILON
  )
    return;
  const scope = population(stage, games);
  const checks = spec.tests.map((t) => threshold(t, stage));
  if (!scope || !checks.every((t) => t !== undefined)) return;
  const tags = checks.map(conditionStat);
  const verb =
    checks.length === 1
      ? thresholdAction(checks[0])
      : "had " + new Intl.ListFormat("en").format(tags.map((t) => t.words));
  const sample = hits + " of " + scope.group;
  const season =
    stage.season.replace("-", "–") + " " + stage.season_type.toLowerCase();
  return {
    heading: tags.map((t) => t.tag).join(" · "),
    identity: row,
    unit: scope.unit,
    value: studyValue(r, row, spec.ratio),
    sample,
    sentence:
      row.labels[subject] +
      " " +
      verb +
      " in " +
      sample +
      " " +
      scope.when +
      " the " +
      season +
      ".",
    tableTitle: "Game frequency",
    gameSample: {
      stage,
      games,
      frequency: {
        hits,
        rate,
        matched: spec.matched,
        eligible: spec.eligible,
        action: verb,
        when: scope.when,
      },
    },
  };
}
