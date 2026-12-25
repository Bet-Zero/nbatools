"""Translate scoreboard conditions separately from the final outcome and display grain."""

import re

from pydantic import ValidationError

from nbatools.engine.models import Logic, Outcome, PlayerGameRequest, Teams
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import _DATE, _SPAN
from nbatools.interpretation.frequency import _checks, _rate
from nbatools.interpretation.language import Clarification, Unsupported, _clean
from nbatools.interpretation.plans import _minimums, _source, distinct_count
from nbatools.interpretation.research import apply_steps, season_words
from nbatools.interpretation.score_conditions import checkpoint_metric, extract_state

_WINS = r"(?:wins?|won|winning|victor(?:y|ies))"
_LOSSES = r"(?:los(?:s|ses|e|ing|t)|defeats?)"
_MEASURE = re.compile(
    r"\b(?:ppg|apg|rpg|scoring|assists?|points|rebounds?|threes|steals?|blocks?|pts|ast|reb|"
    r"pts per game|margin|turnovers?|minutes|shooting|fg|fg3|ft|3p|efg|ts|rating|plus minus)\b"
)


def _splits(base):
    """Pool subjects without pooling requested seasons, locations or other splits."""
    return tuple(group for group in base.groups if group != base.subject)


def _distinct_teams(base, steps):
    if base.subject != "team" or "team" not in base.groups or base.team_ids:
        raise Clarification("Count distinct qualifying teams or games by the selected team?")
    sample = dict(
        kind="games",
        name="qualifying",
        by=base.groups,
        measures=["games"],
        steps=[*steps, *base.steps],
        minimums=_minimums(base, base.groups),
        **_source(base),
    )
    return StudyRequest(
        version="2", stages=[sample, distinct_count("qualifying", "team", by=_splits(base))]
    )


def _state_frequency(base, tests, league, distinct, outcome, rank):
    """Test the margin on every eligible game, not on an already filtered sample."""
    columns, checks = ["games"], []
    for condition in tests:
        _, bounds = _checks(condition, game_field=condition.stat)
        checks.extend(bounds)
    if outcome:
        column = "wins" if outcome == "W" else "losses"
        columns.append(column)
        checks.append(dict(column=column, op="eq", value=1))
    by = _splits(base) if league else base.groups
    source = dict(
        kind="games",
        name="scores",
        by=[*base.groups, "game"],
        measures=columns,
        steps=base.steps,
        **_source(base),
    )
    return _rate(
        source,
        checks,
        by,
        eligible=dict(column="games", op="eq", value=1),
        minimum=base.minimum,
        distinct_games=distinct,
        rank=rank,
    )


def _qualified_record(base, tests, top, cutoff):
    name = "undefeated" if cutoff["column"] == "losses" else "records"
    stage = dict(
        kind="games",
        name=name,
        by=base.groups,
        measures=["wins", "losses", "win_pct"],
        steps=[*tests, *base.steps],
        minimums=_minimums(base, base.groups),
        having=[cutoff],
        rank=dict(
            column="games", order="desc", top=int(top[1]) if top else None, within=_splits(base)
        ),
        **_source(base),
    )
    return StudyRequest(version="2", stages=[stage])


def _loss_rate(base, steps, league, rank):
    # Keep all qualifying games in the denominator, including victories.
    formula = dict(id="loss_rate", op="ratio", args=["losses", "games"])
    sample = dict(
        kind="games",
        name="qualifying",
        by=base.groups,
        measures=["games", "losses"],
        steps=[*steps, *base.steps],
        minimums=[] if league else _minimums(base, base.groups),
        **_source(base),
    )
    if league:
        pool = dict(
            kind="summary",
            name="league",
            source="qualifying",
            by=_splits(base),
            having=[dict(column="games", op="ge", value=base.minimum)] if base.minimum > 1 else [],
            metrics=[dict(id=k, op="sum", column=k) for k in ("games", "losses")],
            compute=[formula],
        )
        return StudyRequest(version="2", stages=[sample, pool])
    return StudyRequest(version="2", stages=[dict(sample, compute=[formula], rank=rank)])


