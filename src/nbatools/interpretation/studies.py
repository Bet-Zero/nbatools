"""A small grammar translating comparison and calculation clauses into named stages."""

import re

from pydantic import ValidationError

from nbatools.engine.models import PlayerGameRequest
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.context import _PERIOD
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.measures import METRICS, STAT, canonicalize, extract_game_floor
from nbatools.interpretation.plans import distinct_count
from nbatools.interpretation.study_words import (
    PERIOD_WORDS,
    SPLIT,
    STATISTIC,
    analysis_words,
    consistency,
)
from nbatools.notes import Note, without_default_season
from nbatools.statistics.studies import GAME_MEASURES

SEASON = r"(?:19|20)\d\d-\d\d"
RANK = r"(?:(top|bottom) (\d+) (?:players? )?(?:(?:by|in|for) )?)?"
TOTAL_RATIO = rf"({STAT}) to ({STAT}) ratio"
_RANKED_MEASURE = re.compile(
    r"(?:(?:who|which players?) (?:had|has|have) |with )?(?:the )?"
    r"(best|worst|highest|lowest|most|fewest) "
    rf"((?:{TOTAL_RATIO}|{STAT} per (?:\d+ )?minutes?|"
    rf"(?:median|standard deviation of) {STATISTIC})(?: .+)?)"
)
REGULAR = "Regular Season"
POST = "Playoffs"


def _metric(words):
    name = METRICS[words.split()[0]]
    col = name if name in GAME_MEASURES else "avg_" + name
    if col not in GAME_MEASURES:
        raise Unsupported("Choose a box statistic or shooting rate for these samples.")
    return col


def _rank(direction, count, column, order="desc", **kw):
    return dict(
        column=column,
        order=({"bottom": "asc", "top": "desc"}.get(direction, order)),
        top=int(count) if count else None,
        **kw,
    )


def _filter(split):
    if split in ("home", "road", "away"):
        return [dict(venue="home" if split == "home" else "away")]
    if split in ("wins", "losses"):
        return [dict(wl="W" if split == "wins" else "L")]
    return []


def _sample(name, calendar, measures, minimum=1, **changes):
    by = ["player", "season"] if calendar.get("end_season") else ["player"]
    minimums = [dict(stat="games", minimum=minimum, by=by)] if minimum != 1 else []
    return (
        dict(
            name=name,
            kind="games",
            measures=list(dict.fromkeys(measures)),
            by=by,
            minimums=minimums,
            **calendar,
        )
        | changes
    )


def _scope(text, notes):
    text, calendar = extract_calendar(text, notes, [])
    text, minimum = extract_game_floor(text)
    text = re.sub(r"(?:\b(?:in|during|for|with|the|of|over|across|by|from|at)\b *)+$", " ", text)
    return " ".join(text.split()), calendar, minimum


def _identity(words, resolver):
    if words in {"best", "worst", "highest", "lowest", "most", "fewest", "top", "bottom"}:
        raise Clarification("Give a ranking measure or the player’s full name.")
    pid = resolver(words)
    if type(pid) is not int:
        raise Clarification("Please give a full player name or choose the player in the builder.")
    return pid


def _pair(left, right, stat, mode, rank, keep=None):
    a, b = left["name"], right["name"]
    having = []
    if mode in {"gain", "drop"}:
        having.append(dict(column=mode, op="gt", value=0))
    if keep:
        having.append(dict(column=f"{b}.{keep}", op="ge", value=f"{a}.{keep}"))
    op = {"relative": "change", "ratio": "ratio"}.get(mode, "difference")
    args = [f"{b}.{stat}", f"{a}.{stat}"]
    if mode == "drop":
        args.reverse()
    return [
        left,
        right,
        dict(
            kind="match",
            name="comparison",
            left=a,
            right=b,
            on=left["by"],
            compute=[dict(id=mode, op=op, args=args)],
            having=having,
            rank=rank,
        ),
    ]


