"""A small grammar translating comparison and calculation clauses into named stages."""

import re

from pydantic import ValidationError

from nbatools.engine.models import PlayerGameRequest
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.context import _PERIOD, _PERIODS
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.measures import METRICS, STAT, canonicalize, extract_game_floor
from nbatools.statistics.studies import GAME_MEASURES

STATISTIC = rf"(?:{STAT})(?: per game)?"
SEASON = r"(?:19|20)\d\d-\d\d"
SPLIT = r"home|away|road|wins|losses"
PERIOD_WORDS = "|".join(_PERIODS.values())
RANK = r"(?:(top|bottom) (\d+) (?:players? )?(?:(?:by|in|for) )?)?"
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
    pid = resolver(words)
    if type(pid) is not int:
        raise Clarification("Please give a full player name or choose the player in the builder.")
    return pid


def _pair(left, right, stat, mode, rank, keep=None):
    a, b = left["name"], right["name"]
    having = []
    if mode == "gain":
        having.append(dict(column="gain", op="gt", value=0))
    if keep:
        having.append(dict(column=f"{b}.{keep}", op="ge", value=f"{a}.{keep}"))
    op = {"relative": "change", "ratio": "ratio"}.get(mode, "difference")
    return [
        left,
        right,
        dict(
            kind="match",
            name="comparison",
            left=a,
            right=b,
            on=left["by"],
            compute=[dict(id=mode, op=op, args=[f"{b}.{stat}", f"{a}.{stat}"])],
            having=having,
            rank=rank,
        ),
    ]


def _comparison_words(text):
    """Reorder complete comparison clauses, keeping both samples and their floors intact."""
    post = r"(?:playoffs?|postseason)"
    regular = r"(?:the )?regular season"
    against = r"(?:vs|versus|compared (?:with|to)|and)"
    text = re.sub(
        rf"^(?:who|which players?) averaged more ({STATISTIC}) in (?:the )?({post}|{SPLIT}) "
        rf"than (?:in )?(?:the )?(regular season|{SPLIT})\b",
        r"gains in \1 from \3 to \2",
        text,
    )
    text = re.sub(
        rf"^(?:which )?(\d+) players (?:made|had) (?:the )?(?:largest|biggest) "
        rf"(?:gains|increases) in ({STATISTIC}) in (?:the )?{post} {against} {regular}\b",
        r"top \1 gains in \2 from regular season to playoffs",
        text,
    )
    text = re.sub(
        rf"^(?:what (?:was|is) (?:the )?)?change in (.+?) ({STATISTIC}) from ",
        r"\1 difference in \2 from ",
        text,
    )
    text = re.sub(
        rf"^(.+?) {regular} {against} (?:the )?{post} ({STATISTIC})\b",
        r"\1 difference in \2 from regular season to playoffs",
        text,
    )
    text = re.sub(
        rf"^(.+?) ({STATISTIC}) (?:in )?{regular} {against} (?:the )?{post}\b",
        r"\1 difference in \2 from regular season to playoffs",
        text,
    )
    if "regular season to playoffs" in text:
        text = re.sub(r"(\d+\+? regular season) and (?=\d+\+? playoff)", r"\1 games and ", text)
    return text


def _analysis_words(canonical):
    """Parse equivalent subject, ranking and comparison orders before reading the slots."""
    text = re.sub(r"\b(as measured by|measured by|using)\b(?= standard deviation)", "by", canonical)
    text = re.sub(r"^(?:who (?:are|were)|which players (?:are|were)) (?:the )?", "", text)
    text = re.sub(r"^(?:rank )?(?:the )?players by ", "", text)
    text = re.sub(r"^how many (?=\w+ per (?:\d+ )?minutes?\b)", "", text)
    text = re.sub(
        rf"^(?:who|which player) (?:had|has|recorded|averaged) (?:the )?"
        rf"(?:most|highest) (?={STAT} per (?:\d+ )?minutes?\b)",
        "top 1 ",
        text,
    )
    text = re.sub(r"^break down ", "", text)
    text = re.sub(r"\b(?:include|including) subtotals\b", "with subtotals", text)
    text = re.sub(
        r"\b(?:wins or losses|wins and losses)\b(?= (?:with subtotals|in \d{4}))", "outcome", text
    )
    text = re.sub(r"\b(and|or) result\b", r"\1 outcome", text)
    text = re.sub(
        r"\b(?:put up|had|posted) (?:a )?triple_double averages?\b",
        "averaged a triple_double",
        text,
    )
    text = re.sub(
        r"^(?:who|which player) (?:accounted for|had|posted|scored) (?:the )?"
        r"(?:largest|highest|greatest) share\b",
        "top 1 by share",
        text,
    )
    text = re.sub(
        rf"^(?:who|which players) (?:beat|exceeded|topped) (?:the )?league average ({STATISTIC})\b",
        r"\1 above league average",
        text,
    )
    text = re.sub(
        rf"^(?:who|which player) averaged (?:the )?most ({STATISTIC}) (?:above|over) "
        r"(?:his|their) (?:own )?(?:season|personal) average\b",
        r"top 1 \1 above personal baseline",
        text,
    )
    text = re.sub(
        rf"^whose ({STATISTIC}) (?:rose|improved|went up) (?:the )?most (?:in|at) "
        rf"({SPLIT}) (?:compared (?:with|to)|vs|versus) ({SPLIT})\b",
        r"top 1 gains in \1 from \3 to \2",
        text,
    )
    text = re.sub(
        rf"^((?:(?:top|bottom) \d+ )?)(?:in )?(?:playoff|postseason) ({STATISTIC}) "
        r"(?:improvement|gain|increase)s? (?:over|from|compared to) (?:the )?regular season\b",
        r"\1gains in \2 from regular season to playoffs",
        text,
    )
    text = (
        re.sub(r"\b(\d+) (?:games? )?in (?:the )?(postseason|playoffs)\b", r"\1 \2 games", text)
        if "regular season to playoffs" in text
        else text
    )
    text = re.sub(
        rf"^how much did (playoff|postseason|regular season) ({STATISTIC}) change from "
        rf"({PERIOD_WORDS}) to ({PERIOD_WORDS})\b",
        lambda m: (
            f"difference in {m[2]} from {m[3]} to {m[4]} in "
            + ("regular season" if m[1] == "regular season" else "playoffs")
        ),
        text,
    )
    return text