def _margin_request(words, stat, translate):
    words = re.sub(r"\b(?:largest|biggest) (average|avg|mean)\b", r"highest \1", words)
    words = re.sub(r"\bscoring margin\b", "point differential", words)
    if not re.search(r"\b(?:average|avg|mean|total|per game|game|games)\b", words):
        words = re.sub(r"\b(?:point differential|margin)\b", r"average \g<0>", words)
    source, notes = translate(words)
    if (
        type(source) is PlayerGameRequest
        and source.subject == "player"
        and not source.player_ids
        and not re.search(r"\bplayers?\b", words)
    ):
        source, notes = translate("teams " + words)
    if (
        type(source) is not PlayerGameRequest
        or source.metric != "margin"
        or source.period
        or source.matchup
        or source.basis != "game"
        or source.calculation not in {"average", "total", "high", "low"}
    ):
        raise Clarification("Choose a team scoring margin and a single checkpoint.")
    if source.subject == "player":
        notes = (
            *notes,
            "Using the team's score in the player's games, regardless of minutes on court.",
        )
    plan = PlayerGameRequest.model_validate(source.model_dump() | {"metric": stat})
    return plan, (
        *notes,
        "The signed point differential includes deficits and ties at the checkpoint.",
    )


def _run(rest, tests, result, translate, notes):
    """Use the existing streak clock so skipped nonmatches still interrupt runs."""
    from nbatools.interpretation.sequences import extract_sequence

    rest = re.sub(r"\b(?:most|longest) (?:straight|consecutive) games\b", "longest streak", rest)
    rest = re.sub(r"\b(streaks?) (?:of|with)(?: games)?\b", r"\1", rest)
    rest = re.sub(rf"\b(?:{_WINS}|{_LOSSES})\b", " ", rest)
    rest = re.sub(r"\b(?:at least )?(\d+) (?:straight |consecutive )?games\b", r"\1 games", rest)
    scope, sequence, minimum = extract_sequence(_clean(rest), notes)
    if not sequence or sequence["sequence"] == "rolling":
        raise Clarification("Choose the longest, current, or a minimum length streak.")
    scope = re.sub(r"\b(?:how many|number of|count|games?|when)\b", " ", scope)
    base, defaults = translate(_clean(scope + " record"))
    if (
        type(base) is not PlayerGameRequest
        or base.calculation != "record"
        or base.sequence
        or base.groups != (base.subject,)
        or base.minimum > 1
        or base.matchup
    ):
        raise Clarification("Choose one streak statistic and a player or team sample.")
    if result:
        tests.append(Outcome(wl=result))
    try:
        plan = PlayerGameRequest.model_validate(
            base.model_dump()
            | sequence
            | {
                "calculation": "count",
                "minimum": minimum or 1,
            }
        )
    except ValidationError as exc:
        raise Clarification("Choose a streak length and a single grouping.") from exc
    notes.append("Every game in a streak must meet the score and outcome conditions.")
    return apply_steps(plan, tests), (*defaults, *notes)


_QUALIFIED = re.compile(
    r"^(?:(?:which|what|show|list|all) )?(?:nba )?teams "
    r"(?:(?:that|who) )?(?:(?:with|had|have|are|were|went) )?(?:a )?"
    r"(?P<quality>winning record|losing record|more wins than losses|more losses than wins|"
    r"never lost|never won|winless|unbeaten)\b"
)
_FREQUENCY_RANK = re.compile(
    r"\b(?:in )?(?:the )?(?:(most|least) (?:often|frequently)|"
    r"(highest|lowest) (?:percentage|share|percent|fraction) of (?:their )?games)\b"
)


def _qualifier(rest):
    """A cutoff on a record after reaching the margin is not a standings filter."""
    m = _QUALIFIED.match(rest)
    if not m:
        return rest, None
    value = m["quality"]
    if value in {"never won", "winless"}:
        cutoff = dict(column="wins", op="eq", value=0)
    elif value in {"never lost", "unbeaten"}:
        cutoff = dict(column="losses", op="eq", value=0)
    else:
        op = "gt" if value in {"winning record", "more wins than losses"} else "lt"
        cutoff = dict(column="win_pct", op=op, value=0.5)
    return "teams record" + rest[m.end() :], cutoff


_FINAL_GAP = re.compile(
    r"\b(?:wins?|won|losses|loss|lost|victories|defeats?|games?) (?:decided )?by "
    r"(?:(?:at least|at most|over|under|more than|less than|exactly) )?"
    r"\d{1,2}(?:\+| or more| or fewer)?(?: points?| pts?)?(?=$| )"
)


