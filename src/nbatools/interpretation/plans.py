"""Compose existing study operations when a flat sample has the wrong grain."""

import re

from nbatools.data.player_games import BOX
from nbatools.data.ratings import RATINGS
from nbatools.engine.models import PlayerGameRequest, Presence, walk_conditions
from nbatools.engine.study.models import Games, Match, StudyRequest
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.statistics.studies import GAME_MEASURES, SCORE_STATES


def _has_presence_split(request):
    if isinstance(request, PlayerGameRequest):
        return request.split_by_player is not None
    if len(request.stages) != 3:
        return False
    a, b, comparison = request.stages
    if not (
        isinstance(a, Games)
        and isinstance(b, Games)
        and isinstance(comparison, Match)
        and {comparison.left, comparison.right} == {a.name, b.name}
        and a.steps
        and b.steps
        and isinstance(a.steps[0], Presence)
        and isinstance(b.steps[0], Presence)
    ):
        return False
    # Require identical samples except for the named participant's state.
    x, y = a.steps[0], b.steps[0]
    return {x.state, y.state} == {"with", "missed"} and a.model_copy(
        update={"name": b.name, "steps": (x.model_copy(update={"state": y.state}), *a.steps[1:])}
    ) == b


def verify_meaning(text: str, request: PlayerGameRequest | StudyRequest) -> None:
    """Check material cues shared by the single-sample and specialized parsers.

    Each grammar consumes its own words and checks conflicting units. Check
    the resulting plan too, including predicates on either side of a window.
    """
    if isinstance(request, StudyRequest):
        sources = [s for s in request.stages if isinstance(s, Games)]
        groups = {key for s in sources for key in s.groups}
        windows = [s.window for s in sources if s.window]
    else:
        sources, groups, windows = [request], set(request.groups), []
    if not sources:
        return
    if re.match(r"^who (?:won|lost|wins|beat|defeated)\b", text) and not any(
        s.subject == "team" for s in sources
    ):
        raise Clarification("Which game or series do you mean, or are you ranking players by wins?")
    competitions = {s.season_type for s in sources}
    # "Against playoff teams" describes the opponent population.
    postseason = re.search(
        r"\b(?:playoffs?|postseason)\b(?! (?:teams?|entrants?|opponents?)\b)", text
    )
    if ("regular season" in text and "Regular Season" not in competitions) or (
        postseason and "Playoffs" not in competitions
    ):
        raise Clarification("Which competition should apply to each sample?")
    if re.search(r"\b(?:today|yesterday)\b", text) and not any(
        s.start_date or s.end_date for s in sources
    ):
        raise Clarification("Which game date should apply to this sample?")
    if re.search(r"\bwith (?:and|vs|versus) without\b", text) and not _has_presence_split(request):
        raise Clarification("Which player should define the with and without groups?")
    if (
        re.search(r"\b(?:career|season) (?:high|low)s?\b", text)
        and "game" not in groups
        and not (isinstance(request, PlayerGameRequest) and request.calculation in {"high", "low"})
    ):
        raise Clarification("Choose a statistic for the single-game high or low.")
    if re.search(r"\bfirst (?:\d+ )?(?:career )?(?:games?|appearances?)\b", text) and not any(
        w.mode == "first" for w in windows
    ):
        raise Clarification("Which games should be selected first?")
    for dimension in re.findall(
        r"\bby (month|venue|opponent(?! (?:ppg|points|scoring)\b)|role|season|round)\b", text
    ):
        if dimension not in groups:
            raise Clarification(f"Which sample should be grouped by {dimension}?")
    if re.search(r"\b(?:bench|starters?|reserves?)\b", text) and "role" not in groups:
        filters = [s.steps for s in sources] + [w.after for w in windows]
        if not any(
            getattr(c, "field", None) == "role"
            for steps in filters
            for c in walk_conditions(steps, include_players=True)
        ):
            raise Clarification("Which appearances should the starter or bench condition apply to?")


def _source(request):
    if request.sequence or request.split_by_player or request.basis != "game":
        raise Unsupported("This breakdown requires ordinary game or period boxes.")
    return request.model_dump(
        include={
            "season",
            "end_season",
            "season_type",
            "start_date",
            "end_date",
            "subject",
            "team_ids",
            "player_ids",
            "opponent_ids",
            "game_ids",
            "period",
        }
    )