def _comparison(text, notes):
    words = re.fullmatch(
        RANK + rf"(?:who had the )?(biggest |largest |highest )?"
        r"(gains?|increases?|drops?|declines?|decreases?|difference|"
        rf"percent(?:age)? change|ratio) in ({STATISTIC}) "
        rf"from (?:the )?(regular season|playoffs?|postseason|{SPLIT}|{SEASON}|{PERIOD_WORDS}) "
        rf"to (?:the )?(playoffs?|postseason|regular season|{SPLIT}|{SEASON}|{PERIOD_WORDS})(.*)",
        text,
    )
    if not words:
        return None
    direction, count, superlative, term, stat, a, b, tail = words.groups()
    tail = re.sub(r"(?<=games) (?:in )?each(?: (?:sample|split|period))?\b", "", tail)
    mode = (
        "gain"
        if term.startswith(("gain", "increase"))
        else "drop"
        if term.startswith(("drop", "decline", "decrease"))
        else "relative"
        if term.startswith("percent")
        else term
    )
    if superlative and direction == "bottom":
        raise Clarification("Choose the highest or the lowest change.")
    rank = _rank(direction, count or ("1" if superlative else None), mode)
    col = _metric(stat)
    measures = [col]
    attempts = None
    if volume := re.fullmatch(
        r" (?:with |on )?(?:at least|min(?:imum)?(?: of)?) (\d+) (attempts|fg3a|fga|fta)"
        r"(?: (?:in |per )?each(?: season)?)?",
        tail,
    ):
        from nbatools.engine.summary import ATTEMPTS

        if col not in ATTEMPTS or volume[2] not in {"attempts", ATTEMPTS[col]}:
            raise Clarification("Give the matching attempt minimum for this shooting percentage.")
        attempts = dict(stat=ATTEMPTS[col], minimum=int(volume[1]))
        tail = ""
        notes.append("The attempt minimum applies separately in both samples.")
    keep = None
    if m := re.search(
        r"\b(?:without a drop in|while maintaining|maintaining|with no drop in) "
        r"(fg_pct|ft_pct|fg3_pct|efg_pct|ts_pct|fta_rate)\b",
        tail,
    ):
        keep = m[1]
        tail = tail[: m.start()] + tail[m.end() :]
        measures.append(keep)
    if _PERIOD.fullmatch(a) and _PERIOD.fullmatch(b):
        first, second = _PERIOD.fullmatch(a).lastgroup, _PERIOD.fullmatch(b).lastgroup
        rest, calendar, minimum = _scope(tail, notes)
        if rest not in {"", "in", "during", "for"} or first == second:
            raise Clarification("Choose distinct periods and a games minimum for each sample.")
        left = _sample("before", calendar, measures, minimum, period=first)
        right = _sample("after", calendar, measures, minimum, period=second)
        notes.append("Each period has its own qualifying appearances and minimum.")
    elif "regular season" in (a, b) and {a, b} & {"playoffs", "playoff", "postseason"}:
        floors = {}

        def floor(m):
            name = "regular" if m[2] == "regular season" else "post"
            if name in floors:
                raise Clarification("Give a single games minimum for each sample.")
            floors[name] = int(m[1])
            return " "

        tail = re.sub(
            r"\b(?:(?:and |with )?(?:(?:min(?:imum)?(?: of)?|at least) )?)"
            r"(\d+)\+? (regular season|playoffs?|postseason) games?\b",
            floor,
            tail,
        )
        rest, calendar, minimum = _scope("playoffs " + tail, notes)
        rest = rest.removeprefix("playoffs").strip()
        if rest or (minimum != 1 and floors):
            raise Clarification("State separate regular season and playoff minimums.")
        left = _sample(
            "regular",
            calendar | dict(season_type=REGULAR),
            measures,
            floors.get("regular", minimum),
        )
        right = _sample("post", calendar, measures, floors.get("post", minimum))
        if b == "regular season":
            left, right = right, left
    else:
        rest, calendar, minimum = _scope(tail, notes)
        if rest or a == b:
            raise Unsupported("Specify two different seasons or game conditions and a minimum.")
        if re.fullmatch(SEASON, a) and re.fullmatch(SEASON, b):
            if any(
                x
                for x in (
                    calendar.get("end_season"),
                    calendar.get("start_date"),
                    calendar.get("end_date"),
                )
            ) or re.search(SEASON, tail):
                raise Unsupported("Use independent dates in the comparison builder.")
            notes[:] = without_default_season(notes)
            left = _sample("before", calendar | dict(season=a), measures, minimum)
            right = _sample("after", calendar | dict(season=b), measures, minimum)
        elif _filter(a) and _filter(b) and _filter(a) != _filter(b):
            left = _sample("before", calendar, measures, minimum, steps=_filter(a))
            right = _sample("after", calendar, measures, minimum, steps=_filter(b))
        else:
            raise Unsupported("Specify a competition pair, two seasons or two game conditions.")
    if attempts:
        for sample in (left, right):
            sample["minimums"].append(dict(**attempts, by=sample["by"]))
    return _pair(left, right, col, mode, rank, keep)


def _grouped_cutoffs(words, calendar, minimum):
    """Test each average on the same population using the validated study operations."""
    from nbatools.interpretation.logic import condition_tree
    from nbatools.interpretation.stat_lines import AGGREGATE_TEST, aggregate_cutoff

    m = re.fullmatch(
        r"(?:who|which players|players) (?:averaged|averaging|average) (?:either )?(.+)", words
    )
    if (
        not m
        or not re.search(r"\bor (?!more\b|fewer\b)", m[1])
        or re.search(r"\b(?:when|where|in games with)\b", m[1])
    ):
        return None
    body = m[1]
    by_season = body.endswith(" per season")
    if calendar.get("end_season") and not by_season:
        raise Clarification("State whether the alternatives apply per season.")
    if by_season:
        body = body.removesuffix(" per season")
    order = None
    if rank := re.search(rf" rank by (?:(highest|lowest) )?({STATISTIC})$", body):
        order = _rank(None, None, _metric(rank[2]), "asc" if rank[1] == "lowest" else "desc")
        body = body[: rank.start()]
    steps = []
    if split := re.search(rf" in ({SPLIT})$", body):
        steps = _filter(split[1])
        body = body[: split.start()]
    body = re.sub(rf"\b({STAT}) per game\b", r"\1", body)
    tests = []

    def replace(match):
        if not match[1] and not match[3]:
            raise Clarification(
                "State each comparison separately, for example 25+ points or 10+ rebounds."
            )
        test, _ = aggregate_cutoff(match, "average")
        tests.append(test)
        return "!" + str(len(tests) - 1)

    tokens = AGGREGATE_TEST.sub(replace, body).split()
    if any(t not in {"(", ")", "and", "or"} and not t.startswith("!") for t in tokens):
        raise Unsupported("Use AND or OR between explicit average thresholds.")
    tree = condition_tree(tokens, tests)
    compute = []

    def bind(node):
        if "column" in node:
            return node
        children = [bind(branch) for branch in node["conditions"]]
        all_required = node["op"] == "and"
        key = ("all_" if all_required else "any_") + str(len(compute) + 1)
        compute.append(dict(id=key, op="count_if", tests=children))
        return dict(column=key, op="ge", value=len(children) if all_required else 1)

    required = bind(tree)
    columns = [t["column"] for t in tests]
    if order:
        columns.append(order["column"])
    return [
        _sample(
            "players",
            calendar,
            columns,
            minimum,
            steps=steps,
            compute=compute,
            having=[required],
            rank=order,
        )
    ]


