import { sampleUnit } from "./split";
import { gameValue } from "../../lib/gameOrder";
import { sourceCutoff } from "../../lib/studyGames";
import { inGroup, meetsThreshold } from "./appearance";
import { withinSeasons, validDate } from "../../lib/displayDates";
import { artSeason } from "../../lib/artwork";
import { sameFields } from "../../api/sameFields";
import type {
  StudyRow,
  StudyResult,
  GameStage,
  SummaryStage,
  Support,
} from "../../api/study";
import catalog from "../../api/statLines.json";
import { completePopulation } from "../../lib/collection";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import {
  amount,
  basketballNumber,
  distinctLabels,
  plural,
} from "../../lib/resultDisplay";
import type { Facts, Sample } from "./answer";
import type { Measure, Reading } from "./answerMeasures";
import { shot, verifiedShots } from "./linePhrase";
import { scopeParts } from "./answerScope";

// A ratio of summed makes to summed attempts is the same shooting
// percentage, even when a reduction has lost the original column IDs.
// Require a partition of one team's games. An average of rates or a sum
// of games across the whole league cannot use this denominator.
function openPage(r: StudyResult, stage: string) {
  if (r.drill == null)
    return (
      !r.support && !r.offset && !r.has_more && r.rows.length === r.group_count
    );
  const data = r.support;
  if (!data || data.scope || r.rows.length !== 1 || !data.records.length)
    return false;
  const end = r.offset + data.records.length;
  return (
    r.offset >= 0 &&
    end <= data.count &&
    r.has_more === end < data.count &&
    data.links.every((x) => x.stage === stage)
  );
}

function partition(r: StudyResult) {
  const [s, t] = r.request.stages;
  if (
    r.request.stages.length !== 2 ||
    t?.kind !== "summary" ||
    s?.kind !== "games" ||
    s.subject !== "team" ||
    r.view !== t.name ||
    t.source !== s.name ||
    s.name === t.name ||
    !r.generation ||
    !r.complete ||
    !r.membership_complete ||
    !completePopulation(r) ||
    !r.group_count ||
    !openPage(r, s.name) ||
    r.stages.length !== 2 ||
    s.compute?.length ||
    s.rank ||
    t.rank ||
    s.having?.length ||
    t.having?.length ||
    s.member ||
    s.boundary ||
    s.shots ||
    s.grid ||
    s.period ||
    s.window ||
    s.opposed ||
    s.game_ids?.length ||
    s.player_ids?.length ||
    s.steps?.some(
      (step) =>
        !(
          "wl" in step ||
          "venue" in step ||
          ("stat" in step && (!step.owner || step.owner === "subject"))
        ),
    ) ||
    s.minimums?.length ||
    s.subtotals?.length ||
    s.bands?.length ||
    (s.basis && s.basis !== "game") ||
    t.count_empty ||
    t.metrics.length !== 3 ||
    t.compute?.length !== 1 ||
    t.by.length > 1 ||
    s.measures.length !== 2
  )
    return;
  const group = t.by[0];
  const by = s.by?.length ? s.by : ["team"];
  if (
    (group && (!["venue", "outcome"].includes(group) || !by.includes(group))) ||
    by.some(
      (k) =>
        ![
          "team",
          "opponent",
          "season",
          "game",
          "venue",
          "outcome",
          "month",
        ].includes(k),
    ) ||
    r.stages.some(
      (m, i) =>
        m.name !== (i ? t : s).name ||
        m.kind !== (i ? t : s).kind ||
        !m.complete ||
        !m.membership_complete ||
        m.rank_complete === false ||
        m.additional_possible_groups ||
        !sameFields(m.keys, i ? t.by : by) ||
        !sameFields(m.parents, i ? [s.name] : []) ||
        Object.values(m.excluded).some(Boolean),
    ) ||
    r.stages[1].groups !== r.group_count ||
    r.stages[0].groups < r.group_count
  )
    return;
  const clubs = [...(s.team_ids ?? []), ...(s.opponent_ids ?? [])];
  if (clubs.length !== 1) return;
  const opposing = !!s.opponent_ids?.length;
  const [team] = clubs;
  const code = studyTeam(team, s);
  if (!code || code.includes("/")) return;
  const club = teamSubject(team, code, s);
  return { source: s, summary: t, group, team, code, club, opposing };
}

