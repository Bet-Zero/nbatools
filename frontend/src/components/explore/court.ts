import { runningPreview, sampleFields } from "./sampleAxis";
import { sampleCategory } from "./groupAxes";
import {
  qualifiedBeforeLimit,
  zeroAttempts,
  rankedFieldSize,
} from "./rankPopulation";
import { notice, tagged } from "../../api/notes";
import { sourceLabel, studyDimensions } from "../../lib/records";
import { periodsInOrder, missingPeriods } from "../../lib/groupDisplay";
import { shortDate } from "../../lib/displayDates";
import { amount, plural } from "../../lib/resultDisplay";
import { playerName } from "../../lib/search";
import {
  openingOrder,
  openingPositions,
  consistentOpening,
  selectedField,
} from "./rankIntent";
import { gameActor, performanceLabel } from "./performance";
import { scopeParts } from "./answerScope";
import { withShotBasis } from "./linePhrase";
import { ratingScope } from "./ratingTerms";
import type { Facts, Sample } from "./answer";

const join = (s: (string | number | undefined | null | false)[]) =>
  s.filter(Boolean).join(" · ");
const words = new Intl.ListFormat("en");
const caps = (s: string) => s.slice(0, 1).toUpperCase() + s.slice(1);
const readable = (v: unknown) =>
  typeof v === "string" && v.trim() && !/\d{6}/.test(v) ? v.trim() : undefined;
const axis = (k: string) =>
  k === "passer"
    ? "passer"
    : (studyDimensions[k as keyof typeof studyDimensions]?.toLowerCase() ??
      k.replaceAll("_", " "));

// The source describes where a credit came from. Keep its clock, game
// denominator and population together, irrespective of renderer or rank.
export function courtScope(a: Facts) {
  const { scope: q, source: r, by, measures } = a;
  if (!q || !q.basis || q.basis === "game") return;
  const player = (id: number) => playerName(a.identities, id);
  const lineup = q.basis === "lineup",
    rotation = q.basis === "on_off";
  const clock = "calculation" in q && q.court_minutes;
  const shots = "kind" in q && q.basis === "shots" ? q : undefined;
  const clutch = q.basis === "clutch" || shots?.shots?.clutch;
  const assisted =
    !!shots && (shots.shots?.assisted_by?.length || by.includes("passer"));
  const partner = clock && q.player_ids?.[1];
  const together =
    partner &&
    (clock === "together" ? "On court with " : "On court without ") +
      (player(partner) ?? "the selected teammate");
  const unit = lineup
    ? "lineup"
    : rotation
      ? "rotation"
      : shots
        ? "shot"
        : "clutch";
  const code = lineup
    ? "season_lineups"
    : clock
      ? "shared_intervals"
      : rotation
        ? "matched_intervals"
        : shots
          ? "shot_credits"
          : "clutch_credits";
  const method = notice(
    r,
    code,
    (n) =>
      lineup ||
      (clock
        ? n.key === clock && n.count === a.rows[0]?.games
        : n.count === q.game_ids?.length),
  );
  const title = lineup
    ? "Five-player lineups"
    : rotation
      ? together || "On/off court"
      : shots
        ? sourceLabel(shots, player)
        : "Clutch";
  const rules = [
    clutch && "Final 5 minutes of Q4 or OT, within 5 points before the play",
    !rotation &&
      !lineup &&
      !by.includes("game") &&
      (assisted
        ? "Only games with a credited assist count"
        : shots
          ? "Only games with matching attempts count"
          : "Only games with credited clutch plays count"),
    shots && measures.some((m) => m.metric === "pts") && "Field goals only",
    q.basis === "clutch" &&
      measures.some((m) => m.metric === "tov") &&
      "Player turnovers only",
    !lineup &&
      measures.some((m) => m.outcome || m.basis === "record") &&
      "Final game outcomes",
    rotation &&
      measures.some((m) => m.metric === "plus_minus") &&
      "Team scoring margin in matched intervals",
    lineup && measures.some((m) => m.rating) && ratingScope(a),
    lineup &&
      method &&
      !a.steps.some(
        (s) => "stat" in s && s.stat === "minutes" && (s.min_value ?? 0) >= 10,
      ) &&
      "At least 10 minutes together",
  ];
  const includes =
    lineup && q.player_ids?.length
      ? "Including " +
        words.format(
          q.player_ids.map((id) => player(id) ?? "a selected player"),
        )
      : undefined;
  const aggregate = !lineup && !rotation && !by.includes(a.subject);
  const field =
    !clock &&
    !!a.ids.length &&
    (aggregate ||
      lineup ||
      !a.rows.length ||
      ((!!a.rank || !a.whole) && a.ids.length > 1)) &&
    (selectedField(a) ?? plural(a.ids.length, "selected " + a.subject));
  // A row value such as Home identifies a subgroup. It is not a filter
  // on the whole comparison, even if it is the only observed group.
  const splits = by.filter((k) =>
    ["venue", "opponent", "outcome", "role", "position"].includes(k),
  );
  const grouping =
    splits.length &&
    "By " +
      words.format(
        splits.map((k) =>
          k === "outcome" ? "result" : k === "position" ? "roster position" : k,
        ),
      );
  const scope = [title, ...scopeParts(a), grouping, field, includes].filter(
    (s): s is string => !!s,
  );
  if (
    !clock &&
    !lineup &&
    !aggregate &&
    a.rows.length &&
    a.whole &&
    !a.rank &&
    !a.absence
  ) {
    // Repeated groups (e.g. on and off) cannot establish the presence
    // of another requested subject or turn an absence into a zero.
    const missing = a.ids.filter((id) => !a.rows.some((x) => x.id === id));
    const people = missing.map((id) =>
      a.subject === "player"
        ? player(id)
        : a.identities?.teams.find((t) => t.id === id)?.name,
    );
    if (missing.length)
      scope.push(
        "No qualifying result for " +
          (people.every((p): p is string => !!p)
            ? words.format(people)
            : plural(missing.length, "selected " + a.subject)),
      );
  }
  const fields = sampleFields(a);
  const axes = fields?.keys ?? by;
  const titleFor = (k: string) => fields?.label(k) ?? axis(k);
  const notes = a.notices.filter(
    (n) =>
      n !== method &&
      !(a.rows.length && tagged(r, n, "one_game")) &&
      !(fields?.bands.size && tagged(r, n, "bands")),
  );
  if ("view" in r && r.drill != null && r.support) {
    scope.push(plural(r.support.count, "supporting record"));
    if (r.support.scope) notes.push(r.support.scope);
  }
  const details = rules.filter((s): s is string => !!s);
  const dated = by.includes("game");
  const mixed = aggregate && a.rows.some((x) => x.games !== 1);
  const countLabel = aggregate
    ? a.subject === "player"
      ? "Appearances"
      : "Team games"
    : undefined;
  return {
    fields,
    axes,
    titleFor,
    lineup,
    rotation,
    clock,
    aggregate,
    unit,
    scope,
    details,
    notes,
    dated,
    mixed,
    countLabel,
  };
}