def _milestone_scope(words, calendar, notes):
    """Keep the qualifying sample for an average across box categories."""
    from nbatools.interpretation.subjects import club_id

    words = re.sub(r"\b(home|road|away) games\b", r"\1", words)
    relation = re.search(
        rf"\b(?:double|triple)_double(?: (?:in )?(?:{SPLIT}))?"
        rf" (?P<link>against|vs|versus|for|on) (?:the )?(?P<club>.+?)"
        rf"(?P<split> (?:in )?(?:{SPLIT}))?$",
        words,
    )
    if not relation:
        return words, calendar
    team = club_id(relation["club"], calendar["season"], calendar["end_season"], notes)
    side = "team_ids" if relation["link"] in {"for", "on"} else "opponent_ids"
    return words[: relation.start("link")].strip() + (relation["split"] or ""), calendar | {
        side: [team]
    }


def ratio_stage(components, calendar, minimum, rank, **scope):
    """Divide the two totals over the same qualifying player appearances."""
    totals = ["total_" + stat for stat in components]
    if len(set(totals)) != 2 or any(k not in GAME_MEASURES for k in totals):
        raise Clarification("Choose two different box totals for the ratio.")
    return _sample(
        "players",
        calendar,
        totals,
        minimum,
        compute=[dict(id="ratio", op="ratio", args=totals)],
        rank=rank,
        **scope,
    )