def _rank(request, column):
    if request.rank:
        return dict(column=column, order=request.rank, top=request.limit)
    if request.limit:
        raise Clarification("Choose a ranking direction for the result limit.")


def distinct_count(source, column, *, by=(), label=None):
    """Count entities only after the source has qualified the right groups."""
    return dict(
        name="counts",
        kind="summary",
        source=source,
        by=by,
        metrics=[dict(id=label or column + "s", op="distinct", column=column)],
    )


def count_stat_lines(request, *, combine_seasons=False):
    """Test the existing stat line on each player or team before counting."""
    line = request.analysis
    if (
        request.groups not in {(request.subject,), (request.subject, "season")}
        or line.within
        or line.top
    ):
        raise Clarification("Count qualifying subjects across the sample or within each group?")
    if not line.having:
        raise Clarification("Which average or total must the players or teams reach?")
    sample = dict(
        **_source(request),
        name="qualifying",
        kind="games",
        by=request.groups,
        steps=request.steps,
        **line.model_dump(include={"measures", "minimums", "having"}),
    )
    by = () if combine_seasons else request.groups[1:]
    return StudyRequest(
        version="2", stages=[sample, distinct_count("qualifying", request.subject, by=by)]
    )


def _minimums(request, by, initial=()):
    minimums = list(initial)
    if request.minimum > 1:
        minimums.append(dict(stat="games", minimum=request.minimum, by=by))
    if request.min_attempts:
        from nbatools.engine.summary import ATTEMPTS

        minimums.append(dict(stat=ATTEMPTS[request.metric], minimum=request.min_attempts, by=by))
    return minimums


def league_position(request):
    """A named rank needs all peers through qualification and ranking."""
    if not isinstance(request, PlayerGameRequest):
        raise Unsupported("League positions require a single game sample or season rating.")
    subject = request.subject
    ids = request.team_ids if subject == "team" else request.player_ids
    if (
        not ids
        or len(ids) != 1
        or request.groups != (subject,)
        or subject == "player"
        and request.team_ids
        or request.limit
    ):
        raise Clarification("Which player or team should be ranked against the league?")
    if request.metric in RATINGS:
        source = _source(request)
        source.pop(subject + "_ids")
        rank = dict(order=request.rank, focus_id=ids[0])
        if (
            subject != "team"
            or request.steps
            or request.minimum > 1
            or any(v for k, v in source.items() if k not in {"season", "season_type", "subject"})
        ):
            raise Unsupported("League rating positions require one complete team season.")
        stage = dict(
            name="standings",
            kind="ratings",
            season=request.season,
            season_type=request.season_type,
            measures=[request.metric],
            rank=dict(**rank, column=request.metric, within=["season"]),
        )
        return StudyRequest(version="2", stages=[stage])
    return ranked_boxes(request, focus=ids[0])


def ranked_boxes(request, *, focus=None, within=None):
    """Apply each floor to the grouping being ranked before any display restriction."""
    if not isinstance(request, PlayerGameRequest):
        raise Unsupported("Use a single box measure for these ranked groups.")
    measure = next(
        (
            key
            for key, field in GAME_MEASURES.items()
            if (field.metric, field.calculation) == (request.metric, request.calculation)
        ),
        None,
    )
    if within is not None:
        measure = {"record": "win_pct", "wins": "wins", "losses": "losses", "count": "games"}.get(
            request.calculation, measure
        )
    if (
        within
        and request.metric in SCORE_STATES
        and "game" in request.groups
        and request.calculation in ("high", "low")
        and request.rank
    ):
        measure = request.metric
        columns = ["total_team_pts", "total_opp_pts"]
    elif measure:
        columns = ["wins", "losses", measure] if request.calculation == "record" else [measure]
    else:
        raise Unsupported("Choose a box average, total or rate to rank these groups.")
    source = _source(request)
    if focus:
        source.pop(request.subject + "_ids")
    rank = _rank(request, measure)
    if rank:
        rank.update(focus_id=focus, within=within or ())
    stage = dict(
        **source,
        name="standings",
        kind="games",
        by=request.groups,
        steps=request.steps,
        minimums=_minimums(request, request.groups),
        measures=columns,
        rank=rank,
    )
    return StudyRequest(version="2", stages=[stage])