def _comparison(text, notes):
    words = re.fullmatch(
        RANK + rf"(?:who had the )?(biggest |largest |highest )?"
        rf"(gains?|increases?|difference|percent(?:age)? change|ratio) in ({STATISTIC}) "
        rf"from (?:the )?(regular season|{SPLIT}|{SEASON}|{PERIOD_WORDS}) to (?:the )?"
        rf"(playoffs?|postseason|{SPLIT}|{SEASON}|{PERIOD_WORDS})(.*)",
        text,
    )
    if not words:
        return None
    direction, count, superlative, term, stat, a, b, tail = words.groups()
    tail = re.sub(r"(?<=games) (?:in )?each(?: (?:sample|split|period))?\b", "", tail)
    mode = (
        "gain"
        if term.startswith(("gain", "increase"))
        else "relative"
        if term.startswith("percent")
        else term
    )
    if superlative and direction == "bottom":
        raise Clarification("Choose the highest or the lowest change.")
    rank = _rank(direction, count or ("1" if superlative else None), mode)
    col = _metric(stat)
    measures = [col]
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
    elif a == "regular season" and b in ("playoffs", "playoff", "postseason"):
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
            notes[:] = [n for n in notes if not n.startswith("Default season")]
            left = _sample("before", calendar | dict(season=a), measures, minimum)
            right = _sample("after", calendar | dict(season=b), measures, minimum)
        elif _filter(a) and _filter(b) and _filter(a) != _filter(b):
            left = _sample("before", calendar, measures, minimum, steps=_filter(a))
            right = _sample("after", calendar, measures, minimum, steps=_filter(b))
        else:
            raise Unsupported("Specify a competition pair, two seasons or two game conditions.")
    return _pair(left, right, col, mode, rank, keep)


def _metrics(words, calendar, minimum):
    words = re.sub(r"\b(?:in|during)\s+by standard deviation\b", "by standard deviation", words)
    words = re.sub(r"\b(?:in|during) with percentiles?\b", "with percentiles", words)
    m = re.fullmatch(RANK + r"(.+)", words)
    direction, count, body = m.groups()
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

    if re.fullmatch(
        r"(?:who|which players|players) (?:averaged|averaging|average) a triple_double", body
    ):
        stats = ["avg_" + k for k in ("pts", "reb", "ast", "stl", "blk")]
        tests = [dict(column=k, op="ge", value=10) for k in stats]
        return build(
            stats,
            "categories",
            compute=[dict(id="categories", op="count_if", tests=tests)],
            having=[dict(column="categories", op="ge", value=3)],
        )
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
    if m := re.fullmatch(rf"({STAT}) per (?:(\d+) )?minutes?", body):
        total = "total_" + METRICS[m[1]]
        rate = [dict(id="per_minute", op="per_minute", args=[total, "total_minutes"])]
        if m[2]:
            if not int(m[2]):
                raise Clarification("Choose a positive minute scale.")
            rate.append(dict(id="scaled", op="product", args=["per_minute", int(m[2])]))
        return build([total, "total_minutes"], rate[-1]["id"], compute=rate)
    if m := re.fullmatch(
        rf"median ({STATISTIC}) and (?:the )?standard deviation( with percentiles?)?",
        body,
    ):
        key = METRICS[m[1].split()[0]]
        middle = "median_" + key
        (stage,) = build(["avg_" + key, middle, "sd_" + key], middle)
        stage["rank"]["percentile"] = bool(m[2])
        return [stage]
    if "most consistent" in body and "standard deviation" not in body:
        raise Clarification(
            "How should consistency be measured? Specify standard deviation or another measure."
        )
    if m := re.fullmatch(
        rf"(median|standard deviation of|most consistent) ({STATISTIC})(?: by standard deviation)?",
        body,
    ):
        stat = METRICS[m[2].split()[0]]
        key = ("median_" if m[1] == "median" else "sd_") + stat
        return build([key, "avg_" + stat], key, "asc" if m[1] == "most consistent" else "desc")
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
        r"(league average|personal average|personal baseline)",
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
        rf"({STATISTIC}) by rest advantage( and (?:result|outcome|venue))?( with subtotals)?", body
    ):
        if direction:
            raise Unsupported("Rank the observed groups or show the full grid separately.")
        row = _sample(
            me,
            calendar,
            [_metric(m[1])],
            minimum,
            steps=steps,
            grid=True,
            bands=[dict(id="rest_band", stat="rest_advantage", cuts=[0, 1])],
            subtotals=["rest_band"] if m[3] else [],
        )
        if m[2]:
            row["by"].append("venue" if "venue" in m[2] else "outcome")
        return [row]
    return None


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
    rating = "def_rating" if grouping == "defenses" else "off_rating"
    lower = (grouping == "defenses") == (direction == "top")
    peers = dict(
        name=grouping,
        kind="ratings",
        measures=[rating],
        **calendar,
        rank=dict(
            column=rating, order="asc" if lower else "desc", top=int(count), within=["season"]
        ),
    )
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