def _metrics(words, calendar, minimum):
    words = re.sub(r"\b(?:in|during)\s+by standard deviation\b", "by standard deviation", words)
    words = re.sub(r"\b(?:in|during) with percentiles?\b", "with percentiles", words)
    words = re.sub(
        rf"\b(in (?:{SPLIT})) and (?:show |include )?(pts per minutes)\b",
        r"and \2 \1",
        words,
    )
    words = re.sub(r"\b(?:their|the) share of team\b", "share of team", words)
    m = re.fullmatch(RANK + r"(.+)", words)
    direction, count, body = m.groups()
    # Rank words scope a complete calculation before a name can claim
    # them. A full name such as "Travis Best" stays intact.
    if lead := _RANKED_MEASURE.fullmatch(body):
        order = "bottom" if lead[1] in {"worst", "lowest", "fewest"} else "top"
        if direction and direction != order:
            raise Clarification("Give a single ranking direction for the calculation.")
        direction = order
        body = lead[2]
    body = re.sub(
        rf"^({STAT} per (?:\d+ )?minutes?) (?:in )?(?:leaders? )?"
        r"(?=(?:min|minimum|with|at least) )",
        r"\1 ",
        body,
    )
    body = re.sub(rf"^({STAT} per (?:\d+ )?minutes?) leaders?$", r"\1", body)
    me = "players"
    steps = []
    if split := re.search(rf" (?:in )?({SPLIT})$", body):
        steps = _filter(split[1])
        body = body[: split.start()]

    def build(cols, by, order="desc", **kw):
        return [
            _sample(
                me,
                calendar,
                cols,
                minimum,
                steps=steps,
                rank=_rank(direction, count, by, order),
                **kw,
            )
        ]

    if match := re.fullmatch(TOTAL_RATIO, body):
        rank = _rank(direction, count, "ratio")
        return [ratio_stage(match.groups(), calendar, minimum, rank, steps=steps)]

    if milestone := re.fullmatch(
        r"(who|which players?|players|how many players) (?:who |that )?"
        r"(?:(?:has|have|is|are|were|was) )?(?:averages?|averaged|averaging) (?:a )?"
        r"(double_double|triple_double)",
        body,
    ):
        # An average milestone tests the full sample's category means.
        # Averaging the per-appearance flag would measure its frequency.
        required = 2 if milestone[2] == "double_double" else 3
        stats = ["avg_" + k for k in ("pts", "reb", "ast", "stl", "blk")]
        tests = [dict(column=k, op="ge", value=10) for k in stats]
        qualifying = build(
            stats,
            "categories",
            compute=[dict(id="categories", op="count_if", tests=tests)],
            having=[dict(column="categories", op="ge", value=required)],
        )
        if milestone[1] == "how many players":
            qualifying.append(distinct_count(me, "player"))
        return qualifying
    with_rate = body.endswith(" and pts per minutes")
    if with_rate:
        body = body.removesuffix(" and pts per minutes")
    if body in (
        "share of team pts",
        "pts share",
        "share of team scoring",
        "scoring share",
        "pts as a share of team pts",
    ):
        measures = ["total_pts", "total_team_pts"]
        compute = [dict(id="share", op="share", args=["total_pts", "total_team_pts"])]
        if with_rate:
            measures.append("total_minutes")
            compute.append(
                dict(id="per_minute", op="per_minute", args=["total_pts", "total_minutes"])
            )
        return build(measures, "share", compute=compute)
    if with_rate:
        raise Unsupported("Specify the first measure to pair with points per minute.")
    if m := re.fullmatch(
        rf"({STAT}) per (?:(\d+) )?minutes?"
        r"(?: (?:with )?(?:at least|min(?:imum)?(?: of)?) (\d+) (?:total )?minutes)?",
        body,
    ):
        total = "total_" + METRICS[m[1]]
        rate = [dict(id="per_minute", op="per_minute", args=[total, "total_minutes"])]
        if m[2]:
            if not int(m[2]):
                raise Clarification("Choose a positive minute scale.")
            rate.append(dict(id="scaled", op="product", args=["per_minute", int(m[2])]))
        having = [dict(column="total_minutes", op="ge", value=int(m[3]))] if m[3] else []
        return build([total, "total_minutes"], rate[-1]["id"], compute=rate, having=having)
    if m := re.fullmatch(
        rf"median ({STATISTIC}) and (?:the )?standard deviation( with percentiles?)?",
        body,
    ):
        key = METRICS[m[1].split()[0]]
        middle = "median_" + key
        (stage,) = build(["avg_" + key, middle, "sd_" + key], middle)
        stage["rank"]["percentile"] = bool(m[2])
        return [stage]
    if specification := consistency(body):
        key, floor, median, percentile = specification
        average, spread = "avg_" + key, "sd_" + key
        columns = [average, "median_" + key, spread] if median else [spread, average]
        having = [] if floor is None else [dict(column=average, op="ge", value=floor)]
        (stage,) = build(columns, spread, having=having)
        # "Top N most consistent" means the smallest population deviations.
        stage["rank"].update(
            order="desc" if direction == "bottom" else "asc", percentile=percentile
        )
        return [stage]
    if m := re.fullmatch(rf"(median|standard deviation of) ({STATISTIC})", body):
        stat = METRICS[m[2].split()[0]]
        key = ("median_" if m[1] == "median" else "sd_") + stat
        return build([key, "avg_" + stat], key)
    if m := re.fullmatch(rf"({STATISTIC}) percentiles?( per team| within each team)?", body):
        col = _metric(m[1])
        within = ["team"] if m[2] else []
        row = _sample(
            me,
            calendar,
            [col],
            minimum,
            steps=steps,
            rank=_rank(direction, count, col, within=within, percentile=True),
        )
        row["by"] += within
        return [row]
    if m := re.fullmatch(
        rf"({STATISTIC}) (above|vs|versus) (?:the )?"
        r"(league average|personal average|personal baseline)"
        r"(?: (?:in |during )?weight(?:ed)? by (games|attempts)(?: played)?)?",
        body,
    ):
        col = _metric(m[1])
        sample = _sample("sample", calendar, [col], minimum, steps=steps)
        op = dict(id="delta", op="difference", args=[f"sample.{col}", "baseline.average"])
        if m[3] == "league average":
            if col in ("ts_pct", "fta_rate"):
                raise Unsupported(
                    "Use pooled attempts for this league comparison, or ask for the league rate."
                )
            # Weight shot accuracy by attempts, never equally by player or by games.
            weight = {
                "fg_pct": "total_fga",
                "efg_pct": "total_fga",
                "fg3_pct": "total_fg3a",
                "ft_pct": "total_fta",
            }.get(col, "games")
            if m[4] and (m[4] == "games") != (weight == "games"):
                raise Clarification(
                    "League shooting rates use pooled attempts. Per-game averages use games."
                )
            if weight != "games":
                sample["measures"].append(weight)
            keys = [k for k in sample["by"] if k != "player"]
            baseline = dict(
                kind="summary",
                name="baseline",
                by=keys,
                source="sample",
                metrics=[
                    dict(id="average", op="mean", column=col, weight=weight),
                    dict(id=weight, op="sum", column=weight),
                ],
            )
        else:
            if m[4]:
                raise Clarification(
                    "Compare to the player's own full sample without a league weight."
                )
            if not steps:
                raise Clarification("Specify the selected games, for example wins or road games.")
            baseline = _sample("baseline", calendar, [col])
            keys = baseline["by"]
            op["args"][1] = f"baseline.{col}"
        having = [dict(column="delta", op="gt", value=0)] if m[2] == "above" else []
        return [
            sample,
            baseline,
            dict(
                name="relative",
                kind="match",
                left="sample",
                right="baseline",
                mode="benchmark",
                on=keys,
                compute=[op],
                having=having,
                rank=_rank(direction, count, "delta"),
            ),
        ]
    if m := re.fullmatch(
        rf"({STATISTIC}(?: (?:and )?{STATISTIC})*) by rest advantage"
        r"( and (?:result|outcome|venue))?( with subtotals)?",
        body,
    ):
        if direction:
            raise Unsupported("Rank the observed groups or show the full grid separately.")
        row = _sample(
            me,
            calendar,
            [_metric(stat) for stat in re.findall(rf"\b{STATISTIC}\b", m[1])],
            minimum,
            steps=steps,
            grid=True,
            bands=[dict(id="rest_band", stat="rest_advantage", cuts=[0, 1])],
            subtotals=["rest_band"] if m[3] else [],
        )
        if m[2]:
            # The minimum qualifies the player before splitting the grid.
            # Mutating the shared key list also changes the minimum's grain.
            row["by"] = [*row["by"], "venue" if "venue" in m[2] else "outcome"]
        return [row]
    return None


def _rating_group(grouping, direction, count, calendar):
    rating = "def_rating" if grouping == "defenses" else "off_rating"
    lower = (grouping == "defenses") == (direction == "top")
    return dict(
        name=grouping,
        kind="ratings",
        measures=[rating],
        **calendar,
        rank=dict(
            column=rating, order="asc" if lower else "desc", top=int(count), within=["season"]
        ),
    )


def _rated_opponents(text, notes, resolver):
    match = re.fullmatch(
        r"(?:(?:show |rank )?(.+?) )?(?:against|vs|versus) (?:the )?"
        r"(top|bottom) (\d+) (defenses|offenses)\b(.*)",
        text,
    )
    if not match:
        return None
    subject, direction, count, grouping, tail = match.groups()
    if not subject or re.search(r"\b(?:who|players|averaged|averaging)\b", subject):
        return None
    leaders = re.search(r"\bleaders?\b", subject + tail)
    tail = re.sub(r"\bleaders?\b", "", tail)
    subject = re.sub(r"\bleaders?\b", "", subject).strip()
    name, stat = subject, None
    if m := re.fullmatch(rf"(?:(.+?) )?({STATISTIC}|stats)", subject):
        name, stat = m.groups()
    if leaders and name or not name and not stat:
        raise Clarification("Which players and statistic should be ranked?")
    rest, calendar, minimum = _scope(tail, notes)
    if rest or calendar.pop("start_date") or calendar.pop("end_date"):
        raise Unsupported("Use complete seasons for final opponent ratings.")
    peers = _rating_group(grouping, direction, count, calendar)
    columns = (
        [_metric(stat)] if stat and stat != "stats" else ["avg_pts", "avg_reb", "avg_ast", "fg_pct"]
    )
    by = ["player", "season"] if calendar.get("end_season") else ["player"]
    sample = _sample(
        "against",
        calendar,
        columns,
        minimum,
        by=by,
        player_ids=[_identity(name, resolver)] if name else None,
        member=dict(stage=grouping, on=dict(season="season", opponent="team")),
        rank=None if name else dict(column=columns[0], order="desc"),
    )
    notes.append("Using final team ratings per 100 possessions in each season, including ties.")
    return [peers, sample]