function shootingRate(r: StudyResult, s: GameStage, t: SummaryStage) {
  const calc = t.compute![0];
  if (
    calc.op !== "ratio" ||
    calc.args?.length !== 2 ||
    calc.tests?.length ||
    t.metrics.some((m) => m.op !== "sum" || m.weight != null) ||
    new Set([calc, ...t.metrics].map((m) => m.id)).size !== 4
  )
    return;
  const [made, taken] = calc.args.map((k) => t.metrics.find((m) => m.id === k));
  const games = t.metrics.find((m) => m.column === "games")?.id;
  if (
    !games ||
    r.columns[games]?.unit !== "games" ||
    !made ||
    !taken ||
    !made.column ||
    !taken.column ||
    !s.measures.includes(made.column) ||
    !s.measures.includes(taken.column)
  )
    return;
  const metric = (["fg_pct", "fg3_pct", "ft_pct"] as const).find((k) => {
    const [m, a] = catalog[k].inputs;
    return made.column === "total_" + m && taken.column === "total_" + a;
  });
  if (!metric) return;
  const key = calc.id;
  const [m, a] = catalog[metric].inputs.map((x) => x.toUpperCase());
  const column = r.columns[key];
  if (
    column?.denominator !== taken.id ||
    column.unit !== m + "/" + a ||
    r.columns[made.id]?.unit !== m ||
    r.columns[taken.id]?.unit !== a ||
    Object.keys(r.columns).length !== 4
  )
    return;
  return { games, key, made, taken, metric, m, a };
}

type Partition = NonNullable<ReturnType<typeof partition>>;
type Rate = NonNullable<ReturnType<typeof shootingRate>>;

// A record's shooter, opponent, season, game conditions and rate must
// agree before its percentages can inherit the summary's interpretation.
function checkedGame(
  { source: s, team, opposing }: Partition,
  row: StudyRow,
  fields: string[],
  entry: Support,
  cutoff: string,
) {
  const g = entry.game;
  if (
    entry.stage !== s.name ||
    entry.action ||
    entry.rating ||
    entry.links?.length ||
    !g?.game_id ||
    g.player_id != null ||
    g.team_id === g.opponent_team_id ||
    (opposing ? g.opponent_team_id : g.team_id) !== team ||
    !validDate(g.game_date) ||
    g.game_date > cutoff ||
    !inGroup(g, null, row.keys) ||
    !withinSeasons(s, g.stats?.season) ||
    (s.start_date && g.game_date < s.start_date) ||
    (s.end_date && g.game_date > s.end_date) ||
    s.steps?.some(
      (step) =>
        ("wl" in step && step.wl !== g.wl) ||
        ("venue" in step && step.venue !== g.venue) ||
        ("stat" in step && !meetsThreshold(gameValue(g, step.stat), step)),
    )
  )
    return;
  const season = { season_type: s.season_type, season: g.stats.season };
  if (
    !g.team_abbr ||
    !g.opponent_team_abbr ||
    studyTeam(g.team_id, season) !== g.team_abbr ||
    studyTeam(g.opponent_team_id, season) !== g.opponent_team_abbr
  )
    return;
  const [metric, m, a] = fields;
  const made = g.stats[m],
    attempts = g.stats[a],
    fraction = gameValue(g, metric);
  if (
    typeof made !== "number" ||
    typeof attempts !== "number" ||
    (!(made === 0 && attempts === 0 && fraction === null) &&
      !(
        typeof fraction === "number" &&
        verifiedShots([made, attempts], fraction)
      ))
  )
    return;
  return { id: g.game_id, made, attempts };
}

