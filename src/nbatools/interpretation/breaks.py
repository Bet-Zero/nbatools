"""Compare the same measure on each side of a verified All-Star break."""

import re

from pydantic import ValidationError

from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.models import Location, Logic, PlayerGameRequest
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.language import Clarification, Unsupported, _clean
from nbatools.interpretation.measures import canonicalize
from nbatools.interpretation.plans import _minimums, _source, distinct_count
from nbatools.interpretation.research import apply_steps, grouped_sample
from nbatools.interpretation.studies import _filter, _pair
from nbatools.statistics.studies import GAME_MEASURES

_UP = r"improvements?|improved?|increases?|increased|gains?|jumps?|jumped"
_DOWN = r"declines?|declined|drops?|dropped|decreases?|decreased"
_DELTA = rf"(?:{_UP}|{_DOWN}|changes?|changed|difference)"
_SHOOTING = {"fg_pct": ("fgm", "fga"), "fg3_pct": ("fg3m", "fg3a"), "ft_pct": ("ftm", "fta")}


def _pooled(calendar, steps, columns, groups):
    if len(columns) == 1 and (not groups or columns[0] in {"ts_pct", "efg_pct"}):
        # Keep the engine's native true/effective shooting definitions.
        return PlayerGameRequest(
            **calendar,
            subject="team",
            group_by=tuple(groups) or "all",
            metric=columns[0],
            calculation="rate",
            steps=steps,
        )
    # Retain the underlying makes and attempts in the drill. Percentages
    # never use a mean of games, teams or individual shooting percentages.
    inputs = [stat for col in columns for stat in _SHOOTING[col]]
    return StudyRequest(
        version="2",
        stages=[
            dict(
                kind="games",
                name="sides",
                subject="team",
                by=list(dict.fromkeys(["team", *groups])),
                steps=steps,
                measures=["total_" + x for x in inputs],
                **calendar,
            ),
            dict(
                kind="summary",
                name="league",
                source="sides",
                by=groups,
                metrics=[dict(id=x, op="sum", column="total_" + x) for x in inputs],
                compute=[dict(id=k, op="ratio", args=list(_SHOOTING[k])) for k in columns],
            ),
        ],
    )


def shooting_words(text):
    text = re.sub(
        r"^how (?:did|does|do) (.+?) shoot from (?:the )?(three|3|deep|downtown|field|line)\b",
        lambda m: m[1] + " " + {"field": "fg%", "line": "ft%"}.get(m[2], "3p%"),
        text,
    )
    text = re.sub(r"^how (?:did|does|do) (.+?) shoot\b", r"\1 shooting percentages", text)
    text = re.sub(
        r"\b(three point|3 point|3pt|3p|free throw|field goal) (?:shooting )?percentages?\b",
        lambda m: {"free throw": "ft%", "field goal": "fg%"}.get(m[1], "3p%"),
        text,
    )
    text = re.sub(r"\btrue shooting percentage\b", "ts%", text)
    text = re.sub(r"\bshooting (?:percentages|splits)\b", "fg% and 3p% and ft%", text)
    return _clean(re.sub(r"\bshooting percentage\b", "fg%", text))


_LEAGUE = re.compile(r"\b(?:nba|league)(?: ?wide)?\b")
_BREAKDOWN = re.compile(
    r"\bby (season|team|month|day_of_week|calendar_month|day_type|venue|cup_stage|outcome)\b"
)


def league_shooting(text, steps, notes, *, split=False, arena=False):
    """Retain the entire league when adding a split, filter or location."""
    if not split and not _LEAGUE.search(text):
        return None
    if re.search(r"\b(?:rank|leaders?|best|worst|most|highest|lowest|top|bottom|players?)\b", text):
        return None
    text = re.sub(r"^(?:what (?:is|was|are|were) |show )?(?:the )?", "", text)
    defaults = []
    rest, calendar = extract_calendar(shooting_words(text), defaults, [])
    words = canonicalize(rest)
    words, designated = re.subn(r"\bhome (?:and|vs|versus) (?:away|road)\b", "by venue", words)
    words = re.sub(r"\b(?:in )?wins (?:and|vs|versus) losses\b", "by outcome", words)
    groups = ["arena"] if arena else []
    groups += [("weekday" if g == "day_of_week" else g) for g in _BREAKDOWN.findall(words)]
    if split:
        groups.append("all_star")
    words = _clean(_BREAKDOWN.sub(" ", words))
    words = re.sub(r" (?:in|for|during)$", "", words)
    words = re.sub(
        r"^(?:(?:nba )?league|nba)(?: ?wide)?(?: average)? "
        r"| (?:in|for|across) (?:the )?(?:nba|league)$",
        "",
        words,
    )
    filters = list(steps)
    if m := re.search(r" (?:in |on the )?(home|away|road|wins|losses)(?: games)?$", words):
        filters.extend(_filter(m[1]))
        words = words[: m.start()]
    if designated:
        filters.append(Logic(op="or", conditions=[Location(venue=v) for v in ("home", "away")]))
    columns = [x for x in words.split() if x != "and"]
    if not columns or any(k not in {*_SHOOTING, "ts_pct", "efg_pct"} for k in columns):
        return None
    if len(set(columns)) != len(columns) or len(set(groups)) != len(groups):
        raise Clarification("Choose each shooting percentage and breakdown once.")
    if len(columns) > 1 and set(columns) - _SHOOTING.keys():
        raise Clarification("Choose one advanced shooting rate or the FG%, 3P% and FT% split.")
    notes.append("League shooting percentages use combined team box totals within each group.")
    try:
        return _pooled(calendar, filters, columns, groups), (*defaults, *notes)
    except ValidationError as exc:
        raise Clarification(
            "Which breakdown should be used for the league shooting rates?"
        ) from exc