def _opponent_set(text, notes):
    """Break up season-count, rating and game thresholds before parsing calendar words."""
    condition = rf"(?:(?:at least )?\d+(?:\.\d+)?\+? {STATISTIC})"
    text = re.sub(r"\b(?:versus)\b", "vs", text)
    text = re.sub(
        r"\b(\d+) (best|worst) (defenses|offenses)\b",
        lambda m: ("top" if m[2] == "best" else "bottom") + " " + m[1] + " " + m[3],
        text,
    )
    text = re.sub(r"\b(\d+) or more seasons\b", r"at least \1 seasons", text)
    text = re.sub(r"\beach season$", "per season", text)
    if re.search(r"\b(?:per|a) game (?:vs|against)\b", text):
        text = re.sub(r"\bput up\b", "averaged", text)
        text = text.replace(" a game ", " per game ")
    m = re.fullmatch(
        rf"(?:who|which players|players) (?:averaged|average|averaging) "
        rf"({condition}(?: and {condition})*) (?:against|vs) (?:the )?"
        r"(top|bottom) (\d+) (defenses|offenses)"
        r"(?: in (?:at least )?(\d+)\+? seasons?)? *(.*)",
        text,
    )
    if not m:
        return None
    conditions, direction, count, grouping, n_seasons, tail = m.groups()
    filters = []
    measures = []
    for phrase in conditions.split(" and "):
        minimum, stat = phrase.removeprefix("at least ").split(" ", 1)
        col = _metric(stat)
        if not col.startswith("avg_"):
            raise Unsupported("Specify player averages per game for this opponent comparison.")
        measures.append(col)
        filters.append(dict(column=col, op="ge", value=float(minimum.removesuffix("+"))))
    words, calendar, minimum = _scope(tail.removesuffix(" per season"), notes)
    if words or calendar.pop("start_date") or calendar.pop("end_date"):
        raise Unsupported("Use complete seasons for final opponent rankings.")
    peers = _rating_group(grouping, direction, count, calendar)
    by = ["player", "season"]
    seasons = _sample(
        "qualifiers",
        calendar,
        measures,
        by=by,
        minimums=[dict(stat="games", minimum=minimum, by=by)],
        member=dict(stage=grouping, on=dict(season="season", opponent="team")),
        having=filters,
    )
    if not n_seasons:
        return [peers, seasons]
    return [
        peers,
        seasons,
        dict(
            name="players",
            kind="summary",
            source="qualifiers",
            by=["player"],
            metrics=[dict(id="seasons", op="distinct", column="season")],
            having=[dict(column="seasons", op="ge", value=int(n_seasons))],
            rank=dict(column="seasons", order="desc"),
        ),
    ]


def _named(stages):
    # One named subject in a single study is a lookup. The implicit order
    # for league boards would otherwise suggest a first-place finish.
    rank = stages[-1].get("rank")
    if (
        rank
        and not rank.get("top")
        and not rank.get("percentile")
        and stages[0].get("by") == ["player"]
    ):
        del stages[-1]["rank"]
    return stages


def _season_pair(text, notes, resolver):
    """Two explicit endpoints are independent samples, never an intervening range."""
    from nbatools.interpretation.stat_lines import named_columns

    seasons = re.findall(rf"\b{SEASON}\b", text)
    if len(seasons) != 2:
        return None
    link = r"vs|versus|compared (?:with|to)"
    if text.startswith("compare "):
        link += "|and|to"
    # Only remove a connector that introduces the second season.
    match = re.search(rf"\b(?:{link}) (?:in )?{seasons[1]}\b", text)
    if not match or match.start() < text.find(seasons[0]):
        return None
    if seasons[0] == seasons[1]:
        raise Clarification("Choose two different seasons.")
    words = text[: match.start()] + " " + text[match.end() :]
    words = re.sub(rf"\b(?:(?:in|from|between) )?{seasons[0]}\b", " ", words)
    words, minimum = extract_game_floor(words)
    words = " ".join(words.removeprefix("compare ").split())
    m = re.fullmatch(
        rf"(.+?) ((?:(?:total|average) )?{STATISTIC}|stats|statistics)"
        r"(?: (?:in )?(?:the )?(regular season|playoffs?|postseason))?",
        words,
    )
    if m:
        name, stat, competition = m.groups()
    else:
        name = re.sub(r" (?:in )?(?:the )?(regular season|playoffs?|postseason)$", "", words)
        if not name or not resolver(name):
            return None
        competition = words[len(name) :].strip()
        stat = "stats"
        notes.append("Comparing season averages and pooled shooting percentages.")
    if stat in {"stats", "statistics"}:
        columns = named_columns(
            "", ["pts", "reb", "ast", "stl", "blk", "tov", "fg_pct", "fg3_pct", "ft_pct"]
        )
    else:
        columns = named_columns(stat, [])
    player = _identity(name, resolver)
    samples = []
    for label, season in zip(("before", "after"), seasons):
        _, calendar = extract_calendar(
            season + " " + (competition or ""), notes if not samples else [], []
        )
        samples.append(_sample(label, calendar, columns, minimum, player_ids=[player]))
    return _pair(*samples, columns[0], "difference", None)


