import {
  metricLabels,
  type GameResult,
  type ResultRow,
} from "../../api/search";
import { amount, plural, individualEvent } from "../../lib/resultDisplay";
import { describeLine, attemptField, floorLabels } from "../../lib/statLines";
import { describeScope } from "../../lib/search";
import { timeLabel } from "../../lib/groupDisplay";
import { name, cardValue, type Column } from "./boardColumns";
import {
  clubName,
  dateCondition,
  dateSpan,
  gameScope,
  shootingPhrase,
  thresholdAction,
} from "./gameScope";
import { competition } from "./split";

import { observedSample, singleSample } from "./singleSample";

const playerTurnovers =
  "Team turnovers include only player credits across this sample.";
export function turnoverDefinition(note: string) {
  return (
    note === "NBA TeamGameLogs totals include team-only turnovers." ||
    note === playerTurnovers
  );
}
export function displayNote(note: string) {
  if (note === playerTurnovers)
    return "Only turnovers charged to individual players count.";
  if (note === "NBA TeamGameLogs totals include team-only turnovers.")
    return "Turnovers include those charged to the team as well as to individual players.";
  return note;
}
export function routineNote(n: string) {
  return (
    n === "Regular season by default." ||
    n === "Average interpreted as points per game." ||
    n === "Team minutes use five times the verified game duration." ||
    n ===
      "Player minutes use the NBA log clock where both team totals match the verified game duration." ||
    n ===
      "Historical player minutes use reported box precision unless a more precise clock is verified. Unverified rounded zeros cannot supply playing time." ||
    /^Default season: \d{4}-\d{2}\.$/.test(n) ||
    n === "Counting statistics per game and combined shooting percentages." ||
    n === "NBA TeamGameLogs totals include team-only turnovers."
  );
}

export const shot: Record<string, string> = {
  fg_pct: "from the field",
  fg3_pct: "from three",
  ft_pct: "from the line",
};
// Preserve each shot's own denominator. Partial or mixed bases use the
// ordinary labeled detail instead of borrowing from the leading measure.
export function shootingLine(row: ResultRow, readings: Column[]) {
  if (readings.length < 2) return;
  const pairs: string[] = [];
  for (const c of readings) {
    const pair = row.rate_inputs?.[c.key as keyof typeof row.rate_inputs];
    if (!c.fraction || !shot[c.metric] || !pair) return;
    const [made, attempts] = pair;
    if (
      made == null ||
      attempts == null ||
      !Number.isFinite(c.get(row)) ||
      !Number.isSafeInteger(made) ||
      !Number.isSafeInteger(attempts) ||
      attempts <= 0 ||
      made < 0 ||
      made > attempts
    )
      return;
    pairs.push(amount(made) + "/" + amount(attempts));
  }
  return pairs;
}

// A short remainder fits on one secondary line. Leave longer sets in
// the full stat line rather than creating a second headline.
export function supportingStats(row: ResultRow, remaining: Column[]) {
  if (!remaining.length || remaining.length > 2) return;
  return remaining.map((c) => {
    if (!Number.isFinite(c.get(row))) return c.title + " unavailable";
    const label = (c.fraction && shot[c.metric]) || c.title;
    return cardValue(row, c) + " " + label;
  });
}
const list = new Intl.ListFormat("en");
const start = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const boxAverages = new Set([
  "pts",
  "reb",
  "ast",
  "stl",
  "blk",
  "tov",
  "oreb",
  "dreb",
  "minutes",
  "pf",
]);

// A single appearance or an explicit total can be stated as box-score
// counts. Preserve the requested basis and unit in the hero.
export function boxCount(metric: string, value?: number | null) {
  if (value == null || value < 0 || !Number.isSafeInteger(value)) return;
  const shot = shootingPhrase(metric, amount(value), "total");
  if (shot) return shot;
  if (!boxAverages.has(metric)) return;
  const label = metricLabels[metric as keyof typeof metricLabels].toLowerCase();
  return {
    verb:
      metric === "pts"
        ? " scored "
        : metric === "blk"
          ? " blocked "
          : metric === "minutes"
            ? " played "
            : " had ",
    figure: plural(value, metric === "blk" ? "shot" : label.replace(/s$/, "")),
  };
}