function axis({ group, opposing, code }: Partition) {
  const labels = new Map<StudyRow, string>();
  const order = new Map<StudyRow, number>();
  const seen = new Set<number>();
  // Venue and outcome refer to the shooting side. Express the axis in
  // the named club's frame on every surface, leaving source keys intact.
  const sides =
    group === "venue"
      ? opposing
        ? ["away", "home", "neutral"]
        : ["home", "away", "neutral"]
      : group === "outcome"
        ? opposing
          ? ["L", "W"]
          : ["W", "L"]
        : [""];
  const names =
    group === "venue"
      ? [code + " home", code + " road", "Neutral"]
      : group === "outcome"
        ? [code + " wins", code + " losses"]
        : ["All games"];
  const ordinal = ({ row }: Sample) => ("keys" in row ? order.get(row)! : -1);
  function assign(row: StudyRow) {
    const i = sides.indexOf(group ? String(row.keys[group]) : "");
    if (i < 0 || seen.has(i)) return false;
    labels.set(row, names[i]);
    seen.add(i);
    order.set(row, i);
    return true;
  }
  return { labels, ordinal, assign };
}

function sampleReadings(r: StudyResult, p: Partition, rate: Rate) {
  const { games, key, made, taken, metric, m, a } = rate;
  const values = new Map<StudyRow, Reading>();
  const { labels, ordinal, assign } = axis(p);
  for (const row of r.rows) {
    const e = row.evidence;
    const n = row.values[games];
    const v = row.values[key];
    const pair = [row.values[made.id], row.values[taken.id]];
    if (
      !assign(row) ||
      Object.keys(row.keys).length !== p.summary.by.length ||
      Object.keys(row.context).length ||
      row.missing.length ||
      row.rank != null ||
      !e?.membership_complete ||
      !e.eligibility_complete ||
      e.uncertain_measures.length ||
      e.outcomes?.length ||
      Object.keys(e.value_ranges).length ||
      Object.keys(e.rate_ranges ?? {}).length ||
      Object.keys(row.rate_inputs).length ||
      typeof n !== "number" ||
      !Number.isSafeInteger(n) ||
      n < 1 ||
      !pair.every((x): x is number => typeof x === "number") ||
      (!(v === null && pair[0] === 0 && pair[1] === 0) &&
        !(typeof v === "number" && verifiedShots(pair, v)))
    )
      return;
    values.set(row, {
      raw: v,
      inputs: pair,
      uncertain: false,
      text: v == null ? "—" : basketballNumber(v, true),
      noAttempts: v == null ? "No attempts" : undefined,
    });
  }
  const extra = distinctLabels(
    [...values.values()].map((v) => v.raw),
    true,
  );
  for (const v of values.values())
    if (v.raw != null) v.text = extra.get(v.raw) ?? v.text;
  const { label, unit, precision } = catalog[metric];
  const measure: Measure & { read: (x: StudyRow) => Reading } = {
    key,
    metric,
    basis: "fraction",
    label,
    unit,
    precision,
    denominator: taken.id,
    read: (x) => values.get(x)!,
  };
  const header = new Map([
    [games, "GP"],
    [key, label],
    [made.id, m.replace("FG3", "3P")],
    [taken.id, a.replace("FG3", "3P")],
  ]);
  const fields = [metric, ...catalog[metric].inputs];
  return { measure, header, fields, labels, ordinal };
}

export function pooledShots(r: StudyResult) {
  const p = partition(r);
  if (!p) return;
  const { source: s, summary, group, club, opposing, code, team } = p;
  const rate = shootingRate(r, s, summary);
  if (!rate) return;
  const { games } = rate;
  const samples = sampleReadings(r, p, rate);
  if (!samples) return;
  const { measure, fields } = samples;
  // A grouped drill can page in stage order. It isn't a chronological
  // log. Retain all its links, and never infer the rate from one page.
  const [row] = r.rows;
  const accepts = (page: StudyResult, selected = false) => {
    const data = page.support;
    const n = row.values[games];
    const [hits, shots] = measure.read(row).inputs!;
    if (
      !data ||
      data.scope ||
      page.drill !== r.drill ||
      page.view !== r.view ||
      page.request !== r.request ||
      page.generation !== r.generation ||
      page.cutoff !== r.cutoff ||
      page.rows.length !== 1 ||
      !sameFields(page.rows[0], row) ||
      !data.records.length ||
      (!selected && data.count !== n) ||
      data.count !== r.support?.count ||
      !sameFields(r.columns, page.columns) ||
      !sameFields(r.stages, page.stages) ||
      data.records.length > Number(n)
    )
      return false;
    const ids = new Set<string>();
    let scored = 0,
      attempted = 0;
    const cutoff = sourceCutoff(page);
    if (!validDate(cutoff)) return false;
    for (const entry of data.records) {
      const game = checkedGame(p, row, fields, entry, cutoff);
      if (!game || ids.has(game.id)) return false;
      ids.add(game.id);
      scored += game.made;
      attempted += game.attempts;
    }
    return ids.size === n
      ? scored === hits && attempted === shots
      : scored <= hits! &&
          attempted <= shots! &&
          attempted - scored <= shots! - hits!;
  };
  if (r.support && !accepts(r)) return;

  return {
    source: s,
    ...samples,
    accepts,
    group,
    who: club,
    opposing,
    // The club is the named reference. A game still belongs to
    // its own shooter, including in a one-row or selected export.
    reference: { team: code, teamId: team, season: artSeason(s) },
    games,
    caption: group ? code + " " + group : "Sample",
  };
}