def _named_comparison(text, notes, resolver):
    """Keep the identity on both sides and the baseline in the second operand."""
    text = re.sub(r"^(?:what (?:was|is)|show(?: me)?|compare) ", "", text)
    if m := re.fullmatch(
        r"(.+?) ((?:percent(?:age)? change|difference|ratio|gain|increase) in .+)",
        text,
    ):
        name, phrase = m.groups()
    elif m := re.fullmatch(
        rf"(.+?) ({STATISTIC}) (percent(?:age)? change|difference|ratio|gain|increase|change)"
        r" (from .+)",
        text,
    ):
        name, stat, mode, span = m.groups()
        phrase = f"{'difference' if mode == 'change' else mode} in {stat} {span}"
    else:
        return None
    stages = _comparison(phrase, notes)
    if not stages:
        return None
    player = _identity(name, resolver)
    for stage in stages[:2]:
        stage["player_ids"] = [player]
    return _named(stages)


_NAMED_EXPR = (
    rf"(?:median {STATISTIC}|standard deviation of {STATISTIC}|"
    rf"{STAT} to {STAT} ratio|"
    rf"{STAT} per (?:\d+ )?minutes?|(?:pts |scoring )?share of team (?:pts|scoring)|"
    rf"(?:pts|scoring) share|{STATISTIC} (?:vs|versus|above) "
    r"(?:the )?(?:league average|personal (?:average|baseline)))"
)
_OUTCOME = rf"(?: (?:in )?(?:{SPLIT}))?"
_MEASURE_FOR_PLAYER = re.compile(rf"({_NAMED_EXPR}) for (.+?)({_OUTCOME})")
_PLAYER_THEN_MEASURE = re.compile(rf"(.+?) ({_NAMED_EXPR}{_OUTCOME})")


def _named_measure(words, calendar, minimum, resolver):
    """Restrict a named calculation without narrowing the benchmark population."""
    words = re.sub(r"^(?:what (?:are|is|was|were)|what's|show(?: me)?|compare) ", "", words)
    words = re.sub(
        rf"^(?:how many )?({STAT}) ((?:did|does) .+? (?:average|have|score|record)) "
        r"(per (?:\d+ )?minutes?)$",
        r"\1 \3 \2",
        words,
    )
    words = re.sub(r"^(pts per (?:\d+ )?minutes?) (?:did|does) (.+?) score$", r"\1 for \2", words)
    words = re.sub(r" (?:did|does) (.+?) (?:average|have|record)$", r" for \1", words)
    words = re.sub(
        rf"\b({STATISTIC}) (?:in )?({SPLIT}) (vs|versus) (?:his |their )?"
        r"(personal (?:average|baseline)|league average)$",
        r"\1 \3 \4 in \2",
        words,
    )
    words = re.sub(
        r"\b(?:his|their) (?:personal|season) (average|baseline)\b", r"personal \1", words
    )
    words = re.sub(r"\b(?:pts|scoring) share of team (?:pts|scoring)\b", "pts share", words)
    if m := re.fullmatch(
        rf"(?:did |does )?(.+?) (?:averages?|averaged|averaging) (?:a )?"
        rf"(double_double|triple_double)({_OUTCOME})",
        words,
    ):
        name, body = m[1], "players averaged a " + m[2] + m[3]
    elif m := re.fullmatch(
        rf"(median {STATISTIC}|standard deviation of {STATISTIC}) (.+?)({_OUTCOME})", words
    ):
        name, body = m[2].removeprefix("for "), m[1] + m[3]
    elif m := _MEASURE_FOR_PLAYER.fullmatch(words):
        name, body = m[2], m[1] + m[3]
    elif m := _PLAYER_THEN_MEASURE.fullmatch(words):
        name, body = m[1], m[2]
    else:
        return None
    if name in ("players", "all players", "who", "rank", "the"):
        return None
    if "ratio" in body and re.search(
        r"\b(?:who|which|players?|leaders?|leaderboard|top|bottom|led|leads)\b", name
    ):
        # A roster or ranking clause belongs to the general subject parser.
        return None
    stages = _metrics(body, calendar, minimum)
    if not stages:
        return None
    player = _identity(name, resolver)
    if len(stages) == 3 and stages[1]["kind"] == "summary":
        # A copy of the same *unrestricted* sample feeds the league summary.
        pool = stages[0] | dict(name="population")
        stages[1]["source"] = "population"
        stages.insert(1, pool)
    for stage in stages:
        if stage["kind"] == "games" and stage["name"] != "population":
            stage["player_ids"] = [player]
    return _named(stages)