def break_words(text, notes):
    text = re.sub(r"\brecord for all teams\b", "team records", text)
    text = re.sub(r"\bwho (?:is|was|are|were) averaging\b", "players averaging", text)
    text = re.sub(
        r"\bplayers with (\d+(?:\.\d+)?\+) (ppg|apg|rpg)\b", r"players averaging \1 \2", text
    )
    text = re.sub(
        r"\b(averag(?:ing|ed|es|e) \d+(?:\.\d+)?) or more\b(?! than)",
        r"\1+",
        text,
    )
    text = re.sub(r"\b((?:min(?:imum)?(?: of)?|at least) \d+ games) played\b", r"\1", text)
    text, inferred = re.subn(
        r"\b(averag(?:ing|ed) (?:(?:at least|at most|over|under|more than|less than|exactly) )?"
        r"\d{1,2}(?:\.\d+)?\+?)(?=$| (?:in |during )?(?:(?:19|20)\d\d|this season|last season|"
        r"since|(?:with )?(?:min(?:imum)?|at least)|by season)\b)",
        r"\1 points",
        text,
    )
    if inferred:
        notes.append("Treating an unspecified scoring average as points per game.")
    return shooting_words(text)


def _qualify_both(source, steps, *, count):
    """Join qualifying identities, never the displayed top rows."""
    if (
        source.groups not in {(source.subject,), (source.subject, "season")}
        or source.analysis.top
        or set(source.analysis.within) - {"season"}
    ):
        raise Clarification("Compare separate leaderboards or qualify the same subjects twice?")
    common = _source(source)
    by = (source.subject, "season") if source.end_season else source.groups
    tests = source.analysis.model_dump(include={"measures", "having", "minimums"})
    for rule in tests["minimums"]:
        rule["by"] = by
    stages = [
        dict(
            name=side,
            kind="games",
            by=by,
            **common,
            **tests,
            steps=[*steps, *source.steps, dict(field="all_star", value=side)],
        )
        for side in ("before", "after")
    ]
    stages.append(dict(kind="match", name="both", left="before", right="after", on=by))
    if count:
        stages.append(distinct_count("both", source.subject, by=by[1:]))
    try:
        return StudyRequest(version="2", stages=stages)
    except ValidationError as exc:
        raise Unsupported("These conditions cannot be tested separately across the break.") from exc


def split(text, steps, notes, translate, *, together):
    text = re.sub(r"^(?:compare|show|list) (?:the )?", "", text)
    text = _clean(re.sub(r"\b(?:splits?|comparison)\b", " ", text))
    if result := league_shooting(text, steps, notes, split=True):
        return result
    rest, _ = extract_calendar(text, [], [])
    if not rest or rest in ("in", "for", "stats"):
        raise Clarification("Which player, team or statistic should be split at the break?")
    count = bool(together and re.match(r"^how many (?:players|teams) ", text))
    source, defaults = translate(text.removeprefix("how many ") if count else text)
    if together and isinstance(source, AnalysisRequest) and source.analysis.having:
        notes.append("Only subjects meeting all cutoffs before and after the same break qualify.")
        return _qualify_both(source, steps, count=count), (*defaults, *notes)
    if count:
        raise Clarification("Which cutoff must each subject reach on both sides of the break?")
    if (
        isinstance(source, PlayerGameRequest)
        and source.calculation == "games"
        and source.player_ids
        and not re.search(r"\b(?:games?|logs?)\b", text)
    ):
        source, defaults = translate(text + " stats")
    if (
        not isinstance(source, PlayerGameRequest)
        or source.sequence
        or source.matchup
        or (source.limit and not source.rank)
        or ("game" in source.groups and not source.rank)
    ):
        raise Clarification("Choose a single sample to split or rank changes after the break.")
    notes.append("Each side of the All-Star break has its own games and qualification minimums.")
    try:
        sample = apply_steps(grouped_sample(source, "all_star"), steps)
        return sample, (*defaults, *notes)
    except ValidationError as exc:
        raise Unsupported("The requested grouping cannot be split at the All-Star break.") from exc


