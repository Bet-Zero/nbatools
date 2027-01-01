import type {
  ColumnId,
  GameRequest,
  Identities,
  Identity,
  Step,
} from "../../api/search";
import { metricLabels } from "../../api/search";
import catalog from "../../api/statLines.json";
import { newRequest } from "../../lib/search";
import { keyFor, primary, withMeasures } from "../../lib/statLines";
import { questionKey } from "../../storage/questionKey";
import { titleFor } from "../explore/split";

export type Goal = "player" | "team" | "leaders";
export type Choices = {
  goal: Goal;
  season: string;
  season_type: GameRequest["season_type"];
  subject: "player" | "team";
  selected?: number;
  against?: number;
  division?: string;
  state: "" | "with" | "without" | "both";
  partner?: number;
  result: "" | "W" | "L";
  venue: "" | "home" | "away" | "neutral";
  last?: number;
  within: boolean;
  measures: ColumnId[];
  record: boolean;
  minimum: number;
  rank: "desc" | "asc";
};

export function start(
  goal: Goal,
  scope: Pick<GameRequest, "season" | "season_type"> = newRequest(),
): Choices {
  return {
    goal,
    season: scope.season,
    season_type: scope.season_type,
    subject: goal === "team" ? "team" : "player",
    state: "",
    result: "",
    venue: "",
    within: false,
    measures: [],
    record: goal === "team",
    minimum: 1,
    rank: "desc",
  };
}

export function requestFor(d: Choices): GameRequest | undefined {
  if (
    (!d.selected && d.goal !== "leaders") ||
    (!d.measures.length && !d.record) ||
    (d.state &&
      (!d.partner || (d.subject === "player" && d.selected === d.partner)))
  )
    return;
  const steps: Step[] = [];
  if (d.state && d.state !== "both")
    steps.push({ player_id: d.partner!, state: d.state });
  if (d.division)
    steps.push({ field: "division", value: d.division, side: "opponent" });
  if (d.venue) steps.push({ venue: d.venue });
  if (d.result && (!d.last || !d.within)) steps.push({ wl: d.result });
  if (d.last) steps.push({ last: d.last });
  if (d.result && d.within && d.last) steps.push({ wl: d.result });
  const q: GameRequest = {
    season: d.season,
    season_type: d.season_type,
    subject: d.subject,
    ...(d.selected &&
      (d.subject === "team"
        ? { team_ids: [d.selected] }
        : { player_ids: [d.selected] })),
    ...(d.against && { opponent_ids: [d.against] }),
    ...(d.state === "both" && { split_by_player: d.partner }),
    ...(d.record
      ? { metric: "pts", calculation: "record" }
      : primary(d.measures[0])),
    group_by: d.subject,
    minimum: d.minimum,
    rank: d.goal === "leaders" ? d.rank : null,
    steps,
  };
  return d.measures.length > 1 ? withMeasures(q, d.measures) : q;
}

// Only move a resolved question into the compact controls if it round-trips
// exactly. Linked work and any unrepresented fields keep the precise editor.
export function restore(q: GameRequest): Choices | undefined {
  const subject = q.subject ?? "player";
  const id = subject === "team" ? q.team_ids?.[0] : q.player_ids?.[0];
  const d = start(q.rank ? "leaders" : subject, q);
  d.subject = subject;
  d.selected = id;
  d.against = q.opponent_ids?.[0];
  d.record = q.calculation === "record";
  const key = keyFor(q.metric, q.calculation);
  d.measures = q.analysis?.measures ?? (key ? [key] : []);
  d.minimum =
    q.analysis?.minimums.find((f) => f.stat === "games")?.minimum ?? q.minimum;
  d.rank = q.rank ?? "desc";
  if (q.split_by_player) {
    d.partner = q.split_by_player;
    d.state = "both";
  }
  for (const s of q.steps) {
    if ("venue" in s) d.venue = s.venue;
    if ("field" in s && s.field === "division") d.division = s.value;
    if ("last" in s) d.last = s.last;
    if ("wl" in s) {
      d.within = !!d.last;
      d.result = s.wl;
    }
    if ("player_id" in s && (s.state === "with" || s.state === "without")) {
      d.partner = s.player_id;
      d.state = s.state;
    }
  }
  if (
    (q.rank && (id || d.state || d.record)) ||
    (d.minimum > 1 && !q.rank) ||
    (d.against && d.division)
  )
    return;
  const built = requestFor(d);
  return built &&
    questionKey({ query: "", request: built }) ===
      questionKey({ query: "", request: q })
    ? d
    : undefined;
}

