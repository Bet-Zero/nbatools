import { uniform } from "./uniform";
import { exportArt as authorizedImage } from "../../lib/artwork";
import { groupSeason, withinSeasons, validDate } from "../../lib/displayDates";
import type { GameStage, StudyRow } from "../../api/study";
import type { SampleClub } from "../../api/search";
import type { Subject } from "../../lib/artwork";
import {
  matchesClub,
  reviewedClub,
  seasonStart,
  sampleClubs,
} from "../../lib/artworkEras";
import type { GameRequest, ResultRow } from "../../api/search";
export function sampleTeam(
  rows: { row: { team_abbrs?: string[] | null; team_id?: number | null } }[],
) {
  const code = rows[0]?.row.team_abbrs?.[0];
  return code &&
    rows.every(
      ({ row }) =>
        sampleClubs(row).length === 1 &&
        row.team_abbrs?.[0] === code &&
        (row.team_id == null || matchesClub(row.team_id, code)),
    )
    ? code
    : undefined;
}

type Scope = Pick<GameRequest, "season" | "end_season" | "team_ids">;
function observed(
  club: SampleClub | null,
  scope: Scope | undefined,
  person: Subject["person"],
  id: unknown,
  label: unknown,
  key: unknown,
  first?: unknown,
  last?: unknown,
): Subject {
  if (
    !club ||
    !matchesClub(club.team_id, club.team_abbr) ||
    (id != null && id !== club.team_id) ||
    (label != null && label !== club.team_abbr) ||
    !seasonStart(club.first_season) ||
    !seasonStart(club.last_season) ||
    club.first_season > club.last_season ||
    // Dates may contradict a supplied club span but never create one.
    (first != null && last != null && String(first) > String(last)) ||
    [first, last].some(
      (date) =>
        date != null &&
        (!validDate(date) ||
          Number(date.slice(0, 4)) < seasonStart(club.first_season)! ||
          Number(date.slice(0, 4)) > seasonStart(club.last_season)! + 1),
    ) ||
    (key != null && (key !== club.first_season || key !== club.last_season)) ||
    (scope &&
      (!withinSeasons(scope, club.first_season) ||
        !withinSeasons(scope, club.last_season) ||
        (scope.team_ids?.length && !scope.team_ids.includes(club.team_id))))
  )
    return { person };
  return {
    person,
    team: club.team_abbr,
    teamId: club.team_id,
    season: club.last_season,
    ...(club.first_season !== club.last_season && { since: club.first_season }),
  };
}

// A single portrait spanning several samples requires agreement across
// every represented row. Never borrow a donor or permission from row 1.
export function sharedArt(rows: readonly { art: Subject }[]): Subject {
  const first = rows[0]?.art;
  if (!first || !rows.every((x) => x.art.person === first.person)) return {};
  if (
    !first.team ||
    !rows.every(
      (x) => x.art.team === first.team && x.art.teamId === first.teamId,
    )
  )
    return { person: first.person };
  if (rows.some((x) => !x.art.season))
    return { person: first.person, team: first.team, teamId: first.teamId };
  const seasons = rows
    .flatMap(({ art }) => [art.since ?? art.season!, art.season!])
    .sort();
  const season = seasons.at(-1),
    since = seasons[0];
  return { ...first, season, ...(since !== season && { since }) };
}

// A page can disprove a common identity, but cannot establish one. Require
// the proof for the whole selection, the requested ID and agreement on
// every visible row. A player with one club on page one may have traded.
export function groupArt(
  proof: import("../../api/search").GroupClub | undefined,
  scope: Scope | undefined,
  subject: "team" | "player",
  id: number,
  rows: readonly import("./answer").Sample[],
) {
  if (
    !scope ||
    !proof ||
    proof.subject !== subject ||
    proof.id !== id ||
    !rows.length
  )
    return;
  const art = observed(
    proof,
    scope,
    subject === "player" ? id : undefined,
    subject === "team" ? id : undefined,
    undefined,
    undefined,
  );
  if (
    !art.team ||
    rows.some(
      (x) =>
        !x.row.club ||
        x.id !== id ||
        (x.art.person ?? undefined) !== art.person ||
        x.art.team !== art.team ||
        x.art.teamId !== art.teamId ||
        !x.art.season ||
        (x.art.since ?? x.art.season) < proof.first_season ||
        x.art.season > proof.last_season,
    )
  )
    return;
  return art;
}