def _box_sample(text, rest, tests, implied, translate, notes):
    """Attach score predicates to an otherwise ordinary box calculation."""
    if re.search(r"\bby (?:the )?(?:winning|losing) teams?\b", rest):
        raise Clarification("Do you mean game winners and losers or season standings?")
    if re.search(
        r"\b(?:points|scored|scoring|pts) (?:by [\w ]+ )?after\b", _FINAL_GAP.sub(" ", text)
    ):
        raise Clarification("Count the whole game or only scoring after the margin was reached?")
    source, defaults = translate(rest)
    if (
        _FINAL_GAP.search(rest)
        and isinstance(source, PlayerGameRequest)
        and source.subject == "player"
        and not source.player_ids
        and not re.search(r"\bplayers?\b", rest)
        and not _MEASURE.search(_FINAL_GAP.sub(" ", rest))
    ):
        source, defaults = translate("teams " + rest)
    if implied:
        outcomes = {s.wl for s in getattr(source, "steps", ()) if isinstance(s, Outcome)}
        if outcomes - {implied}:
            raise Clarification("Which final result should apply to the score condition?")
        if not outcomes:
            tests.append(Outcome(wl=implied))
    notes.append("Statistics cover whole qualifying games. Score states refer to the team's score.")
    return apply_steps(source, tests), (*defaults, *notes)


def _sample_words(text, rest, implied):
    """Normalize the language of game outcomes before resolving subjects."""
    if re.search(r"\b(?:both teams|neither team|both sides|neither side)\b", text) and re.search(
        r"\b(?:biggest|largest|greatest|worst)\b", rest
    ):
        raise Clarification("Choose one team's lead to rank the games.")
    if _SPAN.search(rest.replace("all time", "")) or _DATE.search(rest):
        rest = re.sub(r"\ball time (?=win|lose|lead|trail|beat|come back)", "", rest)
    rest = re.sub(r"\bwho made the (?=biggest|largest|greatest)", "which team had the ", rest)
    if rest.startswith("did ") and " all time " in text and implied:
        rest = "how many times " + rest
        if _SPAN.search(rest.replace("all time", "")):
            rest = rest.replace("all time", " ")
    rest = re.sub(r"\b(?:of|by) the team that\b", "", rest)
    rest, pooled = re.subn(
        r"\b(?:(?:(?:nba )?teams )?combined record|"
        r"record of (?:all )?(?:the )?teams(?: that| who)?)\b",
        "record",
        rest,
    )
    rest = re.sub(r"\bproportion of\b", "fraction of", rest)
    rest = re.sub(
        r"^((?:what|which) (?:percentage|percent|%|share|fraction) of) "
        r"(?:the )?((?!games\b)[\w ]+?) games\b",
        r"\1 games \2",
        rest,
    )
    rest = re.sub(
        r"\b(?:went|go|going|in|into) (?:to )?(?:overtime|ot)(?! games?)\b",
        "going to overtime",
        rest,
    )
    rest = re.sub(r"\b(?:go|went) on to (?=win|lose)", "", rest)
    rest = re.sub(r"\b(?:where |when )?either team\b", "team", rest)
    rest = re.sub(r"\b(?:the )?(\d{1,2}) (?=biggest|largest|greatest|worst)", r"top \1 ", rest)
    # A winning team or winning record qualifies the opposition, not the
    # result of this particular game.
    rest = re.sub(r"\b(winning|losing) (teams?|records?)\b", r"\1_\2", rest)
    if re.search(r"\b(?:percentage|share|fraction) of (?:wins|losses)\b", rest):
        raise Clarification("Do you mean a share of all wins, or the result after this score?")
    return rest, bool(pooled)