function namesFor(
  a: Facts,
  x: Sample,
  frame: NonNullable<ReturnType<typeof courtScope>>,
) {
  const { groups: g, row } = x;
  const { lineup, rotation, clock, aggregate } = frame;
  const label = (k: string) => {
    if (frame.fields?.label(k)) return frame.fields.part(x, k);
    const v = g[k];
    if (k === "game")
      return (
        (!aggregate || a.ids.length === 1 ? performanceLabel(x) : undefined) ||
        (x.dates && shortDate(x.dates[0]))
      );
    if (
      a.by.includes("game") &&
      x.performance &&
      !aggregate &&
      (k === "opponent" || k === "outcome")
    )
      return;
    const category = sampleCategory(a, x, k);
    if (category) return (k === "opponent" ? "vs " : "") + category;
    const shown = "keys" in row ? readable(row.labels[k]) : undefined;
    if (k === "passer") return "Passer · " + (shown ?? "name unavailable");
    const part =
      shown ??
      ("sample" in row && a.by.length === 1
        ? readable(row.label)
        : undefined) ??
      readable(v);
    return part && (k === "opponent" ? "vs " : "") + part;
  };
  const side =
    rotation && !clock
      ? g.presence_state === "on"
        ? "On court"
        : g.presence_state === "off"
          ? "Off court"
          : undefined
      : undefined;
  const sample = frame.axes.filter((k) => k !== a.subject).map(label);
  const group = join(sample);
  const unit = lineup && "sample" in row ? readable(row.label) : undefined;
  const field =
    a.subject === "player" ? "All qualifying players" : "All qualifying teams";
  const actor =
    aggregate && x.performance?.calculation && a.scope
      ? gameActor(x.performance, a.scope)
      : undefined;
  const who = lineup
    ? unit
    : aggregate
      ? actor?.name || (a.by.length ? group : field)
      : readable(x.name);
  const part =
    join([
      side,
      !lineup && (!aggregate || (!!actor && !a.by.includes("game"))) && group,
    ]) || undefined;
  const minutes = "sample" in row ? row.sample.totals?.minutes : undefined;
  const time =
    typeof minutes === "number" && Number.isFinite(minutes)
      ? minutes
      : undefined;
  const duration =
    (lineup || rotation) &&
    !a.measures.some((m) => m.metric === "minutes") &&
    time != null
      ? lineup
        ? amount(time) + " lineup minutes"
        : amount(Math.round(time * 10) / 10) + " min"
      : undefined;
  const count = lineup
    ? duration
    : join([
        duration,
        (!a.by.includes("game") || aggregate) &&
          plural(
            x.games!,
            aggregate
              ? a.subject === "player"
                ? "appearance"
                : "team game"
              : rotation
                ? "matched game"
                : "game",
          ),
      ]);
  const matches =
    aggregate &&
    "sample" in row &&
    row.sample.games &&
    row.sample.games !== x.games
      ? plural(row.sample.games, "game")
      : undefined;
  const body = join([
    part,
    matches && a.measures[0]?.metric === "games" && "across " + matches,
  ]);
  return {
    who,
    part: body,
    count: join([actor && "Field", count, matches]),
    name: join([who, part, actor && performanceLabel(x)]),
    duration,
    art: actor?.art,
  };
}

