"""Compile a measured event separately from the games in which it could occur."""

import re

from pydantic import ValidationError

from nbatools.engine.models import Logic, PlayerGameRequest, Threshold
from nbatools.engine.study.models import Games, StudyRequest, Summary
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.measures import canonicalize, extract_conditions
from nbatools.statistics.studies import GAME_MEASURES

_PREFIX = re.compile(
    r"^(?:(?:how (?:often|frequently))|"
    r"(?:(?:in |on )?what (?:fraction|percent(?:age)?|share) of (?:the )?(?:games|appearances)))"
    r" (?:did|do|does|has|have|was|were) (.+)$"
)


def frequency_question(text, parse):
    """Separate a question about win rate from a threshold on a box statistic."""
    if m := _PREFIX.fullmatch(text):
        body = m[1]
    elif m := re.fullmatch(r"(.+?) (?:games? )?(?:frequency|hit rate)(.*)", text):
        body = m[1] + m[2]
    else:
        return None
    body = re.sub(r"\bat home\b", "home", body)
    victory = re.fullmatch(
        r"(.+?) (?:win|won|winners|victorious)"
        r"((?: (?:in|with|without|against|on|at|during|when|over|this|last|home)\b.*)?)",
        body,
    )
    if victory:
        venue = re.fullmatch(r"(?:the )?(home|away|road) teams?", victory[1])
        subject = "team " + venue[1] if venue else victory[1]
        q, notes = parse(subject + " win percentage" + victory[2])
        if venue:
            if (
                type(q) is not PlayerGameRequest
                or q.subject != "team"
                or q.team_ids
                or q.group_by != "team"
                or q.limit
                or q.minimum != 1
            ):
                raise Clarification("Choose a specific venue and the scope of the team record.")
            q = PlayerGameRequest.model_validate(q.model_dump() | dict(group_by="all", rank=None))
        return q, notes
    body = re.sub(
        r"\b(?:put up|register|record|notch|reach|post)\b(?= (?:at |over |\d))", "have", body
    )
    body = re.sub(r"\babove (?=\d)", "over ", body)
    body = re.sub(
        r"\b(?:register|record|post|get|have|notch|finish with) "
        r"(?:a )?((?:triple|double) doubles?)\b",
        r"have 1+ \1",
        body,
    )
    # "30 points and 5 assists" tests both facts in each game. In "30
    # points when he had 5 assists" the latter defines the eligible games.
    event, *qualifiers = re.split(
        r"\b(?:when|where|in games (?:with|where)|on nights (?:with|when))\b", body, maxsplit=1
    )
    count = None
    if qualifiers:
        _, conditions = extract_conditions(canonicalize(event.strip()))
        count = len(conditions)
        if not count:
            raise Clarification("State the event first and the qualifying games after it.")
    q, notes = parse("how many times did " + body)
    return _frequency_study(q, count), notes


def _checks(condition):
    stat = condition.stat
    if condition.owner == "opponent" and stat == "pts":
        stat = "opp_pts"
    elif condition.owner != "subject":
        raise Clarification("Give the subject's game threshold, then its opponent filters.")
    measure = next((k for k in (f"total_{stat}", stat, f"avg_{stat}") if k in GAME_MEASURES), None)
    if not measure:
        raise Unsupported("That event needs a verified single-game box statistic.")
    low, high = condition.min_value, condition.max_value
    if low == high:
        return measure, [dict(column=measure, op="eq", value=low)]
    tests = []
    if low is not None:
        tests.append(dict(column=measure, op="gt" if condition.strict_min else "ge", value=low))
    if high is not None:
        tests.append(dict(column=measure, op="lt" if condition.strict_max else "le", value=high))
    return measure, tests