def _team_scope(rest, translate, *, verified, count_teams, extreme):
    """Use the same subject, opponent and date rules as ordinary records."""
    if re.search(r"\b(?:last|first|past) \d+ games?\b", rest):
        raise Clarification("Apply the game window before or after checking the score state?")
    if count_teams:
        rest = re.sub(r"\b(?:distinct|different) teams\b", "teams", rest)
    team_list = bool(re.search(r"\b(?:teams (?:that|who)|(?:which|what) teams?)\b", rest))
    rest = re.sub(r"\bteams? (?:that|who)\b", "teams", rest)
    rest = re.sub(r"\btop teams\b", "teams", rest)
    rest = re.sub(r"\b(?:by|per|for) (?:(?:every|each) )?team\b", " teams ", rest)
    rest = re.sub(r"\b(?:average|avg|mean)\b", " ", rest)
    if extreme:
        rest = re.sub(r"\b(?:biggest|largest|maximum|greatest|highest|worst)\b", " ", rest)
    scope = re.sub(
        rf"\b(?:{_WINS}|{_LOSSES}|how many|most|fewest|number of|count|total|top \d+|verified|"
        r"(?<!\d )games?|(?<!all )times?|show|list|all(?! time)|rank|each|despite|"
        r"coming|went|when|while|to(?= (?:a |the )?(?:win|lose)\b))\b",
        " ",
        rest,
    )
    scope = re.sub(r"\b(winning|losing)_(teams?|records?)\b", r"\1 \2", scope)
    if verified:
        scope = re.sub(r"\bseasons? only\b", " ", scope)
        if not (_SPAN.search(scope) or _DATE.search(scope)):
            scope += " all time"
    scope = _clean(scope)
    base, defaults = translate(_clean(f"{scope} record"))
    if (
        type(base) is not PlayerGameRequest
        or base.calculation != "record"
        or base.matchup
        or base.period
        or base.sequence
        or base.basis != "game"
    ):
        raise Unsupported("Choose one team or a team ranking for this score condition.")
    if len(base.team_ids or ()) > 1 and not re.search(r"\b(?:compare|and|versus|vs|each)\b", scope):
        raise Clarification("Which team reached the score, and which was the opponent?")
    return base, defaults, team_list


def _resolve(base, changes, tests, top, verified):
    if top and "limit" not in changes:
        changes.update(limit=int(top[1]), include_ties=True)
    try:
        plan = PlayerGameRequest.model_validate(base.model_dump() | changes)
    except ValidationError as exc:
        raise Clarification("Choose a valid number of results and grouping.") from exc
    plan = apply_steps(plan, tests)
    if verified and plan.end_season:
        try:
            plan = PlayerGameRequest.model_validate(
                plan.model_dump() | {"score_coverage": "verified_seasons"}
            )
        except ValidationError as exc:
            raise Clarification(
                "Select whole seasons for verified score-state comparisons."
            ) from exc
    return plan


_GAME_EVENT = re.compile(
    r"\bgames (?:in (?:19|20)\d\d(?:-\d\d)? )?(?:saw|featured|included|had) "
    r"(?:(?:an?|1|either) (?:team|side)\b|(?:an? )?(?:(?:\d+\+? point|double digit|halftime) )?"
    r"(?:comebacks?|blown leads?|leads?|deficits?)\b)"
)


def _either_side(base, notes):
    """A comeback in a team's games can be by that team or its opponent."""
    if not (base.team_ids or base.player_ids or base.opponent_ids):
        return base
    if (
        base.subject != "team"
        or len(base.team_ids or ()) != 1
        or base.opponent_ids
        or base.steps
        or base.groups != ("team",)
    ):
        raise Clarification("Should the selected team reach that margin or can either team do so?")
    games = Logic(
        op="or",
        conditions=[Teams(side=side, ids=base.team_ids) for side in ("team", "opponent")],
    )
    notes.append("The selected team must be in the game. Either side can meet the condition.")
    return PlayerGameRequest.model_validate(
        base.model_dump() | {"team_ids": None, "steps": (games,)}
    )


def _frequency_study(base, tests, notes, text, unit_words, *, league, result, joint, top, order):
    """Keep a joint event over all games distinct from loss rate after a lead."""
    rank = (
        dict(column="hit_rate", order=order, top=int(top[1]) if top else None, within=_splits(base))
        if order
        else None
    )
    if not result or joint:
        distinct = league and (
            "games" in unit_words
            or re.search(
                r"\b(?:either team|both teams|neither team|both sides|neither side)\b", text
            )
            is not None
        )
        unit = (
            "distinct games"
            if distinct
            else ("player appearances" if base.subject == "player" else "team games")
        )
        notes.append(f"Testing the score condition over all eligible {unit}.")
        return _state_frequency(base, tests, league, distinct, result, rank)
    notes.append("Loss rate = losses divided by all qualifying team games.")
    if rank:
        rank["column"] = "loss_rate"
    return _loss_rate(base, tests, league, rank)


