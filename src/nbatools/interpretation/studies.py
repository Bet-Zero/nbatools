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
RANK = r"(?:(top|bottom) (\d+) (?:players? )?(?:by )?)?"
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
    text = re.sub(r"\b(?:in|during|for|with|the|of|over|across|by|from|at)\b(?= *$)", " ", text)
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
        tail = re.sub(r"(?<=games) (?:in )?each(?: period)?\b", " ", tail)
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
    if body in (
        "share of team pts",
        "pts share",
        "share of team scoring",
        "scoring share",
        "pts as a share of team pts",
    ):
        return build(
            ["total_pts", "total_team_pts"],
            "share",
            compute=[dict(id="share", op="share", args=["total_pts", "total_team_pts"])],
        )
    if m := re.fullmatch(rf"({STAT}) per (?:(\d+) )?minutes?", body):
        total = "total_" + METRICS[m[1]]
        rate = [dict(id="per_minute", op="per_minute", args=[total, "total_minutes"])]
        if m[2]:
            rate.append(dict(id="scaled", op="product", args=["per_minute", int(m[2])]))
        return build([total, "total_minutes"], rate[-1]["id"], compute=rate)
    if m := re.fullmatch(
        rf"(median|standard deviation of|most consistent) ({STATISTIC})(?: by standard deviation)?",
        body,
    ):
        stat = METRICS[m[2].split()[0]]
        key = ("median_" if m[1] == "median" else "sd_") + stat
        return build(["avg_" + stat, key], key, "asc" if m[1] == "most consistent" else "desc")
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
        if col in ("fg_pct", "ft_pct", "fg3_pct", "ts_pct", "efg_pct", "fta_rate"):
            raise Unsupported("Specify an attempt basis or equal weighting for a league rate.")
        sample = _sample("sample", calendar, [col], minimum, steps=steps)
        op = dict(id="delta", op="difference", args=[f"sample.{col}", "baseline.average"])
        if m[3] == "league average":
            keys = [k for k in sample["by"] if k != "player"]
            baseline = dict(
                kind="summary",
                name="baseline",
                by=keys,
                source="sample",
                metrics=[dict(id="average", op="mean", column=col, weight="games")],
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
        r"percentiles?|league average|personal (?:average|baseline)|"
        r"gains?|increases?|difference|change|ratio|rest advantage|"
        r"triple double|head to "
        r"head|defenses|offenses|stretch|appearances?|running|reach|reaching|team "
        r"games|team (?:first|last)|career games?|calendar days|reached|hit|(?:before|through|after|from) "
        r"\d+ (?:points?|assists?|rebounds?|pts|ast|reb))\b",
        text,
    ):
        return None
    from nbatools.interpretation.history import history_line

    notes = []
    canonical = canonicalize(text)
    try:
        stages = (
            history_line(canonical, notes, resolver)
            or _opponent_set(canonical, notes)
            or _comparison(canonical, notes)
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
                stages = _metrics(words, calendar, minimum)
        if stages:
            return StudyRequest(version="2", stages=stages), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Check the columns, season, minimums and sample keys.") from exc
    return None
