import type { GameRequest, Step, Floor } from "../../api/search";
import type {
  StudyRequest,
  StudyFloor,
  Stage,
  GameStage,
  Clock,
  PeriodScope,
} from "../../api/study";
import { missedGames, updateAttendance } from "../../lib/missedGames";
import {
  readable,
  changed,
  shapes,
  singleRating,
  playerRatings,
} from "../../lib/studies";
import { seasonName, windowSample } from "../../lib/search";
import { followFilter, sampleCount } from "./split";
import { measureChanges } from "./measureChanges";
import { attemptField } from "../../lib/statLines";

export type Change<Q> = { title: string; request: Q };

// Return all plausible targets. Ambiguity is a choice for the user, never a
// reason to discard part of an earlier question or modify every stage.
const words = (raw: string) =>
  raw
    .trim()
    .toLowerCase()
    .replace(/[!?.]$/, "")
    .replace(/^(?:please |what about |how about |switch to |change to )/, "")
    .replace(/ (?:instead|only)$/, "")
    .replace(/\s+/g, " ");
function floorEdit(text: string) {
  const m = text.match(
    /^(?:min(?:imum)?(?: of)?|at least|require) (\d+) (games?|gp|fga|3pa|fta)( per season)?$/,
  );
  const remove = text.match(
    /^(?:remove|drop) (?:the )?(?:(game|games|gp|fga|3pa|fta) )?(?:minimum|floor)$/,
  );
  if (!m && !remove) return;
  const name = m?.[2] ?? remove?.[1];
  return {
    stat: name === "3pa" ? "fg3a" : name?.startsWith("g") ? "games" : name,
    season: !!m?.[3],
    value: m ? Number(m[1]) : undefined,
  };
}
function floors<F extends Floor | StudyFloor>(items: F[], text: string) {
  const edit = floorEdit(text);
  if (!edit) return [];
  return items.flatMap((item, i) => {
    if (
      (edit.stat && edit.stat !== item.stat) ||
      (edit.season && !item.by.includes("season"))
    )
      return [];
    const title =
      item.minimum +
      " " +
      readable(item.stat) +
      " per " +
      item.by.map(readable).join(" and ");
    return [
      {
        title,
        items: changed(
          items,
          i,
          edit.value == null ? undefined : { ...item, minimum: edit.value },
        ),
      },
    ];
  });
}

function schedule<
  T extends {
    season: string;
    end_season?: string | null;
    season_type: GameRequest["season_type"];
    start_date?: string | null;
    end_date?: string | null;
    game_ids?: string[] | null;
  },
>(q: T, text: string): T | undefined {
  if (q.game_ids?.length || q.start_date || q.end_date) return;
  if (/^(the )?(playoffs|postseason|regular season)$/.test(text))
    return {
      ...q,
      season_type: text.endsWith("regular season")
        ? "Regular Season"
        : "Playoffs",
    };
  if (q.end_season) return;
  if (/^(last|previous) (season|year)$/.test(text))
    return { ...q, season: seasonName(Number(q.season.slice(0, 4)) - 1) };
  const season = text.match(/^(?:in )?(\d{4})[-–](\d{2})$/);
  if (season) return { ...q, season: season[1] + "-" + season[2] };
}

