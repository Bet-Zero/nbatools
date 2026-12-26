import type { GameResult } from "../../api/search";
import { metricLabels } from "../../api/search";
import { seasonSpan } from "../../lib/search";
import { floorLabels } from "../../lib/statLines";
import { amount } from "../../lib/resultDisplay";
import { surname } from "./split";

/** Say who can cross a cutoff only when we have the whole displayed field.
 * Rank ranges do not establish that a specific entrant displaces a specific player. */
export function cutoffNote(result: GameResult) {
  const q = result.request,
    top = q.analysis?.top;
  if (
    !top ||
    !q.rank ||
    q.analysis?.within.length ||
    result.membership_complete !== false ||
    result.drill != null ||
    result.has_more ||
    result.offset ||
    result.rows.length !== result.group_count ||
    q.group_by !== (q.subject ?? "player")
  )
    return;
  const uncertain = result.rows.filter(
    (row) => row.evidence?.membership_complete !== true,
  );
  if (uncertain.length !== 1) return;
  const row = uncertain[0],
    range = row.evidence?.rank_range;
  const subject = q.subject === "team" ? row.team_name : row.player_name;
  if (!subject || !range || range[0] > top || range[1] <= top) return;
  const safe = result.group_count - 1;
  const noun = q.subject === "team" ? "team" : "player";
  const ordinal = new Intl.PluralRules("en", { type: "ordinal" });
  const label = (n: number) => {
    const category = ordinal.select(n);
    return (
      n +
      (category === "one"
        ? "st"
        : category === "two"
          ? "nd"
          : category === "few"
            ? "rd"
            : "th")
    );
  };
  const ranks =
    label(range[0]) +
    (range[1] === range[0] + 1 ? " or " : " to ") +
    label(range[1]);
  const others = safe === 1 ? noun + " is" : safe + " " + noun + "s are";
  return (
    subject +
    " could finish " +
    ranks +
    "." +
    (safe
      ? " The other " + others + " guaranteed a spot in the top " + top + "."
      : "")
  );
}

/** Only shorten an ordinary league ranking when every filter can be
 * expressed here. Other scopes keep the full structured description. */
export function rankAnswer(result: GameResult, unit: string) {
  const q = result.request,
    who = q.subject ?? "player",
    plan = q.analysis;
  if (
    !q.rank ||
    result.drill != null ||
    !result.rows.length ||
    q.group_by !== who ||
    q.start_date ||
    q.end_date ||
    q.period ||
    q.sequence ||
    q.matchup ||
    q.court_minutes ||
    q.player_ids?.length ||
    q.team_ids?.length ||
    q.opponent_ids?.length ||
    q.game_ids?.length ||
    q.split_by_player ||
    q.min_attempts ||
    q.limit ||
    (q.basis && q.basis !== "game") ||
    plan?.having.length ||
    plan?.within.length ||
    (plan && plan.measures.length !== 1) ||
    plan?.minimums.some((m) => m.by.join() !== who)
  )
    return;
  const floors = (plan?.minimums ?? []).map(
    (m) => amount(m.minimum) + " " + floorLabels[m.stat],
  );
  let venue = "",
    outcome = "";
  const constraints: string[] = [];
  for (const step of q.steps) {
    if ("wl" in step && !outcome) outcome = step.wl === "W" ? "wins" : "losses";
    else if ("venue" in step && !venue)
      venue = step.venue === "away" ? "road" : step.venue;
    else if (
      "stat" in step &&
      (!step.owner || step.owner === "subject") &&
      [
        "pts",
        "ast",
        "reb",
        "blk",
        "stl",
        "tov",
        "minutes",
        "fg3m",
        "fga",
        "fta",
        "oreb",
        "dreb",
      ].includes(step.stat)
    ) {
      const { min_value: low, max_value: high, strict_min, strict_max } = step;
      const stats = metricLabels[step.stat].toLowerCase();
      if (low != null && low === high && !strict_min && !strict_max)
        constraints.push("exactly " + low + " " + stats);
      else if (low != null && high == null)
        constraints.push(
          (strict_min ? "more than " : "at least ") + low + " " + stats,
        );
      else if (high != null && low == null)
        constraints.push(
          (strict_max ? "under " : "at most ") + high + " " + stats,
        );
      else return;
    } else return;
  }
  const filter =
    [venue, outcome || "games"].filter(Boolean).join(" ") +
    (constraints.length
      ? " with " + new Intl.ListFormat("en").format(constraints)
      : "");
  if (q.minimum > 1)
    floors.push(
      amount(q.minimum) + (q.steps.length ? " such games" : " games"),
    );
  const scope = [
    seasonSpan(q) + " " + q.season_type.toLowerCase(),
    floors.length ? "Minimum " + floors.join(" and ") + " per " + who : "",
    plan?.top
      ? (q.rank === "desc" ? "Top " : "Lowest ") + plan.top + " including ties"
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const lead = result.rows.find((r) => r.rank === 1);
  if (
    !lead ||
    (lead.tied ?? 0) > 1 ||
    lead.evidence?.uncertain_measures.length ||
    (result.complete === false &&
      (!lead.evidence?.position_complete || !lead.evidence?.ties_complete)) ||
    lead.evidence?.position_complete === false ||
    lead.evidence?.ties_complete === false ||
    lead.evidence?.membership_complete === false
  )
    return;
  const name = lead.player_name
    ? surname(lead.player_name)
    : lead.team_name
      ? "The " + lead.team_name
      : "";
  if (!name) return;
  const what = unit === "W–L" ? "win percentage" : unit;
  const natural = (
    { PPG: "points", APG: "assists", RPG: "rebounds" } as Record<string, string>
  )[what];
  const summary =
    name +
    (natural
      ? " averaged the " +
        (q.rank === "asc" ? "fewest " : "most ") +
        natural +
        " per game"
      : " had the " + (q.rank === "asc" ? "lowest " : "highest ") + what) +
    (q.steps.length ? " in " + filter : " among qualifying " + who + "s") +
    ".";
  return { summary, scope };
}