export function rowArt(r: ResultRow, q: GameRequest): Subject {
  const team = sampleTeam([{ row: r }]);
  if (r.club !== undefined) {
    if ((r.team_abbrs?.length && !team) || (r.sample?.teams ?? 1) !== 1)
      return { person: r.player_id };
    return observed(
      r.club,
      q,
      r.player_id,
      r.team_id,
      team,
      r.group?.season,
      r.sample?.start_date,
      r.sample?.end_date,
    );
  }
  return {
    season: groupSeason(
      q,
      r.group?.season,
      r.sample?.start_date,
      r.sample?.end_date,
    ),
    team,
    teamId:
      team || (q.subject === "team" && !r.team_abbrs?.length)
        ? r.team_id
        : undefined,
    person: r.player_id,
  };
}
const number = (v: unknown) => (typeof v === "number" ? v : undefined);

// The opponent never supplies a scorer's uniform. A linked summary
// can, however, group opposing box scores by the defending club.
export function seriesArt(
  row: StudyRow,
  scope: GameStage,
  axis: "opponent" | "team",
): Subject {
  const id = number(row.keys[axis]);
  if (!id || !row.labels[axis] || (axis === "opponent" && row.club)) return {};
  return observed(
    (axis === "team" ? row.club : row.opponent_club) ?? null,
    scope,
    undefined,
    id,
    row.labels[axis],
    row.keys.season,
  );
}

// A study drill is a page of evidence, never a source of aggregate
// identity. A single team filter applies to every selected appearance.
// An opponent, a multi-team request or a partial log cannot bind a player.
export function studyArt(
  row: StudyRow,
  stage?: GameStage | import("../../api/study").RatingStage,
  games: unknown = row.values?.games,
): Subject {
  const season =
    stage &&
    groupSeason(
      stage,
      row.keys?.season,
      row.values?.first_date,
      row.values?.last_date,
    );
  const person = number(row.keys?.player);
  const neutral = { person, season };
  const key = number(row.keys?.team),
    context = number(row.context?.team_id);
  const ids = stage?.kind === "games" ? stage.team_ids : undefined;
  const supplied = key ?? context;
  const label = row.labels.team,
    abbr = row.context?.team_abbr;
  if (
    (key != null && context != null && key !== context) ||
    (supplied != null && ids?.length && !ids.includes(supplied)) ||
    (label != null && abbr != null && label !== abbr)
  )
    return neutral;
  if (row.club !== undefined)
    return observed(
      row.club,
      stage,
      person,
      supplied,
      abbr ?? label,
      row.keys.season,
      row.values?.first_date,
      row.values?.last_date,
    );
  if (stage?.kind === "ratings") return neutral;
  const bound =
    person &&
    season &&
    ids?.length === 1 &&
    stage?.subject !== "team" &&
    (!stage?.basis || stage.basis === "game") &&
    row.evidence?.membership_complete &&
    row.evidence.eligibility_complete &&
    typeof games === "number" &&
    Number.isSafeInteger(games) &&
    games > 0
      ? ids[0]
      : undefined;
  const teamId = supplied ?? bound;
  const candidate =
    abbr ??
    label ??
    (bound && season ? reviewedClub(bound, season) : undefined);
  const team =
    typeof candidate === "string" && teamId && matchesClub(teamId, candidate)
      ? candidate
      : undefined;
  return { ...neutral, team, teamId: team || !person ? teamId : undefined };
}

// The fallback has no third-party assets. Never copy a substituted URI.
export function exportArt(img: HTMLImageElement) {
  if (img.dataset.localArt) return authorizedImage(img);
  if (!img.dataset.initials) return;
  const safe = exportUniform(img);
  if (
    img.getAttribute("src") === safe &&
    (!img.currentSrc || img.currentSrc === safe)
  )
    return safe;
}

export function exportUniform(img: HTMLImageElement) {
  if (!img.dataset.initials) return;
  return uniform(
    img.dataset.team,
    img.dataset.initials,
    img.dataset.alternate === "true",
  );
}