def first_games(request, steps, cut, *, career=False, measures=None):
    """Keep the qualifying games on one side of the cut and later tests on the other."""
    metric = request.metric
    columns = measures or {
        "record": ["wins", "losses", "win_pct"],
        "count": ["games"],
        "total": [f"total_{metric}"],
        "average": [f"avg_{metric}"],
        "rate": [metric],
        "games": ["total_pts", "total_reb", "total_ast"],
    }.get(request.calculation)
    if not measures and request.calculation == "games":
        value = metric if metric in GAME_MEASURES else f"total_{metric}"
        if value not in columns:
            columns.append(value)
    if not columns or not set(columns) <= GAME_MEASURES.keys():
        raise Unsupported("Choose a box measure, game count or record for the first games.")
    by = list(request.groups)
    if request.calculation == "games" and "game" not in by:
        by.append("game")
    floor_by = [request.subject] + (["season"] if "season" in by else [])
    minimums = _minimums(request, floor_by, request.analysis.minimums if measures else ())
    reset = "career" if career else "season" if "season" in by else "sample"
    stage = dict(
        **_source(request),
        name="opening",
        kind="games",
        by=by,
        measures=columns,
        steps=steps[:cut],
        window=dict(mode="first", size=steps[cut]["first"], reset=reset, after=steps[cut + 1 :]),
        minimums=minimums,
        rank=_rank(request, columns[-1]),
    )
    return StudyRequest(version="2", stages=[stage])


def _box_aggregate(request, result, prefix=""):
    """Reduce one row per game. Shooting rates use pooled makes and attempts."""
    metric = request.metric
    metrics = [dict(id="games", op="count")]
    compute, having = [], []
    if request.calculation == "rate":
        if metric not in {"fg_pct", "fg3_pct", "ft_pct"}:
            raise Unsupported("Choose FG%, 3P% or FT% for this grouped shooting calculation.")
        fields = GAME_MEASURES[metric].inputs
        for field in fields:
            metrics.append(dict(id=field, op="sum", column=prefix + field))
        compute.append(dict(id=result, op="ratio", args=fields))
        if request.min_attempts:
            having.append(
                dict(column=GAME_MEASURES[metric].denominator, op="ge", value=request.min_attempts)
            )
    else:
        fields = (metric,)
        op = {"average": "mean", "total": "sum", "high": "max", "low": "min"}[request.calculation]
        metrics.append(dict(id=result, op=op, column=prefix + metric))
    return fields, dict(
        metrics=metrics, compute=compute, having=having, rank=_rank(request, result)
    )


def opponent_production(request, notes):
    """Select defense first. The matching offense supplies all earned credits."""
    if request.calculation not in {"average", "total", "rate", "high", "low"} or not set(
        request.groups
    ) <= {"team", "season", "month", "game"}:
        raise Unsupported("Use an opposing box measure by team, season, month or game.")
    if request.min_attempts and set(request.groups) - {"team", "season"}:
        raise Unsupported("Specify an opposing shooting minimum for a team or team season.")
    source = _source(request)
    groups = [g for g in request.groups if g != "team"]
    minimums = []
    if request.minimum > 1:
        by = ["team", "season"] if "season" in groups else ["team"]
        minimums = [dict(stat="games", minimum=request.minimum, by=by)]
    keys = list(dict.fromkeys(["team", "game", *groups]))
    defenders = dict(
        **source,
        name="defenders",
        kind="games",
        by=keys,
        measures=["games"],
        steps=request.steps,
        minimums=minimums,
    )
    fields, aggregate = _box_aggregate(request, "allowed_" + request.metric, "total_")
    offense = dict(
        **(source | {"team_ids": request.opponent_ids, "opponent_ids": request.team_ids}),
        name="offense",
        kind="games",
        by=[*keys, "opponent"],
        measures=["total_" + f for f in fields],
        member=dict(stage="defenders", on=dict(opponent="team", game="game")),
    )
    summary = dict(
        name="allowed",
        kind="summary",
        source="offense",
        by=["opponent", *groups],
        **aggregate,
    )
    notes.append("Opposing box scores grouped by the defending team.")
    return StudyRequest(version="2", stages=[defenders, offense, summary])