const battles: Record<string, string> = {
  threes: "fg3m",
  "three-pointers": "fg3m",
  "3pm": "fg3m",
  rebounds: "reb",
  assists: "ast",
  turnovers: "tov",
  steals: "stl",
  blocks: "blk",
  "free throws": "ftm",
  "free throw attempts": "fta",
  fta: "fta",
  "field goals": "fgm",
  "offensive rebounds": "oreb",
  "defensive rebounds": "dreb",
  "field goal attempts": "fga",
  fouls: "pf",
};
function paired(q: GameRequest, text: string): GameRequest | undefined {
  const m = q.matchup!;
  if (m.kind === "matrix") {
    const match = text.match(/^(top|bottom) (\d+)(?: teams)?$/);
    if (match && m.ranking && !m.pair)
      return {
        ...q,
        matchup: {
          ...m,
          ranking: {
            ...m.ranking,
            size: Number(match[2]),
            order: match[1] === "top" ? "desc" : "asc",
          },
        },
      };
    return;
  }
  if (m.denominator === "eligible" && !m.band) {
    if (/^(?:split |group )?by team$/.test(text))
      return { ...q, group_by: "team" };
    if (/^(?:combined|pool(?:ed)?|combine teams)$/.test(text))
      return { ...q, group_by: "all" };
  }
  if (
    q.group_by !== "team" &&
    /^(all (games|finals)|(includ(e|ing)|with) ties)$/.test(text) &&
    !q.team_ids &&
    !m.band
  )
    return { ...q, matchup: { ...m, denominator: "all" } };
  if (/^(eligible (games|finals)|(exclud(e|ing)|without) ties)$/.test(text))
    return { ...q, matchup: { ...m, denominator: "eligible" } };
  const battle = text
    .replace(/los(?:e|es|ing) (?:the )?rebounding battle$/, "fewer rebounds")
    .match(
      /^(and |also |but )?(?:(?:(at least|exactly) )?(\d+) )?(more|fewer)(?: (.+))?$/,
    );
  if (!battle) return;
  const [, extra, mode, quantity, direction, label] = battle;
  if (quantity && (Number(quantity) < 1 || Number(quantity) > 1000)) return;
  if (label && !Object.hasOwn(battles, label)) return;
  const stat = label ? battles[label] : m.stat;
  if (extra) {
    if (m.lose || m.also_more || !label || stat === m.stat) return;
    return {
      ...q,
      matchup: {
        ...m,
        [direction === "more" ? "also_more" : "lose"]: stat,
        ...(quantity && {
          secondary_margin: Number(quantity),
          exact_secondary: mode === "exactly",
        }),
      },
    };
  }
  return {
    ...q,
    matchup: {
      ...m,
      stat,
      margin: quantity ? Number(quantity) : m.margin,
      ...(quantity &&
        (mode === "exactly" || m.exact_margin) && {
          exact_margin: mode === "exactly",
        }),
      direction: direction === "more" ? "more" : "fewer",
    },
  };
}

// "Before the last 10 games" sounds like a request to exclude them.
// Name the two possible samples without changing either operation.
function filterChoices(
  step: Extract<Step, { wl: string } | { venue: string }>,
  w: Clock,
  simple: boolean,
  period?: PeriodScope,
  team = false,
) {
  const noun =
    "wl" in step
      ? step.wl === "W"
        ? "wins"
        : "losses"
      : {
          home: "home games",
          away: "road games",
          neutral: "neutral-site games",
        }[step.venue];
  const label = noun[0].toUpperCase() + noun.slice(1);
  const { mode, size } = w;
  if (
    !size ||
    !simple ||
    (mode !== "first" && mode !== "last") ||
    (w.clock && w.clock !== "appearance") ||
    period === "quarters" ||
    period === "halves"
  )
    return [
      "Filter for " + noun + " first",
      label + " within the selected games",
    ];
  const order = mode === "last" ? "Last " : "First ";
  const range = windowSample(size, period, team).replace(/^1 /, "");
  const how =
    "wl" in step
      ? "in " + noun
      : { home: "at home", away: "on the road", neutral: "at a neutral site" }[
          step.venue
        ];
  const sample =
    period && (period === "OT" || !team)
      ? range + " " + how
      : sampleCount(size, noun).replace(/^1 /, "");
  const within =
    size === 1
      ? order +
        range +
        ", only if it was " +
        ("wl" in step ? "a " + (step.wl === "W" ? "win" : "loss") : how)
      : label + " among the " + mode + " " + range;
  return [order + sample, within];
}

