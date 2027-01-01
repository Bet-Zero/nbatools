const day = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
export const shortDate = (s: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(Date.parse(s))
    ? day.format(new Date(s + "T12:00Z"))
    : s;
export function dateSpan(a?: string | null, b?: string | null) {
  if (a && b && a === b) return shortDate(a);
  if (!a) return b ? "through " + shortDate(b) : "";
  if (!b) return "from " + shortDate(a);
  const from = shortDate(a);
  return (
    (a.slice(0, 4) === b.slice(0, 4) ? from.replace(/, \d{4}$/, "") : from) +
    " – " +
    shortDate(b)
  );
}

export function seasonStart(season: string) {
  const year = Number(season.slice(0, 4));
  return /^(19|20)\d{2}-\d{2}$/.test(season) &&
    (year + 1) % 100 === Number(season.slice(5))
    ? year
    : undefined;
}

// Apply only to display text, never the request, provenance or ISO dates.
export function seasonDashes(text: string) {
  return text.replace(/\b(?:19|20)\d\d-\d\d\b(?!-)/g, (token) =>
    seasonStart(token) == null ? token : token.replace("-", "–"),
  );
}

type Seasons = { season: string; end_season?: string | null };
export function seasonSpan(q: Seasons) {
  const { season, end_season } = q;
  return seasonDashes(
    end_season && season !== end_season
      ? season + " through " + end_season
      : season,
  );
}

export function seasonLabel(q: Seasons & { season_type: string }) {
  return seasonSpan(q) + " " + q.season_type.toLowerCase();
}
// A range label can otherwise read as though its last season were
// complete. Only the data boundary is relevant, never the last result
// on the visible page or the latest appearance of the requested player.
export function rangeCutoff(
  q: Seasons & { end_date?: string | null },
  day?: string,
) {
  const end = q.end_season;
  if (
    !end ||
    end <= q.season ||
    !validDate(day) ||
    (q.end_date && q.end_date <= day)
  )
    return;
  const year = seasonStart(end);
  if (!year || day < year + "-07-01" || day >= year + 1 + "-07-01") return;
  return shortDate(day);
}

export function coveredSeason(
  q: Seasons & { season_type: string; end_date?: string | null },
  day?: string,
) {
  const cutoff = rangeCutoff(q, day);
  return seasonLabel(q) + (cutoff ? " · As of " + cutoff : "");
}

export function withinSeasons(stage: Seasons, value: unknown): value is string {
  return (
    typeof value === "string" &&
    seasonStart(value) != null &&
    value >= stage.season &&
    value <= (stage.end_season ?? stage.season)
  );
}

// The group, not a visible log page, identifies a single season.
// Dates can rule that key out, but can't establish it (2020 is one example).
export function groupSeason(
  scope: Seasons,
  key: unknown,
  first: unknown,
  last: unknown,
) {
  if (key == null)
    return !scope.end_season || scope.end_season === scope.season
      ? scope.season
      : undefined;
  if (
    !withinSeasons(scope, key) ||
    typeof first !== "string" ||
    typeof last !== "string" ||
    first > last
  )
    return;
  const year = seasonStart(key)!;
  if (
    [first, last].every(
      (d) =>
        /^\d{4}-\d{2}-\d{2}$/.test(d) &&
        Number(d.slice(0, 4)) >= year &&
        Number(d.slice(0, 4)) <= year + 1,
    )
  )
    return key;
}

export function validDate(v: unknown): v is string {
  return (
    typeof v === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(v) &&
    Number.isFinite(Date.parse(v)) &&
    new Date(v).toISOString().slice(0, 10) === v
  );
}
