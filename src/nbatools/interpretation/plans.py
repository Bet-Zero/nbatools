"""Compose existing study operations when a flat sample has the wrong grain."""

import re

from nbatools.data.player_games import BOX
from nbatools.data.ratings import RATINGS
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.models import PlayerGameRequest, Presence, walk_conditions
from nbatools.engine.study.models import Games, Match, StudyRequest, Summary
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.logic import check_game_limits
from nbatools.interpretation.measures import minimum_keys, season_minimum
from nbatools.notes import Note
from nbatools.statistics.stat_lines import MEASURES
from nbatools.statistics.studies import GAME_MEASURES

_RECORD = ("win_pct", "wins", "losses")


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
    if season_minimum(text) and (
        windows
        or any(
            s.steps or s.game_ids or s.start_date or s.end_date or s.opponent_ids for s in sources
        )
    ):
        raise Clarification(
            "I can test the minimum only on the selected games. "
            "Use that sample instead of the whole season?"
        )
    for source in sources:
        if source.basis == "game":
            window = getattr(source, "window", None)
            after = window.after if window else ()
            check_game_limits((*source.steps, *after), source.subject, source.period)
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


def count_stat_lines(request):
    """Test the existing stat line on each player or team before counting."""
    line = request.analysis
    if request.groups != (request.subject,) or line.within or line.top:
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
    return StudyRequest(version="2", stages=[sample, distinct_count("qualifying", request.subject)])


def _minimums(request, by):
    minimums = []
    if request.minimum > 1:
        minimums.append(dict(stat="games", minimum=request.minimum, by=by))
    if request.min_attempts:
        from nbatools.engine.summary import ATTEMPTS

        minimums.append(dict(stat=ATTEMPTS[request.metric], minimum=request.min_attempts, by=by))
    return minimums


def box_minimums(request, game_key, attempt_key, notes, split_tests, signed):
    """Bind independent floors to the selected sample, before sorting or paging."""
    if attempt_key and not request.min_attempts:
        raise Clarification("Should the attempt cutoff select games or qualify the whole group?")
    rules = []
    for rule in _minimums(request, request.groups):
        key = game_key if rule["stat"] == "games" else attempt_key
        if request.split_by_player and rule["stat"] != "games":
            if (signed and not key) or key in {"overall", request.subject}:
                # A signed difference is one result with a single measure.
                # Its legacy floor qualifies the pair, not the operands.
                notes.append("The attempt minimum applies to the two samples combined.")
            elif not key:
                # Presence is a result dimension, not an input row attribute.
                split_tests.append(
                    dict(column="total_" + rule["stat"], op="ge", value=rule["minimum"])
                )
                notes.append("Each side of the split must meet the attempt minimum.")
                continue
        rule["by"] = minimum_keys(request.subject, request.groups, key, notes, rule["stat"])
        rules.append(rule)
    return rules


def count_matching_teams(request):
    """A team meeting a box condition multiple times still counts once."""
    if request.groups != ("team",) or request.limit:
        raise Clarification("Count qualifying teams overall or within each group?")
    stage = dict(
        **_source(request),
        name="qualifying",
        kind="games",
        by=request.groups,
        steps=request.steps,
        measures=["games"],
        minimums=_minimums(request, request.groups),
    )
    return StudyRequest(version="2", stages=[stage, distinct_count("qualifying", "team")])