// A volume line combines makes, attempts and (optionally) accuracy. Use the
// returned rate, not the ratio of the two rounded per-game figures. Never
// pair different shot types, per-game makes with total attempts, or a
// percentage with an unrelated pair of inputs.
export function shotVolume(row: ResultRow, columns: Column[]) {
  const make = columns.find((c) => /^(?:fg3?|ft)m$/.test(c.metric));
  if (!make) return;
  const kind = make.metric.slice(0, -1);
  const attempt = columns.find((c) => c.metric === kind + "a");
  const rate = columns.find((c) => c.fraction && c.key === kind + "_pct");
  if (!attempt || columns.length !== (rate ? 3 : 2)) return;
  const average = make.key.startsWith("avg_");
  const prefix = average ? "avg_" : "total_";
  if (!make.key.startsWith(prefix) || !attempt.key.startsWith(prefix)) return;
  const n = row.sample.performances;
  const made = make.get(row),
    taken = attempt.get(row);
  if (
    made == null ||
    taken == null ||
    !Number.isFinite(made) ||
    !Number.isFinite(taken) ||
    taken <= 0 ||
    made < 0 ||
    made > taken ||
    !Number.isSafeInteger(n) ||
    n < 1
  )
    return null;
  const single = !average || n === 1;
  if (single && (!Number.isSafeInteger(made) || !Number.isSafeInteger(taken)))
    return null;
  let overall;
  if (rate) {
    const [hits, shots] =
      row.rate_inputs?.[rate.key as keyof typeof row.rate_inputs] ?? [];
    const divisor = average ? n : 1;
    if (
      hits == null ||
      shots == null ||
      !Number.isSafeInteger(hits) ||
      !Number.isSafeInteger(shots) ||
      shots <= 0 ||
      hits < 0 ||
      hits > shots ||
      hits / divisor !== made ||
      shots / divisor !== taken ||
      rate.get(row) !== hits / shots
    )
      return null;
    if (!single)
      overall = "Total made · " + amount(hits) + " of " + amount(shots);
  }
  const noun = shootingPhrase(make.metric, cardValue(row, make), "total")!;
  const figure = single
    ? amount(made) +
      " of " +
      plural(
        taken,
        metricLabels[attempt.metric as keyof typeof metricLabels]
          .toLowerCase()
          .replace(/s$/, ""),
      )
    : noun.figure + " on " + cardValue(row, attempt) + " attempts";
  return {
    verb: single ? "made" : "averaged",
    figure: figure + (rate ? " (" + cardValue(row, rate) + ")" : ""),
    overall,
  };
}

// Speak the featured measures together only when they have compatible units.
// A shooting percentage is pooled across the sample, never averaged per game.
export function linePhrase(row: ResultRow, columns: Column[]) {
  if (columns.length < 2 || columns.some((c) => !Number.isFinite(c.get(row))))
    return;
  const volume = shotVolume(row, columns);
  if (volume !== undefined) return volume ?? undefined;
  const countable = (c: Column) =>
    boxAverages.has(c.metric) || /^(?:fg3?|ft)[ma]$/.test(c.metric);
  const labelFor = (c: Column) =>
    metricLabels[c.metric as keyof typeof metricLabels]
      .toLowerCase()
      .replace(/ made$/, "");
  const averages = columns.filter(
    (c) => c.key.startsWith("avg_") && countable(c),
  );
  const rates = columns.filter((c) => c.fraction && shot[c.metric]);
  if (columns.every((c) => c.key.startsWith("total_") && countable(c))) {
    return {
      verb: "totaled",
      figure: list.format(
        columns.map((c) => {
          const label = labelFor(c);
          return (
            cardValue(row, c) +
            " " +
            (c.get(row) === 1 ? label.replace(/s$/, "") : label)
          );
        }),
      ),
    };
  }
  if (averages.length + rates.length !== columns.length) return;
  const shooting = list.format(
    rates.map((c) => cardValue(row, c) + " " + shot[c.metric]),
  );
  if (!averages.length) return { verb: "shot", figure: shooting };
  const single =
    row.sample.performances === 1 &&
    averages.every((c) => boxCount(c.metric, c.get(row)));
  const counting = list.format(
    averages.map((c) => {
      const label = labelFor(c);
      return single
        ? plural(c.get(row)!, label.replace(/s$/, ""))
        : cardValue(row, c) + " " + label;
    }),
  );
  const verb = single ? "had" : "averaged";
  if (rates[0] === columns[0])
    return { verb: "shot", figure: shooting + " and " + verb + " " + counting };
  return {
    verb,
    figure: counting + (shooting ? " while shooting " + shooting : ""),
  };
}