function sampleUnit(by: readonly string[], window?: string) {
  if (window) return window === "rolling" ? "stretch" : "end date";
  if (by.includes("passer")) {
    if (by.length <= 2) return "pair";
    return by.includes("game") ? "pair performance" : "pair split";
  }
  if (by.includes("game")) return "performance";
  if (by.length > 1) return "split";
}

export function courtSamples(a: Facts) {
  const { scope: q, source: r, measures, rows } = a;
  const frame = courtScope(a);
  if (
    !frame ||
    !q ||
    !a.generation ||
    !a.complete ||
    !r.complete ||
    !a.uniqueDrills ||
    (r.drill != null &&
      (rows.length !== 1 ||
        !Number.isSafeInteger(r.drill) ||
        r.drill < 0 ||
        r.drill >= r.group_count ||
        r.drill !== rows[0].drill)) ||
    ("view" in r &&
      (r.request.stages.length !== 1 ||
        !!r.support !== (r.drill != null) ||
        r.withheld?.length)) ||
    !measures.length
  )
    return;
  const {
    lineup,
    rotation,
    clock,
    unit,
    scope,
    notes,
    axes: by,
    fields,
    titleFor,
  } = frame;
  if (
    fields &&
    (new Set(by).size !== by.length ||
      !("view" in r) ||
      by.join() !== r.stages[0]?.keys.join() ||
      rows.some((x) => by.some((k) => !a.by.includes(k) && !fields.part(x, k))))
  )
    return;
  const rank = a.rankingBy;
  const population = rankedFieldSize(a);
  const groupUnit = sampleUnit(by, fields?.clock?.mode);
  const missing = population?.missing;
  if (rank && missing)
    scope.push(
      join([
        population.size &&
          plural(population.size, groupUnit ?? a.subject) + " ranked",
        missing + " unranked (no defined " + rank.measure.label + ")",
      ]),
    );

  const c = measures[0];
  const byName = lineup
    ? "lineup"
    : by.length
      ? words.format(by.map(titleFor))
      : "sample";
  const heading =
    words.format(measures.map((m) => m.label)) +
    (by.length ? " by " + byName : "");
  if ("kind" in q && q.rank?.focus_id) return;
  if (!rows.length) {
    if (!a.whole || a.coverage.excluded) return;
    return {
      empty: {
        who: "",
        title:
          rank && missing
            ? "No defined " + rank.measure.label + " to rank"
            : "No qualifying " +
              (unit === "clutch" ? "clutch results" : unit + "s"),
        finding: heading,
        scope: join([...scope, ...frame.details]),
        notices: notes,
      },
    };
  }
  if (
    rows.some(
      (x) =>
        !x.certain ||
        !x.games ||
        (!lineup && !x.dates) ||
        measures.some(
          (m) =>
            !x.values[m.key] ||
            (x.values[m.key].uncertain && !x.values[m.key].noAttempts),
        ),
    )
  )
    return;
  const data = new Map(rows.map((x) => [x.drill, namesFor(a, x, frame)]));
  if (rows.some((x) => !data.get(x.drill)!.who)) return;
  const parts = new Map(
    rows.map((x) => [x.drill, data.get(x.drill)!.part ?? ""]),
  );
  const names = new Map(rows.map((x) => [x.drill, data.get(x.drill)!.name]));
  const unranked = new Set(
    !("view" in r) && rank && c === rank.measure
      ? rows.filter((x) => zeroAttempts(a, x))
      : [],
  );
  const within = rank?.within;
  const peers =
    r.drill == null &&
    within?.length &&
    within.every(
      (k) => by.includes(k) && rows.every((x) => x.groups[k] != null),
    ) &&
    consistentOpening(a)
      ? openingPositions(a, unranked)
      : undefined;
  const sorted = rank ? openingOrder(a, unranked) : undefined;
  if (unranked.size)
    scope.push(
      unranked.size +
        " unranked" +
        (a.whole ? "" : " on this page") +
        " · No defined " +
        c.label,
    );
  const period =
    by.length === 1 && (by[0] === "month" || by[0] === "season")
      ? by[0]
      : undefined;
  const points =
    period && a.whole && !a.rank
      ? periodsInOrder(period, rows, (x) => x.groups[period])
      : undefined;
  const splitKey = (x: Sample) => JSON.stringify(by.map((k) => x.groups[k]));
  const indexes = new Map(rows.map((x, i) => [splitKey(x), i]));
  const ordered =
    (peers?.map((p) => p.x) ?? sorted?.sorted)?.concat([...unranked]) ??
    points?.map((p) => p.row) ??
    (rotation && !a.rank && !clock && a.whole
      ? [...a.ordered].sort(
          (x, y) =>
            a.ids.indexOf(x.id!) - a.ids.indexOf(y.id!) ||
            indexes.get(splitKey(x))! - indexes.get(splitKey(y))! ||
            Number(y.groups.presence_state === "on") -
              Number(x.groups.presence_state === "on"),
        )
      : a.ordered);
  if (period && points) {
    const gap = missingPeriods(
      period,
      points,
      undefined,
      "",
      a.complete ? q : undefined,
    ).detail;
    if (gap) notes.push(gap);
  }
  const extreme =
    c.extreme === "high"
      ? "Single-game high"
      : c.extreme === "low"
        ? "Single-game low"
        : "";
  const focus = rank?.measure;
  const featured = focus
    ? [focus, ...measures.filter((m) => m !== focus)]
    : measures;
  const lines = ordered.map((x) => withShotBasis(x, featured));
  const unique = featured.filter((m) => lines.some((s) => s.includes(m)));
  const inspecting = r.drill != null;
  const position = inspecting && rank && a.standings?.get(rows[0].row);
  const ranked =
    rank &&
    (!!sorted ||
      !!peers ||
      (position &&
        position.certain &&
        position.tiesCertain &&
        position.position === position.x.row.rank &&
        position.tied === position.x.row.tied &&
        !!position.position &&
        position.position >= 1 &&
        position.position <= r.group_count));
  if (position && ranked && position.tied > 1)
    scope.push(position.tied + " tied");
  const field = rank && !missing && qualifiedBeforeLimit(a, groupUnit);
  const cutoff =
    rank && r.group_count >= (rank.cutoff ?? Infinity) && rank.limit;
  const hint = join([
    extreme,
    rank &&
      join([
        rank.measure.label,
        ranked
          ? inspecting
            ? "Selected result"
            : rank.order === "desc"
              ? "Highest first"
              : "Lowest first"
          : "Reported ranks",
      ]),
    within?.length && "Within each " + words.format(within.map(titleFor)),
    sorted && sorted.tied > 1 && sorted.tied + " tied for first",
    cutoff,
  ]);
  if (hint) scope.splice(1, 0, hint);
  const count = rotation
    ? "rotation split"
    : lineup
      ? "lineup"
      : (groupUnit ?? byName);
  const latest = runningPreview(a);
  const line = (n: number) =>
    latest
      ? latest.label
      : inspecting
        ? ""
        : field
          ? join([field, n < r.group_count && n + " shown"])
          : n < r.group_count
            ? "Showing " +
              n +
              " of " +
              plural(r.group_count, count) +
              (a.rank ? "" : " · Unranked")
            : "";
  const caption = join([caps(byName), rotation && !clock && "Court"]);
  const chart =
    ordered.length > 1 &&
    unique.some((m) =>
      ordered.slice(0, 12).some((x) => x.values[m.key].raw != null),
    )
      ? ordered.slice(0, 12)
      : undefined;
  const listing = {
    heading,
    scope: [...scope, ...frame.details],
    line,
    chart,
    featured: unique,
    splits: { parts, names, caption, guide: "", by: byName },
    drills: undefined,
    standalone: join([heading, ...scope, ...frame.details, a.absence?.notice]),
  };
  return { listing, ordered, latest, notes, frame, data, ranked: !!ranked };
}