const list = new Intl.ListFormat("en", { type: "conjunction" });
export function statPhrase(d: Choices) {
  if (d.record) return "record";
  if (!d.measures.length) return "stats";
  const stats = d.measures.map((k) => catalog[k]);
  if (stats.every((s) => s.calculation === "average"))
    return (
      list.format(
        d.measures.map((k) => metricLabels[primary(k).metric].toLowerCase()),
      ) + " per game"
    );
  return list.format(d.measures.map((k) => titleFor(k)));
}
export function countChoices(d: Choices) {
  const unit = d.result === "W" ? "wins" : "losses";
  const other = d.result === "W" ? "Wins" : "Losses";
  return [
    "Last " + d.last + " " + unit,
    other + " in last " + d.last + " games",
  ];
}
export function describe(
  d: Choices,
  names: Pick<Identities, "players" | "teams"> | null | undefined,
  saved: Identity[],
) {
  function find(id: number | undefined, team = false) {
    if (!id) return;
    return (
      (team ? names?.teams : names?.players)?.find((i) => i.id === id) ??
      saved.find((i) => i.id === id)
    );
  }
  const team = d.subject === "team";
  const who = find(d.selected, team);
  const partner = find(d.partner);
  const opponent = find(d.against, true);
  const participation = d.state === "both" ? "with and without" : d.state;
  const teammate =
    participation && participation + " " + (partner?.name ?? "a teammate");
  const against = d.division
    ? "against the " + d.division + " Division"
    : d.against
      ? "against " + (opponent?.name ?? "an opponent")
      : "";
  const matches =
    d.result === "W" ? "wins" : d.result === "L" ? "losses" : "games";
  const venue =
    d.venue === "away"
      ? "on the road"
      : d.venue === "home"
        ? "at home"
        : d.venue
          ? "at neutral sites"
          : "";
  const unit = d.result === "W" ? "win" : d.result === "L" ? "loss" : "game";
  const span = d.last
    ? d.within && d.result
      ? "in " +
        matches +
        " from the last " +
        (d.last === 1 ? "game" : d.last + " games")
      : "in the last " + (d.last === 1 ? unit : d.last + " " + matches)
    : d.result
      ? "in " + matches
      : "";
  const primary =
    d.goal === "leaders"
      ? (team ? "Teams" : "Players") +
        " ranked by " +
        statPhrase(d) +
        (d.rank === "asc" ? ", lowest first" : "")
      : (who?.name ?? (team ? "Team" : "Player")) +
        (team && who?.name.endsWith("s") ? "’ " : "’s ") +
        statPhrase(d);
  const sentence =
    [
      primary,
      span,
      teammate,
      against,
      venue,
      "in " + d.season.replace("-", "–"),
    ]
      .filter(Boolean)
      .join(" ") + (d.minimum > 1 ? " (min. " + d.minimum + " games)" : "");
  return { who, partner, opponent, sentence, teammate };
}

// Captions are display-only. Keep the full scope if even one identity,
// constraint or step order isn't covered by the guided sentence.
export function resolvedCaption(
  q: GameRequest,
  names?: Pick<Identities, "players" | "teams">,
) {
  const d = restore(q);
  if (!d) return;
  const { who, partner, opponent, sentence } = describe(d, names, []);
  if (
    (d.selected && !who) ||
    (d.partner && !partner) ||
    (d.against && !opponent)
  )
    return;
  return sentence + (d.season_type === "Playoffs" ? " · Playoffs" : "");
}