def qualify_boxes(request, tests, count, *, minimums=None):
    """Apply all cutoffs on one selected sample, before ranking or counting."""

    def qualify(line):
        line["measures"] = list(dict.fromkeys([*line["measures"], *(t["column"] for t in tests)]))
        line["having"] = [*line.get("having", ()), *tests]

    if isinstance(request, StudyRequest):
        source, *tail = request.stages
        # First-N windows and counts of qualified subjects use the same
        # grouped source. Never qualify the distinct count itself.
        distinct = (
            not count
            and len(tail) == 1
            and isinstance(tail[0], Summary)
            and not tail[0].by
            and len(tail[0].metrics) == 1
            and tail[0].metrics[0].op == "distinct"
        )
        if (
            not isinstance(source, Games)
            or source.period
            or source.basis != "game"
            or source.groups != (source.subject,)
            or not (
                distinct
                and tail[0].metrics[0].column == source.subject
                or not tail
                and source.window
                and source.window.mode == "first"
            )
        ):
            raise Unsupported("This calculation cannot take another sample qualification.")
        data = request.model_dump()
        stage = data["stages"][0]
        qualify(stage)
        if count:
            stage["rank"] = None
            data["stages"] = [stage, distinct_count(source.name, source.subject)]
        return StudyRequest.model_validate(data)
    if (
        request.period
        or request.basis != "game"
        or request.sequence
        or request.matchup
        or request.subject not in request.groups
        or ("game" in request.groups and (tests or not minimums))
    ):
        raise Clarification("Should the threshold apply to each game or the whole sample?")
    data = request.model_dump(exclude={"minimum", "min_attempts", "limit", "include_ties"})
    if not isinstance(request, AnalysisRequest):
        if request.split_by_player and request.calculation == "record":
            # Keep both sides of the W-L record when a minimum has to
            # test the size of each presence group after the split.
            measures = list(_RECORD)
            data.update(metric="win_pct", calculation="rate")
        else:
            measures = [_box_measure(request)]
        data["analysis"] = dict(
            version="1",
            measures=measures,
            minimums=_minimums(request, request.groups) if minimums is None else minimums,
            rank_by=measures[0] if request.rank else None,
            top=request.limit,
        )
    qualify(data["analysis"])
    result = AnalysisRequest.model_validate(data)
    return count_stat_lines(result) if count else result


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


def _box_measure(request):
    measure = next(
        (
            key
            for key, field in GAME_MEASURES.items()
            if (field.metric, field.calculation) == (request.metric, request.calculation)
        ),
        None,
    )
    if not measure:
        raise Unsupported("Choose a box average, total or rate to rank these groups.")
    return measure


def qualify_record(request, test, count, steps, cut):
    """Count or display teams only after testing their selected W-L record."""
    if (
        request.subject != "team"
        or request.calculation not in {"record", "count"}
        or request.groups != ("team",)
        or request.period
        or request.split_by_player
    ):
        raise Clarification("Which games should determine each team's qualifying record?")
    selection = dict(steps=request.steps) if cut is None else _opening(steps, cut, "sample")
    stage = Games(
        **_source(request),
        **selection,
        name="standings",
        kind="games",
        by=request.groups,
        minimums=_minimums(request, request.groups),
        measures=_RECORD,
        having=[test],
        rank=None if count else _rank(request, "win_pct"),
    )
    after = stage.window.after if stage.window else ()
    if any(getattr(step, "op", None) == "or" for step in (*stage.steps, *after)):
        raise Clarification("Test one combined record or qualify the two samples separately?")
    if any(getattr(s, "wl", None) for s in walk_conditions((*stage.steps, *after))):
        raise Clarification("Which games should determine each team's qualifying record?")
    stages = [stage, distinct_count("standings", "team")] if count else [stage]
    return StudyRequest(version="2", stages=stages)


def ranked_boxes(request, *, focus=None, minimums=None):
    """Qualify the selected groups before ranking, counting or paging them."""
    if not isinstance(request, PlayerGameRequest):
        raise Unsupported("Use a single box measure for these ranked groups.")
    if request.calculation == "record":
        measures = _RECORD
    elif request.calculation == "count":
        measures = ["games"]
    else:
        measures = [_box_measure(request)]
    source = _source(request)
    if focus:
        source.pop(request.subject + "_ids")
    rank = _rank(request, measures[0])
    if focus:
        rank["focus_id"] = focus
    stage = dict(
        **source,
        name="standings",
        kind="games",
        by=request.groups,
        steps=request.steps,
        minimums=_minimums(request, request.groups) if minimums is None else minimums,
        measures=measures,
        rank=rank,
    )
    return StudyRequest(version="2", stages=[stage])