// The same scope travels with the hero, even when a style shortens the prose.
// The visible log is deliberately not an input to the answer.
export function lineStory(result: GameResult, columns: Column[]) {
  const observed = observedSample(result);
  if (!observed && !singleSample(result)) return;
  const { request: q } = result;
  const row = result.rows[0],
    s = row.sample,
    n = s.performances;
  const team = q.subject === "team";
  const scope = gameScope(result);
  const gameList = q.calculation === "games";
  const multi = columns.length > 1;
  const c = columns[0];
  const who = name(row);
  const number = cardValue(row, c);
  // The engine mirrors a line's first field in the base calculation.
  // A leading Games column must not turn the remaining measures into a count.
  const counting = q.analysis ? c.key === "games" : q.calculation === "count";
  const common = gameList || multi || counting || q.calculation === "record";
  const unknown = c.get(row) == null && !gameList;
  const made = shot[c.metric] && c.fraction;
  const shooting = shootingPhrase(
    c.metric,
    number,
    c.fraction
      ? "rate"
      : c.key.startsWith("total_") || (!q.analysis && q.calculation === "total")
        ? "total"
        : "average",
  );
  const code = attemptField(q.metric);
  const dated =
    scope?.queryDates &&
    (!q.end_season || q.end_season === q.season) &&
    !scope.career &&
    !q.period
      ? dateCondition(q)
      : "";
  const extra = [
    dated ? competition(q) : scope?.queryDates,
    q.game_ids?.length ? plural(q.game_ids.length, "selected game") : "",
    q.minimum > 1 && "Minimum " + plural(q.minimum, "game"),
    q.min_attempts &&
      "Minimum " +
        amount(q.min_attempts) +
        " total " +
        (code ? floorLabels[code] : "attempts"),
    q.analysis && describeLine(q.analysis, false),
  ]
    .filter(Boolean)
    .join(" · ");
  const basis = row.rate_inputs?.[c.key as keyof typeof row.rate_inputs] ?? [
    s.numerator,
    s.denominator,
  ];
  const shots =
    made && basis[0] != null && basis[1] != null
      ? amount(basis[0]) + " of " + amount(basis[1])
      : "";
  const record =
    s.wins != null && s.losses != null && s.wins + s.losses === n
      ? amount(s.wins) + "–" + amount(s.losses)
      : "";
  let lead = "",
    value = "",
    end = "";
  const simple = scope && scope.before;
  const subject = start(scope?.who ?? (team ? clubName(who) : who));
  const label = (text: string) =>
    observed ? text.replace(/^(\d+) /, "$1 confirmed ") : text;
  const games = label(scope?.games ?? plural(n, "qualifying game"));
  // A fixed save or link has the resolved range, even when the original
  // English coverage note isn't present. Never imply a player's debut.
  const range =
    scope && q.end_season && q.end_season !== q.season
      ? q.season.replace("-", "–") +
        " through " +
        q.end_season.replace("-", "–")
      : "";
  const period = range
    ? "in the " + q.season_type.toLowerCase()
    : dated || (scope?.when ?? "");
  const time = period ? " " + period + "." : ".";
  const seasonGames = plural(
    n,
    q.season_type === "Playoffs" ? "playoff game" : "regular-season game",
  );
  const rangeMatchup =
    range &&
    scope?.opponent &&
    !q.steps.length &&
    !q.team_ids?.length &&
    !observed &&
    !q.period
      ? " in " + seasonGames + " " + scope.matchup + "."
      : "";
  const within = rangeMatchup || " in " + games + time;
  // Be especially clear when the sample reaches the database boundary.
  // Do not imply the first recorded box is the start of a playing career.
  const boundary =
    (scope?.career || range) &&
    (!s.start_date ||
      s.start_date < `${Number(q.season.slice(0, 4)) + 1}-07-01`);
  let facet = scope?.career
    ? [
        boundary ? "Data since " + q.season.replace("-", "–") : "Career search",
        scope.tag,
      ]
        .filter(Boolean)
        .join(" · ")
    : scope?.tag;
  const years = dateSpan(s.start_date, s.end_date);
  const shorterRun =
    range &&
    q.end_season &&
    ((s.start_date &&
      s.start_date.slice(0, 4) > String(Number(q.season.slice(0, 4)) + 1)) ||
      (s.end_date && s.end_date.slice(0, 4) < q.end_season.slice(0, 4)));
  const sampleSpan =
    (shorterRun || scope?.career) &&
    s.start_date &&
    s.end_date &&
    s.start_date <= s.end_date
      ? s.start_date.slice(0, 7) === s.end_date.slice(0, 7)
        ? years
        : timeLabel("month", s.start_date.slice(0, 7)) +
          " to " +
          timeLabel("month", s.end_date.slice(0, 7))
      : "";
  const teams = row.team_abbrs ?? [];
  let spokenRange = false;
  const recorded = teams.length > 1 ? " for " + list.format(teams) : "";
  if (
    !team &&
    multi &&
    !gameList &&
    !range &&
    teams.length === 1 &&
    !q.team_ids?.length &&
    !scope?.matchup &&
    !scope?.limit
  )
    facet = [teams[0], facet].filter(Boolean).join(" · ");
  // A full calendar month is a useful label on its own. Keep partial
  // ranges explicit in the description, even if all games fell in one month.
  if (dated.startsWith("during ") && q.start_date && !scope?.limit) {
    facet = [facet, timeLabel("month", q.start_date.slice(0, 7))]
      .filter(Boolean)
      .join(" · ");
  }
  const playerTeam =
    subject +
    (subject.endsWith("s") ? "’ " : "’s ") +
    (teams.length > 1 ? "teams" : "team");
  const event = individualEvent(result, row);
  const won =
    !multi &&
    c.metric === "win_pct" &&
    c.fraction &&
    q.calculation !== "record" &&
    basis[0] === s.wins &&
    basis[1] === n &&
    s.wins != null &&
    Number.isInteger(s.wins) &&
    s.wins >= 0 &&
    s.wins <= n &&
    c.get(row) === s.wins / n;
  const frequency = event?.rate ? event.count : won ? s.wins : undefined;
  const outcome = q.steps.some((step) => "wl" in step);
  const line = !observed && !gameList && linePhrase(row, columns);
  // A mix of totals and averages may refer to the same stat twice. In a
  // complete last-N sample, the record adds context without conflating them.
  const recentLine =
    multi &&
    !line &&
    !unknown &&
    record &&
    scope?.limit === n &&
    q.steps.length === 1 &&
    !q.analysis?.measures.some(
      (k) => k === "wins" || k === "losses" || k === "win_pct",
    );
  const performance =
    !observed &&
    n === 1 &&
    (q.analysis ? c.key.startsWith("avg_") : q.calculation === "average")
      ? boxCount(c.metric, c.get(row))
      : undefined;
  if (gameList || recentLine) {
    if (
      gameList &&
      outcome &&
      c.key === "avg_pts" &&
      Number.isFinite(c.get(row))
    ) {
      // A 5–0 record tells a fan nothing about the last five wins.
      const scored = n === 1 && Number.isInteger(c.get(row));
      lead = subject + (scored ? " scored " : " averaged ");
      value = scored ? plural(c.get(row)!, "point") : number + " points";
      end = within;
    } else if (record && !outcome) {
      const club =
        !team &&
        teams.length === 1 &&
        !q.team_ids?.length &&
        !scope?.matchup &&
        q.steps.length === 1 &&
        scope?.limit === n
          ? teams[0]
          : undefined;
      lead = (club ?? (team ? subject : playerTeam)) + " went ";
      value = record;
      end = club
        ? " in " +
          subject +
          (subject.endsWith("s") ? "’" : "’s") +
          " last " +
          plural(n, "game") +
          time
        : within;
    } else {
      lead = subject + " played ";
      value = games;
      end = time;
    }
  } else if (unknown) {
    const none = basis[1] === 0;
    lead =
      subject + (none ? " had no attempts" : " has no verified " + c.title);
    end = within;
  } else if (frequency != null) {
    if (event) facet = [start(event.name), facet].filter(Boolean).join(" · ");
    lead = event
      ? subject + " recorded a " + event.name + " in "
      : (team ? subject : playerTeam) + " won ";
    value = amount(frequency) + " of " + games;
    end = time;
  } else if (event) {
    lead = subject + " recorded ";
    value = plural(event.count, event.name);
    end = within;
  } else if (counting) {
    const stats = q.steps.filter((step) => "stat" in step);
    // When the window comes first, leadIn already describes its full
    // scope. Only voice filters that apply to the selected games.
    const withinWindow =
      !!scope?.leadIn &&
      !scope.matchup &&
      !q.period &&
      q.steps.length === stats.length + 1 &&
      "last" in q.steps[0];
    if (
      simple &&
      stats.length &&
      !simple.details.length &&
      (!scope.limit || withinWindow) &&
      stats.every((t) => !t.owner || t.owner === "subject")
    ) {
      lead = subject + " " + list.format(stats.map(thresholdAction)) + " in ";
      const includeSeason = range && !observed && simple.noun === "games";
      spokenRange = !!includeSeason && !scope.career && !shorterRun;
      value = includeSeason
        ? seasonGames
        : amount(n) +
          (observed ? " confirmed " : " ") +
          (n === 1
            ? simple.noun
                .replace(/losses$/, "loss")
                .replace(/(win|game)s$/, "$1")
            : simple.noun);
      end =
        (scope.matchup ? " " + scope.matchup : "") +
        (spokenRange ? " from " + range + "." : includeSeason ? "." : time);
    } else {
      lead = subject + (team ? " played " : " appeared in ");
      value = games;
      end = time;
    }
  } else if (q.calculation === "record" && !q.analysis) {
    lead = (team ? subject : playerTeam) + " went ";
    value = number;
    end = within;
  } else if (performance && !line) {
    lead = subject + performance.verb;
    value = performance.figure;
    end = within;
  } else if (
    line ||
    (multi && !observed && c.key === "avg_pts" && Number.isFinite(c.get(row)))
  ) {
    lead = subject + " " + (line ? line.verb : "averaged") + " ";
    value = line ? line.figure : number + " points";
    end =
      rangeMatchup ||
      " in " +
        games +
        (!team && !range && !q.team_ids?.length && !scope?.matchup
          ? recorded
          : "") +
        time;
  } else if (multi) {
    if (range && scope?.opponent && !q.steps.length && !q.team_ids?.length) {
      lead = who + " faced " + clubName(scope.opponent) + " in ";
      value = plural(
        n,
        q.season_type === "Playoffs" ? "playoff game" : "regular-season game",
      );
      end = ".";
    } else {
      // The line already carries the requested measures. State what
      // connects the games, without reading every number back to the fan.
      lead =
        subject +
        (scope?.limit && !scope.filtered && n === scope.limit
          ? " played "
          : " played in ");
      value = games;
      end =
        (!team && !range && !q.team_ids?.length && !scope?.matchup
          ? recorded
          : "") + time;
    }
  } else if (shooting) {
    lead = subject + shooting.verb;
    value = shooting.figure;
    end = within;
  } else if (made) {
    lead = subject + " shot ";
    value = number;
    end = " " + shot[c.metric] + within;
  } else if (
    !common &&
    (q.calculation === "average" || c.key.startsWith("avg_"))
  ) {
    lead = subject + " averaged ";
    const stat = metricLabels[c.metric as keyof typeof metricLabels];
    value =
      number +
      " " +
      (stat && !stat.includes("%") ? stat.toLowerCase() : c.title);
    end = within;
  } else if (
    c.key.startsWith("total_") ||
    (!q.analysis && q.calculation === "total")
  ) {
    lead = subject + " totaled ";
    value =
      number +
      " " +
      (metricLabels[c.metric as keyof typeof metricLabels]?.toLowerCase() ??
        c.title);
    end = within;
  } else {
    lead = subject + " posted ";
    value = number + " " + c.title;
    end = within;
  }
  const span =
    range || scope?.career
      ? q.season_type
      : dated
        ? start(dated.replace(/^(during|on) /, ""))
        : competition(q);
  const selection = start(
    scope?.contextGames
      ? label(scope.contextGames)
      : games.replace(/^(his|their) last /, "Last "),
  );
  // In a direct count the number of qualifying games is already the
  // headline. Keep any condition that isn't fully captured by its tag.
  const countShown =
    counting &&
    !observed &&
    !q.analysis &&
    scope &&
    !scope.limit &&
    !scope.matchup &&
    !q.period &&
    !event &&
    !simple?.details.length &&
    q.steps.every((step) => "stat" in step || "wl" in step || "venue" in step);
  const context = [
    frequency != null
      ? amount(frequency) + " of " + selection.replace(/^Last /, "the last ")
      : !countShown && selection !== facet && selection,
    gameList && !outcome && record && record + " record",
    scope && (dated.startsWith("during ") && !scope.limit ? "" : span),
    !range && !scope?.career && recorded.trim(),
  ]
    .filter(Boolean)
    .join(" · ");
  const fallback = !scope
    ? describeScope(q, result.identities, true, false)
    : "";
  return {
    lead: scope?.leadIn
      ? scope.leadIn +
        (team
          ? lead.replace(/^The /, "the ")
          : lead.replace(subject, () => subject.replaceAll(" ", "\u00a0")))
      : lead,
    observed,
    value,
    end,
    condition: facet,
    focus: scope?.career || event ? undefined : scope?.focus,
    coverage: (exactDates: boolean, classic: boolean) =>
      range || scope?.career
        ? [
            recorded &&
              "For " +
                (teams.length === 2 ? list.format(teams) : teams.join(", ")),
            !exactDates && sampleSpan,
            !scope?.career &&
              !(classic && spokenRange) &&
              (sampleSpan ? "Searched " + range : range),
            boundary &&
              (scope?.career || shorterRun || !s.start_date) &&
              "Earlier games excluded",
          ]
            .filter(Boolean)
            .join(" · ")
        : "",
    frequency: frequency == null ? undefined : won ? "win rate" : "of games",
    shots,
    overall: line && "overall" in line ? line.overall : undefined,
    record,
    years,
    extra: scope ? extra : "",
    fallback,
    context,
    career: scope?.career,
  };
}

// Keep franchise transitions visible when they can affect this sample.
// The full coverage notes remain in What counted for every result.
export function outsideFranchiseEra(note: string, start?: string | null) {
  const last = /^The .+ franchise played in .+ through (\d{4})[–-]\d\d\.$/.exec(
    note,
  );
  return !!(last && start && Number(start.slice(0, 4)) > Number(last[1]) + 1);
}