export function gameChanges(
  q: GameRequest,
  raw: string,
): Change<GameRequest>[] {
  const text = words(raw);
  const date = schedule(q, text);
  if (date) return [{ title: text, request: date }];
  if (q.matchup) {
    const next = paired(q, text);
    return next ? [{ title: text, request: next }] : [];
  }
  const last = text.match(/^last (\d+) (?:games?|appearances)$/);
  const windows = q.steps.filter((s) => "last" in s);
  if (last && windows.length <= 1 && !q.sequence) {
    const size = Number(last[1]);
    const steps = windows[0]
      ? changed(q.steps, q.steps.indexOf(windows[0]), { last: size })
      : [...q.steps, { last: size }];
    return [{ title: text, request: { ...q, steps } }];
  }
  const edit = floorEdit(text);
  if (edit) {
    const plan = q.analysis;
    if (plan)
      return floors(plan.minimums, text).map(({ title, items }) => ({
        title,
        request: { ...q, analysis: { ...plan, minimums: items } },
      }));
    const changes: Change<GameRequest>[] = [];
    if (
      (!edit.stat || edit.stat === "games") &&
      !edit.season &&
      (q.minimum > 1 || edit.value != null)
    )
      changes.push({
        title: q.minimum + " games",
        request: { ...q, minimum: edit.value ?? 1 },
      });
    const attempts = attemptField(q.metric);
    if (
      (!edit.stat || edit.stat === attempts) &&
      !edit.season &&
      q.min_attempts
    )
      changes.push({
        title: q.min_attempts + " attempts",
        request: { ...q, min_attempts: edit.value ?? null },
      });
    return changes;
  }
  const limit = text.match(/^(top|bottom) (\d+)(?: (players|teams))?$/);
  if (limit && q.rank) {
    if (limit[3] && limit[3] !== (q.subject ?? "player") + "s") return [];
    const rank = limit[1] === "top" ? "desc" : "asc",
      size = Number(limit[2]);
    if (q.analysis && !q.limit)
      return [
        {
          title: text,
          request: { ...q, rank, analysis: { ...q.analysis, top: size } },
        },
      ];
    if (!q.analysis)
      return [
        {
          title: text,
          request: { ...q, rank, limit: size, include_ties: true },
        },
      ];
  }
  const measures = measureChanges(q, raw);
  if (measures) return measures;
  const next = followFilter(q, raw);
  // With an existing last-N operation a new filter could change either the
  // definition of the window or only the records evaluated within it.
  if (next && next.steps.length === q.steps.length + 1 && windows.length) {
    const condition = next.steps.at(-1)!;
    if ("wl" in condition || "venue" in condition) {
      const titles = windows.map((w) =>
        filterChoices(
          condition,
          { mode: "last", size: w.last },
          q.steps.length === 1,
          q.period ?? undefined,
          q.subject === "team",
        ),
      );
      return [
        ...windows.map((window, i) => {
          const steps = q.steps.slice();
          steps.splice(steps.indexOf(window), 0, condition);
          return {
            title:
              titles[i][0] +
              (windows.length > 1
                ? " (before step " + (q.steps.indexOf(window) + 1) + ")"
                : ""),
            request: { ...q, steps },
          };
        }),
        { title: titles[0][1], request: next },
      ];
    }
  }
  return next ? [{ title: text, request: next }] : [];
}

function resultChanges(stage: GameStage, text: string): Change<GameStage>[] {
  const result = text.match(/^(?:in )?(wins|losses|all games)$/);
  const venue = text.match(
    /^(?:at |on the )?(home|road|away|all venues)(?: games)?$/,
  );
  if (!result && !venue) return [];
  const steps = stage.steps ?? [],
    after = stage.window?.after ?? [];
  const kind = result ? "wl" : "venue";
  const targets = [...steps, ...after].filter((s) => kind in s);
  if (targets.length > 1 || [...steps, ...after].some((s) => "op" in s))
    return [];
  const filter: Step | undefined = result
    ? result[1] === "all games"
      ? undefined
      : { wl: result[1] === "wins" ? "W" : "L" }
    : venue![1] === "all venues"
      ? undefined
      : { venue: venue![1] === "home" ? "home" : "away" };
  if (!filter && !targets.length) return [];
  const replace = (items: Step[]) =>
    targets.length
      ? changed(items, items.indexOf(targets[0]), filter)
      : [...items, filter!];
  const choices =
    stage.window && filter && !targets.length
      ? filterChoices(
          filter,
          stage.window,
          !steps.length &&
            !after.length &&
            (!stage.basis || stage.basis === "game"),
          stage.period,
          stage.subject === "team",
        )
      : undefined;
  const change: Change<GameStage>[] = [];
  if (!targets.length || steps.includes(targets[0]))
    change.push({
      title: choices?.[0] ?? (stage.window ? "Before selecting games" : text),
      request: { ...stage, steps: replace(steps) },
    });
  if (stage.window && (!targets.length || after.includes(targets[0])))
    change.push({
      title: choices?.[1] ?? "Within the selected games",
      request: { ...stage, window: { ...stage.window, after: replace(after) } },
    });
  return change;
}