def grouped_minimum(
    request, rules, split_tests=(), rank_period=None, qualifications=(), *, scoped=False
):
    """Only compile keyed floors when legacy subject eligibility would differ."""
    if split_tests:
        return qualify_boxes(request, split_tests, False, minimums=rules)
    if rank_period == "month" and rules:
        return ranked_boxes(request, minimums=rules)
    legacy = {request.subject} | ({"season"} & set(request.groups))
    # Retain explicit player eligibility on a single sample. Its scope
    # should survive a later "by month" edit, even if it has no effect yet.
    explicit = scoped and request.groups == (request.subject,) and not request.split_by_player
    if not explicit and all(
        set(rule["by"]) == legacy and (not qualifications or set(rule["by"]) == set(request.groups))
        for rule in rules
    ):
        return request
    if (
        not request.period
        and request.calculation in {"average", "total", "rate", "count"}
        and _box_measure(request) in MEASURES
    ):
        return qualify_boxes(request, [], False, minimums=rules)
    return ranked_boxes(request, minimums=rules)


def regroup_minimum(previous, changed, notes):
    """A new breakdown inherits unscoped volume rules. Preserve already keyed floors."""
    if changed.groups == previous.groups or previous.split_by_player:
        return changed
    if isinstance(previous, AnalysisRequest):
        for floor in previous.analysis.minimums:
            label = "games" if floor.stat == "games" else "attempt"
            notes.append(f"Keeping the {label} minimum by " + " and ".join(floor.by) + ".")
        return changed
    if previous.minimum == 1 and not previous.min_attempts:
        return changed
    if previous.groups != (previous.subject,):
        # A legacy aggregate floor on an existing split has an explicit
        # eligibility scope. Adding another key cannot silently change it.
        by = [previous.subject] + (["season"] if "season" in previous.groups else [])
        notes.append("Keeping the earlier minimum by " + " and ".join(by) + ".")
        return grouped_minimum(changed, _minimums(previous, by))
    rules = box_minimums(changed, None, None, notes, [], False)
    return grouped_minimum(changed, rules)


def _opening(steps, cut, reset):
    return dict(
        steps=steps[:cut],
        window=dict(mode="first", size=steps[cut]["first"], reset=reset, after=steps[cut + 1 :]),
    )


def first_games(request, steps, cut, *, career=False, measures=None, distinct=False, minimums=()):
    """Keep the qualifying games on one side of the cut and later tests on the other."""
    metric = request.metric
    columns = measures or {
        "record": ["wins", "losses", "win_pct"],
        "count": ["games"],
        "distinct_players": ["games"],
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
    # A first-N sample belongs to each subject, even when the final
    # answer is a single count across the league.
    if distinct and (request.limit or request.groups not in ((), (request.subject,))):
        raise Clarification("Count qualifying subjects overall or within each group?")
    by = [request.subject] if distinct else list(request.groups)
    if request.calculation == "games" and "game" not in by:
        by.append("game")
    reset = "career" if career else "season" if "season" in by else "sample"
    stage = dict(
        **_source(request),
        name="opening",
        kind="games",
        by=by,
        measures=columns,
        **_opening(steps, cut, reset),
        minimums=request.analysis.minimums if measures else minimums,
        rank=None if distinct else _rank(request, columns[-1]),
    )
    if distinct:
        return StudyRequest(version="2", stages=[stage, distinct_count("opening", request.subject)])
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


def opponent_production(request, notes, *, minimums):
    """Select defense first. The matching offense supplies all earned credits."""
    if request.calculation not in {"average", "total", "rate", "high", "low"} or not set(
        request.groups
    ) <= {"team", "season", "month", "game"}:
        raise Unsupported("Use an opposing box measure by team, season, month or game.")
    if request.min_attempts and set(request.groups) - {"team", "season"}:
        raise Unsupported("Specify an opposing shooting minimum for a team or team season.")
    source = _source(request)
    groups = [g for g in request.groups if g != "team"]
    keys = list(dict.fromkeys(["team", "game", *groups]))
    defenders = dict(
        **source,
        name="defenders",
        kind="games",
        by=keys,
        measures=["games"],
        steps=request.steps,
        minimums=[rule for rule in minimums if rule["stat"] == "games"],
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
    notes.append(Note("opponent_box", "Opposing box scores grouped by the defending team."))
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
    notes.append(
        Note(
            "combined_appearances",
            "Role totals are summed within each team game with qualifying appearances.",
        )
    )
    summary = dict(
        name="production",
        kind="summary",
        source="per_game",
        by=dims,
        **aggregate,
    )
    return StudyRequest(version="2", stages=[*stages, players, sums, summary])