def _frequency_study(q: PlayerGameRequest | StudyRequest, count: int | None):
    """One verified subject/game per test. Don't filter the event out of the denominator."""
    if isinstance(q, StudyRequest):
        # A team role threshold is applied to the per-game sum. Convert that
        # exact test to an indicator before it can discard nonmatching games.
        if count is None and len(q.stages) == 3:
            players, games, results = q.stages
            if (
                isinstance(games, Summary)
                and games.by == ("team", "game")
                and games.having
                and not (games.rank or games.compute)
                and isinstance(results, Games)
                and results.member
                and results.member.stage == games.name
                and results.measures == ("games",)
                and results.groups == ("team",)
                and not (results.steps or results.rank or results.minimums or results.window)
            ):
                source = games.model_dump(exclude={"having"})
                source["metrics"] = [*games.metrics, dict(id="appearances", op="count")]
                return _rate(
                    source,
                    games.having,
                    results.groups,
                    stages=[players],
                    eligible=dict(column="appearances", op="ge", value=1),
                )
        raise Unsupported("Frequency needs a per-game condition with a known eligible sample.")
    if (
        type(q) is not PlayerGameRequest
        or q.calculation != "count"
        or q.basis != "game"
        or q.period
        or q.sequence
        or q.split_by_player
        or q.min_attempts
        or q.matchup
        or q.limit
        or q.rank
        or q.subject not in q.groups
        or "game" in q.groups
        or not (q.player_ids if q.subject == "player" else q.team_ids)
    ):
        raise Clarification("Name a player or team and give the per-game condition to count.")
    events = [
        s
        for s in q.steps
        if isinstance(s, Threshold)
        and (
            s.owner == "subject"
            or q.subject == "team"
            and s.owner == "opponent"
            and s.stat == "pts"
        )
    ][:count]
    if not events or any(isinstance(s, Logic) for s in q.steps):
        raise Clarification("Specify a single threshold or a set of required per-game thresholds.")
    # Achievement flags are already 0/1 per appearance. Their mean is
    # the fraction of games, not the category-averages milestone.
    if (
        len(events) == 1
        and events[0].stat in {"double_double", "triple_double"}
        and events[0].min_value == 1
        and not events[0].strict_min
        and events[0].max_value is None
    ):
        return PlayerGameRequest.model_validate(
            q.model_dump()
            | dict(
                steps=[s for s in q.steps if s is not events[0]],
                metric=events[0].stat,
                calculation="average",
            )
        )
    measures, tests = [], []
    for event in events:
        key, checks = _checks(event)
        if key not in measures:
            measures.append(key)
        tests.extend(checks)
    selection = q.model_dump(
        include={
            "season",
            "end_season",
            "season_type",
            "subject",
            "player_ids",
            "team_ids",
            "opponent_ids",
            "game_ids",
            "start_date",
            "end_date",
        }
    )
    source = dict(
        kind="games",
        name="appearances" if q.subject == "player" else "team_games",
        by=[*q.groups, "game"],
        steps=[s for s in q.steps if all(s is not e for e in events)],
        measures=measures,
        **selection,
    )
    return _rate(
        source, tests, q.groups, minimum=q.minimum, eligible=dict(column="games", op="eq", value=1)
    )


def _rate(source, tests, groups, *, eligible, minimum=1, stages=()):
    calculations = []
    if len(tests) > 1:
        calculations.append(dict(id="criteria_met", op="count_if", tests=tests))
        tests = [dict(column="criteria_met", op="eq", value=len(tests))]
    calculations.extend(
        [
            dict(id="matched", op="count_if", tests=tests),
            dict(id="eligible", op="count_if", tests=[eligible]),
        ]
    )
    source["compute"] = calculations
    rate = dict(
        name="frequency",
        kind="summary",
        source=source["name"],
        by=groups,
        metrics=[
            dict(id="matching_games", op="sum", column="matched"),
            dict(id="eligible_games", op="sum", column="eligible"),
        ],
        compute=[dict(id="hit_rate", op="share", args=["matching_games", "eligible_games"])],
        having=[dict(column="eligible_games", op="ge", value=minimum)] if minimum > 1 else [],
    )
    try:
        return StudyRequest(version="2", stages=[*stages, source, rate])
    except ValidationError as exc:
        raise Unsupported("Check the frequency thresholds and the eligible games.") from exc
