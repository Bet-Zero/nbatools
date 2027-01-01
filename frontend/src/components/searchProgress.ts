import type { Identities } from "../api/search";
import type { Identity } from "../api/study";
import { studyNames } from "./explore/studyNames";
import {
  describeRequest,
  describeScope,
  groups,
  seasonSpan,
} from "../lib/search";
import { teamSubject } from "../lib/studyTeams";
import { describeStage } from "../lib/studies";
import { measures, scopedMeasures, studyDimensions } from "../lib/records";
import type { SearchInput } from "../api/search";
import { isStudy, type ResolvedRequest } from "../api/study";
import { keyFor } from "../lib/statLines";
import { splitTitle } from "./explore/split";

/** A metric label alone would misrepresent a count, streak or grouped study. */
export function statLabel(q: ResolvedRequest) {
  if (
    isStudy(q) ||
    q.matchup ||
    q.sequence ||
    (!q.analysis &&
      q.calculation !== "record" &&
      !keyFor(q.metric, q.calculation))
  )
    return;
  const title = splitTitle(q);
  return title && title.length <= 36 ? title : undefined;
}
export function changedStat(page: SearchInput, prior: ResolvedRequest) {
  if (!("request" in page) || page.drill != null || page.view) return;
  const next = statLabel(page.request);
  return next !== statLabel(prior) ? next : undefined;
}

// An evidence error carries no result rows. Retain the submitted wording
// verbatim or describe the structured sample, never infer it from the
// error message or an earlier answer.
export function unavailableSample(page?: SearchInput) {
  if (!page || !("request" in page)) return;
  const q = page.request;
  if (!isStudy(q)) return q;
  const [s] = q.stages;
  if (q.stages.length === 1 && s?.kind === "games") return s;
}
export function evidenceScope(page: SearchInput, names?: Identities) {
  if ("query" in page) return page.query;
  const q = unavailableSample(page);
  if (!q) return;
  const cached =
    names && names.generation === page.generation ? names : undefined;
  const { identities } = studyNames(q, cached);
  if (!identities) return;
  const teams = identities.teams.map((t) => ({
    ...t,
    name: teamSubject(t.id, t.name, q),
  }));
  const players = cached?.players ?? [];
  const byGame = "Game by game";
  if (!("kind" in q)) {
    const key = keyFor(q.metric, q.calculation);
    if (
      key &&
      !q.sequence &&
      !q.matchup &&
      !q.analysis &&
      groups(q).some((key) => key === "game") &&
      groups(q).every((k) => ["game", "player", "opponent", "team"].includes(k))
    )
      return [
        measures[key],
        byGame,
        describeScope(q, { teams, players }, false, true, "breakdown"),
      ].join(" · ");
    return describeRequest(q, { teams, players });
  }
  const known: Identity[] = [
    ...teams.map((t) => ({
      keys: { team: t.id, opponent: t.id },
      labels: { team: t.name, opponent: t.name },
    })),
    ...players
      .filter((x) => q.player_ids?.includes(x.id))
      .map((x) => ({ keys: { player: x.id }, labels: { player: x.name } })),
  ];
  // Do not promote the inputs of a derived result into a requested output.
  const available = scopedMeasures(q);
  const by = q.by?.includes("game")
    ? byGame
    : q.by
        ?.filter((x) => x !== (q.subject ?? "player"))
        .map((x) => studyDimensions[x])
        .join(" and ");
  return [
    !q.compute?.length &&
      q.measures
        .map((k) => available[k])
        .filter(Boolean)
        .join(", "),
    by,
    seasonSpan(q) + " " + q.season_type.toLowerCase(),
    describeStage(q, undefined, known, true),
  ]
    .filter(Boolean)
    .join(" · ");
}