def _opponent_absence(words, calendar, minimum, resolver, notes):
    """Keep the club and the participant's side on both comparison samples."""
    from nbatools.data.identity.entity_resolution import resolve_team
    from nbatools.data.identity.teammates import participant_sides
    from nbatools.interpretation.language import player_id
    from nbatools.interpretation.subjects import club_id

    prefix = rf"(?:compare )?(.+?) ({STATISTIC}) (?:in games )?(?:against|facing|vs) (.+?) "
    tail = r"(?: (?:in )?(wins|losses))?"
    baseline = "played"
    against_team = re.fullmatch(prefix + r"with (?:and|vs|versus) without (.+?)" + tail, words)
    if against_team:
        subject, stat, club, other, outcome = against_team.groups()
        if resolve_team(subject.removeprefix("the ")).is_confident:
            return None
        repeated = None
    elif match := re.fullmatch(
        prefix + r"(?:vs|versus|compared (?:to|with)) (?:games )?(?:when|where) (.+?) "
        r"(?:was|is) out" + tail,
        words,
    ):
        subject, stat, first, repeated, outcome = match.groups()
        if test := re.fullmatch(r"(.+?) when (.+?) (?:played|plays)", first):
            club, other = test.groups()
        elif test := re.fullmatch(r"(.+?) (?:in )?all (?:games|meetings)", first):
            club, other, repeated = test[1], repeated, None
            baseline = "all_meetings"
        elif resolve_team(first.removeprefix("the ")).is_confident:
            raise Clarification(
                "Compare verified absences with all meetings or only games the opponent played?"
            )
        else:
            club, other = None, first
    else:
        return None
    side = "opponent"
    role = re.match(r"^(opponent|teammate) ", other)
    if role:
        side = "team" if role[1] == "teammate" else "opponent"
        other = other[role.end() :]
    player, participant = _identity(subject, resolver), _identity(other, resolver)
    if player == participant or (
        repeated
        and repeated not in {"that opponent", "the opponent", "he"}
        and participant != _identity(repeated, resolver)
    ):
        raise Clarification("Name one scorer and the same participant for both samples.")
    if club:
        team = resolve_team(club.removeprefix("the "))
        if not team.is_confident:
            if against_team:
                return None
            raise Clarification("Which opposing team should both samples use?")
        if not role:
            sides = set()
            if resolver is player_id and not calendar.get("end_season"):
                sides = participant_sides(
                    participant,
                    calendar["season"],
                    calendar["season_type"],
                    player=player,
                    team=None,
                    opponents=[team.resolved],
                )
            if against_team and sides != {"opponent"}:
                # Preserve the ordinary teammate split and its non-appearance definition.
                return None
            if len(sides) != 1:
                raise Clarification("Is the other player a teammate or an opponent?")
            side = sides.pop()
        team_id = club_id(club, calendar["season"], calendar.get("end_season"), notes)
        calendar = calendar | dict(opponent_ids=[team_id])
    elif side == "team":
        raise Clarification("Is the named player a teammate or an opponent?")
    column = _metric(stat)

    def sample(name, state):
        steps = [dict(player_id=participant, side=side, state=state)] if state else []
        return _sample(
            name,
            calendar,
            [column],
            minimum,
            player_ids=[player],
            steps=steps + _filter(outcome),
        )

    scope = "opposing" if side == "opponent" else "same team’s"
    label = "All meetings" if baseline == "all_meetings" else "Played"
    notes.append(f"{label} minus out. Out requires a verified absence on the {scope} roster.")
    reference = sample(baseline, "with" if baseline == "played" else None)
    return _pair(sample("out", "missed"), reference, column, "difference", None)


def _league(words, calendar, minimum, notes):
    """A pooled rate or an average over appearances, never a ranked player list."""
    m = re.fullmatch(
        rf"(?:(?:show(?: me)?|what (?:is|was)) )?(?:the )?(?:nba )?league average "
        rf"(?:(team|player) )?({STATISTIC})(?: (?:in )?({SPLIT}))?",
        words,
    )
    if not m:
        return None
    if minimum != 1:
        raise Clarification("Apply the minimum to individual players or the entire league?")
    if m[2] in {"pace", "off_rating", "def_rating", "net_rating"}:
        if m[1] == "player" or m[3] or calendar.get("start_date") or calendar.get("end_date"):
            raise Unsupported("Use whole team seasons for league rating averages.")
        column = m[2]
        scope = {k: v for k, v in calendar.items() if k not in ("start_date", "end_date")}
        ratings = dict(name="clubs", kind="ratings", measures=[column], **scope)
        league = dict(
            name="league",
            kind="summary",
            source="clubs",
            by=["season"],
            metrics=[dict(id=column, op="mean", column=column, weight="equal")],
        )
        notes.append("Each team has equal weight, using its reported full-season value.")
        return StudyRequest(version="2", stages=[ratings, league]), tuple(notes)
    column = GAME_MEASURES[_metric(m[2])]
    if column.calculation not in {"average", "rate"}:
        raise Clarification("Choose an average or rate for the league sample.")
    subject = m[1] or "player"
    if column.calculation == "rate":
        notes.append("Pooled over all qualifying " + subject + " games using combined totals.")
    else:
        notes.append(
            "Each qualifying "
            + ("team game" if subject == "team" else "player appearance")
            + " has equal weight."
        )
    return PlayerGameRequest(
        **calendar,
        subject=subject,
        group_by="all",
        metric=column.metric,
        calculation=column.calculation,
        steps=_filter(m[3]),
    ), tuple(notes)