export function poolListing(a: Facts) {
  const p = a.pool;
  if (!p) return;
  const { measure: m, who, group, opposing, ordinal } = p;
  const rows = a.ordered;
  const first = rows[0],
    second = rows[1];
  const focus = (p.opposing ? "Opponents’ " : "") + m.label;
  const detail = a.source.drill != null;
  const heading =
    group && !detail
      ? focus + (group === "venue" ? " by venue" : " by result")
      : focus;
  const scope = scopeParts(a, "shooters");
  const chart =
    rows.length > 1 && rows.some((x) => x.values[m.key].raw != null)
      ? rows
      : undefined;
  const x = first.values[m.key],
    y = second?.values[m.key];
  const speaker = opposing ? "Opponents" : "The " + who;
  const basis = shot[m.metric];
  function line() {
    const single =
      second && (first.games === 1) !== (second.games === 1)
        ? first.games === 1
          ? first
          : second
        : undefined;
    if (
      single &&
      ordinal(second) === 1 &&
      ordinal(first) === 0 &&
      !single.values[m.key].noAttempts
    ) {
      const [made, attempted] = single.values[m.key].inputs!;
      const game =
        group === "venue" ? single.name + " game" : sampleUnit(1, single.name);
      return (
        speaker +
        " went " +
        amount(made) +
        " for " +
        amount(attempted) +
        " " +
        basis +
        " in the only qualifying " +
        game +
        "."
      );
    }
    if (!second) {
      if (x.noAttempts)
        return speaker + " had no attempts " + basis + " in this sample.";
      const [made, attempted] = x.inputs!;
      return (
        speaker +
        " made " +
        amount(made) +
        " of " +
        amount(attempted) +
        " attempts " +
        basis +
        " in " +
        plural(first.games!, "game") +
        "."
      );
    }
    if (
      ordinal(first) !== 0 ||
      ordinal(second) !== 1 ||
      x.raw == null ||
      y.raw == null
    ) {
      const defined = rows.filter((s) => s.values[m.key].raw != null);
      if (!defined.length) return speaker + " had no attempts " + basis + ".";
      return (
        speaker +
        " shot " +
        basis +
        " in " +
        defined.length +
        " of these " +
        rows.length +
        " samples."
      );
    }
    const [home, road] =
      group === "venue"
        ? opposing
          ? ["in " + first.name + " games", "in " + second.name + " games"]
          : ["at home", "on the road"]
        : ["in " + first.name, "in " + second.name];
    if (x.raw === y.raw)
      return (
        speaker +
        " shot the same percentage " +
        basis +
        " " +
        home +
        " and " +
        road +
        "."
      );
    if (x.text === y.text)
      return (
        "Before rounding, " +
        (opposing ? "opponents" : "the " + who) +
        " shot slightly better " +
        basis +
        " " +
        (x.raw > y.raw ? home : road) +
        "."
      );
    const [higher, lower] = x.raw > y.raw ? [home, road] : [road, home];
    return (
      speaker + " shot better " + basis + " " + higher + " than " + lower + "."
    );
  }
  return {
    heading,
    scope,
    chart,
    line,
    splits: undefined,
    featured: undefined,
    drills: undefined,
    standalone: [who, heading, detail && first.name, ...scope]
      .filter(Boolean)
      .join(" · "),
  };
}