def _role_games(request, games, fields, steps):
    if not set(fields) <= set(BOX):
        raise Unsupported("Choose a box count to sum for starters or reserves.")
    players = dict(
        **_source(request),
        name="appearances",
        kind="games",
        by=["player", *games],
        steps=steps,
        measures=["total_" + field for field in fields],
    )
    sums = dict(
        name="per_game",
        kind="summary",
        source="appearances",
        by=games,
        metrics=[dict(id=field, op="sum", column="total_" + field) for field in fields],
    )
    return players, sums


def role_condition(request, tests):
    """A role threshold qualifies the whole team game, not each player."""
    if (
        request.calculation not in {"record", "distinct_games"}
        or len(tests) != 1
        or request.period
        or request.minimum != 1
        or request.min_attempts
    ):
        raise Unsupported("Choose a team record or game count with one role total threshold.")
    role = [s for s in request.steps if getattr(s, "field", None) == "role"]
    if len(role) != 1 or len(request.steps) != 2:
        raise Unsupported("Separate the team role threshold from other game conditions.")
    (test,) = tests
    stat = test["stat"]
    players, sums = _role_games(request, ["team", "game"], (stat,), role)
    sums["having"] = [
        dict(column=stat, op=exclusive if test.get(strict) else inclusive, value=test[bound])
        for bound, strict, inclusive, exclusive in (
            ("min_value", "strict_min", "ge", "gt"),
            ("max_value", "strict_max", "le", "lt"),
        )
        if test.get(bound) is not None
    ]
    measures = (
        ["games"] if request.calculation == "distinct_games" else ["wins", "losses", "win_pct"]
    )
    teams = _source(request) | dict(
        name="results",
        kind="games",
        subject="team",
        by=request.groups,
        member=dict(stage="per_game", on=dict(team="team", game="game")),
        measures=measures,
        rank=_rank(request, measures[-1]),
    )
    return StudyRequest(version="2", stages=[players, sums, teams])


def role_production(request, notes, ordered=None):
    """Sum appearances within each team-game before averaging across games."""
    metric = request.metric
    if request.calculation not in {"average", "total", "rate"}:
        raise Unsupported("Choose a box total, per-game average or shooting rate for the group.")
    dims = list(request.groups)
    if (request.minimum > 1 or request.min_attempts) and set(dims) - {"team", "season"}:
        raise Unsupported("Role minimums are available by team or team season.")
    if "team" not in dims or "player" in dims:
        raise Clarification("Which teams should the bench or starter production be grouped by?")
    games = list(dict.fromkeys([*dims, "game"]))
    stages = []
    steps = request.steps
    if ordered:
        # Select the club's games once, then match those exact games
        # to the participants. A window per reserve has different dates.
        steps = [s for s in ordered if s.get("field") == "role"]
        team_steps = [s for s in ordered if s not in steps]
        cut = next(i for i, s in enumerate(team_steps) if "first" in s or "last" in s)
        direction, size = next(iter(team_steps[cut].items()))
        stages.append(
            _source(request)
            | dict(
                name="schedule",
                kind="games",
                subject="team",
                by=["team", "game"] + (["season"] if "season" in dims else []),
                measures=["games"],
                steps=team_steps[:cut],
                window=dict(
                    mode=direction,
                    size=size,
                    after=team_steps[cut + 1 :],
                    reset="season" if "season" in dims else "sample",
                ),
            )
        )
    result = {"average": "avg_", "total": "total_", "rate": ""}[request.calculation] + metric
    fields, aggregate = _box_aggregate(request, result)
    players, sums = _role_games(request, games, fields, steps)
    if ordered:
        players["member"] = dict(stage="schedule", on=dict(team="team", game="game"))
    if request.minimum > 1:
        aggregate["having"].append(dict(column="games", op="ge", value=request.minimum))
    notes.append("Role totals are summed within each team game with qualifying appearances.")
    summary = dict(
        name="production",
        kind="summary",
        source="per_game",
        by=dims,
        **aggregate,
    )
    return StudyRequest(version="2", stages=[*stages, players, sums, summary])