def _named_measure(words, calendar, minimum, resolver):
    """Restrict a named calculation without narrowing the benchmark population."""
    words = re.sub(r"^(?:what (?:are|is|was|were)|what's|show(?: me)?|compare) ", "", words)
    words = re.sub(r" (?:did|does) (.+?) (?:average|have|record)$", r" for \1", words)
    words = re.sub(
        r"\b(?:his|their) (?:personal|season) (average|baseline)\b", r"personal \1", words
    )
    words = re.sub(r"\b(?:pts|scoring) share of team (?:pts|scoring)\b", "pts share", words)
    expr = (
        rf"(?:median {STATISTIC}|standard deviation of {STATISTIC}|"
        rf"{STAT} per (?:\d+ )?minutes?|(?:pts |scoring )?share of team (?:pts|scoring)|"
        rf"(?:pts|scoring) share|{STATISTIC} (?:vs|versus|above) "
        r"(?:the )?(?:league average|personal (?:average|baseline)))"
    )
    outcome = rf"(?: (?:in )?(?:{SPLIT}))?"
    if m := re.fullmatch(rf"({expr}) for (.+?)({outcome})", words):
        name, body = m[2], m[1] + m[3]
    elif m := re.fullmatch(rf"(.+?) ({expr}{outcome})", words):
        name, body = m[1], m[2]
    else:
        return None
    if name in ("players", "all players", "who", "rank", "the"):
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


def study_line(text, resolver):
    """Only claim a whole analysis. Specialized existing syntax stays on its prior path."""
    from nbatools.interpretation.records import record_line

    if result := record_line(text, resolver):
        return result
    if not re.search(
        r"\b(?:share|per (?:\d+ )?minutes?|median|consistent|standard deviation|"
        r"percentiles?|league average|personal (?:average|baseline)|season average|"
        r"gains?|increases?|difference|change|ratio|rest advantage|improvements?|went up|"
        r"improved|rose|regular season.*(?:playoffs?|postseason)|"
        r"averaged more .+ than|(?:playoffs?|postseason).*regular season|"
        r"triple double|head to "
        r"head|defenses|offenses|stretch|appearances?|running|reach|reaching|team "
        r"games|team (?:first|last)|career games?|calendar days|reached|hit|crossing|crossed|"
        r"(?:before|through|after|from) "
        r"\d+ (?:points?|assists?|rebounds?|pts|ast|reb))\b",
        text,
    ):
        return None
    from nbatools.interpretation.history import history_line

    notes = []
    canonical = _analysis_words(_comparison_words(canonicalize(text)))
    try:
        stages = (
            history_line(canonical, notes, resolver)
            or _opponent_set(canonical, notes)
            or _comparison(canonical, notes)
            or _named_comparison(canonical, notes, resolver)
        )
        if stages is None:
            words, calendar, minimum = _scope(canonical, notes)
            if league := _league(words, calendar, minimum, notes):
                return league
            if m := re.fullmatch(r"(?:compare )?(.+?) (?:and|vs|versus) (.+?) head to head", words):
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
                stages = _metrics(words, calendar, minimum) or _named_measure(
                    words, calendar, minimum, resolver
                )
        if stages:
            return StudyRequest(version="2", stages=stages), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Check the columns, season, minimums and sample keys.") from exc
    return None