function stageChanges(
  stage: Stage,
  text: string,
  keys: string[],
): Change<Stage>[] {
  if ("season" in stage) {
    const date = schedule(stage, text);
    if (date) return [{ title: text, request: date }];
  }
  if (stage.kind === "games") {
    const edits = floors(stage.minimums ?? [], text);
    if (edits.length)
      return edits.map(({ title, items }) => ({
        title,
        request: { ...stage, minimums: items },
      }));
    const window = text.match(
      /^(first|last|rolling) (\d+)(?: games| appearances)?$/,
    );
    if (window && stage.window?.mode === window[1])
      return [
        {
          title: text,
          request: {
            ...stage,
            window: { ...stage.window, size: Number(window[2]) },
          },
        },
      ];
    const outcomes = resultChanges(stage, text);
    if (outcomes.length) return outcomes;
  }
  const rank = stage.rank;
  const limit = text.match(
    /^(top|bottom) (\d+)(?: (defenses|teams|players))?$/,
  );
  if (limit && rank && !rank.focus_id) {
    const [, direction, n, what] = limit;
    const defense = rank.column === "def_rating";
    if (what === "defenses" && !defense) return [];
    if (what === "players" && !keys.includes("player")) return [];
    if (what === "teams" && !keys.includes("team")) return [];
    const order = (direction === "top") !== defense ? "desc" : "asc";
    return [
      {
        title: readable(rank.column),
        request: { ...stage, rank: { ...rank, order, top: Number(n) } },
      },
    ];
  }
  return [];
}

export function studyChanges(
  q: StudyRequest,
  raw: string,
): Change<StudyRequest>[] {
  const text = words(raw);
  const explicit = text.match(/^(?:step|stage) (\d+)\s*[,:]?\s+(.+)$/);
  if (!explicit) {
    const rating = singleRating(q);
    const stat = playerRatings.find(
      ([key, label]) =>
        text === label.toLowerCase() ||
        text === key.replace("_", " ") ||
        text === key.replace("_rating", "rtg") ||
        (key === "def_rating" && text === "drtg") ||
        (key === "off_rating" && text === "ortg"),
    );
    if (rating && stat)
      return [
        {
          title: stat[1],
          request: { ...q, stages: [{ ...rating, measures: [stat[0]] }] },
        },
      ];
    const attendance = missedGames(q);
    if (attendance) {
      // The same filter must change both counts or the rate loses its meaning.
      const change = (s: GameStage) =>
        schedule(s, text) ?? resultChanges(s, text)[0]?.request;
      return change(attendance.source)
        ? [{ title: text, request: updateAttendance(q, (s) => change(s)!) }]
        : [];
    }
  }
  const dimensions = shapes(q.stages);
  return q.stages.flatMap((stage, i) => {
    if (explicit && Number(explicit[1]) !== i + 1) return [];
    return stageChanges(
      stage,
      explicit?.[2] ?? text,
      dimensions.get(stage.name)?.keys ?? [],
    ).map(({ title, request }) => ({
      title:
        q.stages.length === 1 && stage.kind === "games" && stage.window
          ? title
          : "Step " + (i + 1) + " · " + readable(stage.name) + " · " + title,
      request: { ...q, stages: changed(q.stages, i, request) },
    }));
  });
}