def game_state(text, translate):
    notes = []
    if margin := checkpoint_metric(text):
        return _margin_request(*margin, translate)
    state = extract_state(text, notes)
    if not state:
        return translate(text)
    rest, tests, implied = state
    rest, cutoff = _qualifier(season_words(rest))
    if re.search(
        r"\b(?:or|except|never|not|still|again|regained|twice|erased)\b",
        _FINAL_GAP.sub(" ", rest),
    ):
        raise Unsupported(
            "This sequence needs more detail than the game's maximum lead and checkpoints."
        )
    if _MEASURE.search(rest) or _FINAL_GAP.search(rest):
        if cutoff:
            raise Clarification("Qualify teams by record or measure a box statistic?")
        return _box_sample(text, rest, tests, implied, translate, notes)
    game_event = _GAME_EVENT.search(text)
    if game_event:
        rest = re.sub(
            r"\b(?:saw|featured|included|had)(?: (?:1|either|a) (?:team|side)\b)?\b",
            " ",
            rest,
            count=1,
        )
        rest = _clean(rest)
    rest, pooled = _sample_words(text, rest, implied)
    order = None
    if frequent := _FREQUENCY_RANK.search(rest):
        order = "asc" if (frequent[1] or frequent[2]) in {"least", "lowest"} else "desc"
        rest = rest[: frequent.start()] + " how often " + rest[frequent.end() :]
    frequency = re.search(
        r"\b(?:how (?:often|frequently)|(?:what|which) (?:percentage|percent|%|share|fraction)"
        r" of (?:the )?games)\b",
        rest,
    )
    if frequency:
        rest = rest[: frequency.start()] + " " + rest[frequency.end() :]
    undefeated = bool(re.search(r"\bundefeated\b", rest))
    rest = re.sub(r"\b(worst|best) teams?\b", r"\1 team records", rest)
    rate_terms = r"\b(?:records?|(?:win|winning) (?:percentage|pct|rate)|undefeated)\b|\bwin *%"
    rate = bool(frequency or re.search(rate_terms, rest))
    rest = re.sub(rate_terms, " ", rest)
    wins = bool(re.search(rf"\b{_WINS}\b", rest))
    losses = bool(re.search(rf"\b{_LOSSES}\b", rest))
    if wins and losses or (wins and implied == "L") or (losses and implied == "W"):
        raise Clarification("Choose the final result from one team's perspective.")
    result = implied or ("W" if wins else "L" if losses else None)
    if re.search(r"\b(?:streaks?|(?:most|longest) (?:straight|consecutive) games)\b", rest):
        if rate or pooled:
            raise Clarification("Choose a streak length or a record for those games.")
        return _run(rest, tests, result, translate, notes)
    extreme = not rate and bool(
        re.search(r"\b(?:biggest|largest|maximum|greatest|highest|worst)\b", rest)
    )
    count_teams = bool(
        re.search(r"\b(?:how many|number of|count) (?:different |distinct )?teams\b", rest)
    )
    team_board = bool(
        re.search(
            r"\b(?:top (?:\d+ )?teams?|teams? (?:ranked )?by"
            r"(?! (?:season|month|venue|opponent|round)\b))\b",
            rest,
        )
    )
    per_team = team_board or bool(
        re.search(r"\b(?:(?:by|for|per) (?:(?:every|each) )?team|each team|compare)\b", rest)
    )
    average = bool(re.search(r"\b(?:average|avg|mean)\b", rest))
    most = bool(re.search(r"\b(?:most|fewest)\b", rest)) or (
        team_board and not (rate or extreme or average)
    )
    count = bool(re.search(r"\b(?:how many|number of|count|total)\b", rest))
    board = bool(
        re.search(
            r"\b(?:which|what|by|each|most|fewest|rank|top \d+) teams?\b|"
            r"\b(?:most|fewest)\b",
            rest,
        )
    )
    top = re.search(r"\btop (\d+)\b", rest)
    board = board or team_board or per_team or bool(order)
    list_games = bool(re.search(r"\b(?:list|show|which|what|when|games)\b", rest)) and not (
        count
        or rate
        or extreme
        or most
        or average
        or team_board
        or re.search(r"\b\d+ games\b", rest)
    )
    record = rate or not (result or count or most or extreme or top or average or list_games)
    if average and (rate or count or most or len(tests) != 1):
        raise Clarification("Choose an average lead or deficit, a count, or a record.")
    if rate and result and not frequency:
        raise Clarification("Choose a record after reaching that score, or list matching results.")
    if count_teams and (rate or top or most or extreme):
        raise Clarification("Specify the qualification for counting distinct teams.")
    if (extreme or (top and not (rate or most))) and len(tests) != 1:
        raise Clarification("Choose a lead or deficit for the game ranking.")
    if extreme and (count or most):
        raise Clarification("Rank individual games by margin or teams by qualifying game count?")
    verified = bool(re.search(r"\bverified\b", text))
    base, defaults, team_list = _team_scope(
        rest, translate, verified=verified, count_teams=count_teams, extreme=extreme
    )
    if game_event and not board:
        base = _either_side(base, notes)
    league = not (board or base.team_ids or base.player_ids)
    joint = frequency and (
        game_event or re.search(r"\b(?:but|and) (?:still )?(?:win|lose|won|lost)\b", text)
    )
    if undefeated and not base.team_ids:
        cutoff = dict(column="losses", op="eq", value=0)
    if cutoff and (frequency or result or count or base.subject != "team"):
        raise Clarification("Choose a cutoff on the qualifying record or count games by outcome.")
    if count_teams or (frequency and result != "W") or joint or cutoff:
        if verified and base.end_season:
            raise Clarification("Choose seasons with complete coverage for this calculation.")
        try:
            if count_teams:
                if result:
                    tests.append(Outcome(wl=result))
                return _distinct_teams(base, tests), (*defaults, *notes)
            if cutoff:
                return _qualified_record(base, tests, top, cutoff), (*defaults, *notes)
            if not result or joint:
                if (top and not order) or most or average or base.split_by_player:
                    raise Clarification("Specify the population for this score frequency.")
            plan = _frequency_study(
                base,
                tests,
                notes,
                text,
                frequency[0],
                league=league,
                result=result,
                joint=joint,
                top=top,
                order=order,
            )
            return plan, (*defaults, *notes)
        except ValidationError as exc:
            raise Unsupported("These game conditions cannot be counted together.") from exc
    if base.subject == "player":
        notes.append(
            "Score states refer to the player's team in games played. "
            "They do not establish who was on court at the time."
        )
    changes = {}
    multiple = len(tests) > 1
    if not record and result and not (most or (count and board)):
        tests.append(Outcome(wl=result))
    if record:
        if frequency:
            notes.append(
                "Win rate uses only games where the team reached the requested score state."
            )
        if pooled and (not league or base.minimum > 1):
            raise Clarification("Choose a combined record or separate team records.")
        if pooled or (frequency and league):
            changes.update(group_by=_splits(base) or "all", rank=None)
        elif top or order:
            changes.update(rank=order or base.rank or "desc")
    elif team_list and not (count or most or extreme or top):
        changes.update(calculation="count", rank="desc")
    elif (list_games and not (result or top or per_team)) or (
        multiple and not (count or most or top or per_team)
    ):
        if not base.team_ids and not base.player_ids:
            changes.update(
                calculation="distinct_games",
                group_by=(*_splits(base), "game") if _splits(base) else "game",
                rank=None,
            )
        else:
            changes.update(calculation="games", rank=None)
    elif average or (per_team and extreme):
        if base.subject != "team" or base.split_by_player:
            raise Clarification("Rank each team separately or list the individual games?")
        changes.update(
            calculation="average" if average else "high",
            metric=tests[0].stat,
            rank="desc",
        )
        if average and not implied and tests[0].min_value == 1 and tests[0].max_value is None:
            if tests[0].stat.startswith("max_") and not re.search(
                r"\b(?:when|while|after)\b", text
            ):
                tests.pop(0)
                notes.append("The mean includes zero for games without that lead or deficit.")
            else:
                notes.append("Averaging the positive margins in qualifying games only.")
    elif (count or most) and not extreme:
        changes.update(
            calculation={"W": "wins", "L": "losses"}.get(result, "count") if board else "count",
            rank=("asc" if "fewest" in rest else "desc") if board else None,
        )
        if not board and not (base.team_ids or base.player_ids):
            changes.update(group_by=_splits(base) or "all", calculation="distinct_games")
    else:
        if (
            (base.subject != "team" and not base.player_ids)
            or base.subject not in base.groups
            or "game" in base.groups
            or base.minimum > 1
            or base.split_by_player
        ):
            raise Clarification("Rank team games by a lead or deficit, or count results by team?")
        singular = extreme and not re.search(
            r"\b(?:comebacks|leads|victories|wins|losses|games)\b", text
        )
        changes.update(
            group_by=(*base.groups, "game"), metric=tests[0].stat, calculation="high", rank="desc"
        )
        if top or singular:
            changes.update(limit=int(top[1]) if top else 1, include_ties=True)
    plan = _resolve(base, changes, tests, top, verified)
    return plan, (*defaults, *notes)