def team_history(text, resolver):
    """Group actual appearances by franchise, keeping separate stints together."""
    header = re.match(
        r"^(how many|which|what|list|show)(?: the)? (?:different |distinct |unique )?"
        r"(teams?|clubs?|franchises?|seasons?) ",
        text,
    )
    if not header:
        return None
    relation = (
        r"(?:play(?:ed)?(?: (?:for|with|on|against))?|appear(?:ed)? (?:for|with|on)|"
        r"face[ds]?|beat|defeat(?:ed)?|lose to|lost to)"
    )
    clause = text[header.end() :]
    if header[2].startswith("season") and header[1] != "how many":
        return None
    if not re.search(rf"\b{relation}\b", clause):
        return None
    notes = []
    historical = header[2].endswith("s") and not clause.startswith("does ")
    words, calendar = extract_calendar(clause, notes, [], historical=historical)
    match = re.fullmatch(
        rf"(?:has |have |did |does )?(.+?) ({relation})"
        r"(?: (?:during|in|over|across)(?: his| their| the)?)?",
        words,
    )
    if not match:
        # Leave ordinary team comparisons with an explicit opposing team
        # to the main grammar. Don't turn a count of clubs into appearances.
        if header[1] == "how many" and re.search(r"\bplay(?:ed)? (?:for|against|on)\b", words):
            raise Clarification("Which franchises and seasons should be counted?")
        return None
    from nbatools.data.identity.entity_resolution import resolve_team
    from nbatools.interpretation.subjects import club_id

    name, action = match[1].removeprefix("the "), match[2]
    if header[2].startswith("season"):
        if action not in {"play", "played"}:
            raise Clarification("Whose seasons with an appearance should be counted?")
        side = "season"
    else:
        side = "team" if action.endswith((" for", " with", " on")) else "opponent"
    if side != "team" and resolve_team(name).is_confident:
        subject = "team"
        team = club_id(name, calendar["season"], calendar["end_season"], notes)
        ids = {"team_ids": [team]}
    else:
        subject = "player"
        ids = {"player_ids": [_identity(name, resolver)]}
    steps = []
    if action in {"beat", "defeat", "defeated", "lost to", "lose to"}:
        steps = [dict(wl="L" if action.endswith(" to") else "W")]
    clubs = _sample(
        "clubs", calendar, ["games"], subject=subject, by=[subject, side], steps=steps, **ids
    )
    if header[2] in {"team", "franchise", "club"} and clause.startswith("does ") and side == "team":
        clubs["rank"] = dict(column="last_date", order="desc", top=1)
        notes.append("Showing the latest verified appearance, which may predate a roster change.")
    stages = [clubs]
    if side == "season":
        clubs["name"] = "appearances"
        notes.append("Each covered season with a verified appearance counts once.")
    else:
        notes.append("Each franchise counts once, using appearances in the covered seasons.")
    if header[1] == "how many":
        label = "seasons" if side == "season" else "teams"
        stages.append(distinct_count(clubs["name"], side, by=[subject], label=label))
    try:
        return StudyRequest(version="2", stages=stages), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Which player's teams and seasons should be counted?") from exc


def study_line(text, resolver):
    """Only claim a whole analysis. Specialized existing syntax stays on its prior path."""
    from nbatools.interpretation.records import record_line
    from nbatools.interpretation.samples import sample_question

    if result := sample_question(text, resolver):
        return result

    if result := record_line(text, resolver):
        return result
    if not re.search(
        r"\b(?:share|per (?:\d+ )?minutes?|median|consistent|standard deviation|"
        r"percentiles?|league average|personal (?:average|baseline)|season average|"
        rf"(?:compare .+ |{SEASON} .*?)(?:vs|versus|and|compared|to) (?:in )?{SEASON}|"
        r"gains?|increases?|drops?|declines?|decreases?|difference|change|ratio|"
        r"rest advantage|improvements?|went up|"
        r"improved|increased|raised|rose|regular season.*(?:playoffs?|postseason)|"
        r"averaged more .+ than|(?:playoffs?|postseason).*regular season|"
        r"(?:against|facing|vs) .+ with (?:and|vs|versus) without|"
        r"(?:double|triple) double[s]?|(?:was|is) out|averag(?:e|ed|ing) .+ or|head to "
        r"head|defenses|offenses|stretch|appearances?|running|reach|reaching|team "
        r"games|team (?:first|last)|career games?|calendar days|reached|hit|crossing|crossed|"
        r"(?:before|through|after|from) "
        r"\d+ (?:points?|assists?|rebounds?|pts|ast|reb))\b",
        text,
    ):
        return None
    from nbatools.interpretation.history import history_line

    notes = []
    canonical = analysis_words(canonicalize(text))
    try:
        stages = (
            history_line(canonical, notes, resolver)
            or _opponent_set(canonical, notes)
            or _rated_opponents(canonical, notes, resolver)
            or _comparison(canonical, notes)
            or _season_pair(canonical, notes, resolver)
            or _named_comparison(canonical, notes, resolver)
        )
        if stages is None:
            words, calendar, minimum = _scope(canonical, notes)
            if re.search(r"\baverag(?:e|ed|es|ing) (?:a )?(?:double|triple)_double\b", words):
                words, calendar = _milestone_scope(words, calendar, notes)
                number = "two" if "double_double" in words else "three"
                notes.append(
                    Note(
                        "qualifications",
                        f"At least 10 per game in {number} of points, rebounds, assists, steals "
                        f"and blocks, across at least {minimum} qualifying "
                        + ("appearance." if minimum == 1 else "appearances."),
                    )
                )
            if league := _league(words, calendar, minimum, notes):
                return league
            if m := re.fullmatch(
                r"(?:compare )?(.+?) (?:and|vs|versus) (.+?)(?: stats| statistics)? head to head",
                words,
            ):
                if re.search(r"\bhow many (?:games|times)\b", words):
                    return None
                if any(re.search(r"\b(?:and|vs|versus|against)\b", name) for name in m.groups()):
                    raise Clarification("Which two players should be compared head to head?")
                players = [_identity(name, resolver) for name in m.groups()]
                stages = [
                    _sample(
                        "meetings",
                        calendar,
                        ["avg_pts", "avg_reb", "avg_ast", "fg_pct"],
                        minimum,
                        player_ids=players,
                        opposed=True,
                    )
                ]
            else:
                stages = (
                    _opponent_absence(words, calendar, minimum, resolver, notes)
                    or _grouped_cutoffs(words, calendar, minimum)
                    or _metrics(words, calendar, minimum)
                    or _named_measure(words, calendar, minimum, resolver)
                )
        if stages:
            if any(s.get("grid") and s.get("minimums") for s in stages):
                notes.append(
                    "This grid tests the games minimum per player before splitting into rest bands."
                )
            return StudyRequest(version="2", stages=stages), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Check the columns, season, minimums and sample keys.") from exc
    return None