def changes(text, steps, notes, side, translate):
    if side in ("pre", "before", "prior to", "until"):
        raise Clarification("Compare the post-break results with the pre-break results?")
    if re.search(r"\b(?:percent(?:age)? change|total|relative)\b", text):
        raise Clarification("Choose a per-game change or the point difference in a shooting rate.")
    if re.search(r"\b(?:defense|defensively|offense|offensively)\b", text):
        raise Clarification(
            "Compare points per game, points allowed per game or a specific rating?"
        )
    terms = re.findall(rf"\b({_DELTA})\b", text)
    if len(terms) != 1:
        raise Clarification("Which single statistic and direction should define the change?")
    direction = terms[0]
    mode = (
        "drop"
        if re.fullmatch(_DOWN, direction)
        else "gain"
        if re.fullmatch(_UP, direction)
        else "difference"
    )
    if mode == "difference" and re.search(r"\b(?:biggest|largest|greatest|most|top)\b", text):
        raise Clarification("Rank increases or declines? A signed change is after minus before.")
    limit = re.search(r"\btop (\d+)\b", text)
    text = re.sub(r"\btop \d+\b", " ", text, count=1)
    text = re.sub(
        r"^(?:(?:which|what|show|list|rank|who had|who has) )?(players?|teams?) "
        r"(?:(?:with|had|have|who had|that had) )?(?:the )?",
        r"\1 ",
        _clean(text),
    )
    text = re.sub(r"^who (?:had |has )?(?:the )?", "players ", text)
    text = re.sub(r"^(?:show |list |rank )?(?:the )?", "", text)
    text = re.sub(r"\b(?:biggest|greatest|largest|highest|most)\b", " ", text)
    text = re.sub(rf"\b{_DELTA}(?: (?:in|their|his|its))?\b", " ", text)
    text = re.sub(r"\b(?:scoring(?: average)?|points per game)\b", "ppg", text)
    text = re.sub(r"\brebounding(?: average)?\b", "rpg", text)
    text = re.sub(r"\bshooting percentage\b", "fg%", text)
    text = re.sub(r"\b(?:on |in )?(?:each|both) (?:sides?|halves)\b", " ", text)
    text = re.sub(r"\b(games|attempts) (?:each|apiece)\b", r"\1", text)
    text = _clean(re.sub(r"\b(?:from|of|the)(?= (?:19|20)\d\d\b|$)", " ", text))
    if not text:
        raise Clarification("Which measure should be compared on either side of the break?")
    source, defaults = translate(text)
    if (
        type(source) is not PlayerGameRequest
        or source.groups not in {(source.subject,), (source.subject, "season")}
        or source.matchup
        or source.limit
        or source.calculation not in {"average", "rate"}
    ):
        raise Clarification("Use one per-game statistic or shooting rate for the change.")
    col = next(
        (
            k
            for k, v in GAME_MEASURES.items()
            if (v.metric, v.calculation) == (source.metric, source.calculation)
        ),
        None,
    )
    if not col:
        raise Unsupported("Choose a box average or shooting rate for this comparison.")
    by = (source.subject, "season") if source.end_season else source.groups
    if source.end_season:
        notes.append("Each season is matched separately by player or team.")
    if source.metric in {"tov", "pf", "opp_pts"} and direction.startswith("improv"):
        mode = "drop"
    common = _source(source)

    # Both sides are grouped independently, then matched by identity.
    def stage(name):
        return dict(
            kind="games",
            name=name,
            measures=["games", col],
            by=by,
            steps=[
                *source.steps,
                *[s for s in steps if getattr(s, "field", None) != "all_star"],
                dict(field="all_star", value=name),
            ],
            minimums=_minimums(source, by),
            **common,
        )

    rank = dict(column=mode, order="desc", top=int(limit[1]) if limit else None)
    if source.end_season and "season" in source.groups:
        rank["within"] = ["season"]
        notes.append("Ranking changes separately within each season.")
    stages = _pair(stage("before"), stage("after"), col, mode, rank)
    notes.append(
        ("Decrease = before minus after." if mode == "drop" else "Change = after minus before.")
        + " Only subjects qualifying on both sides of the same break are compared."
    )
    if source.minimum <= 1:
        notes.append("No games minimum requested. One game on each side can qualify.")
    try:
        return StudyRequest(version="2", stages=stages), (*defaults, *notes)
    except ValidationError as exc:
        raise Unsupported("This measure and minimum cannot be matched across the break.") from exc
