"""Apply one contextual edit to a validated request. No server-side conversation state."""

import re

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import player_identity_context
from nbatools.engine.models import (
    Context,
    Last,
    Location,
    Logic,
    Presence,
    Teams,
    Threshold,
    walk_conditions,
)
from nbatools.engine.study.models import Games, Match, Ratings, StudyRequest, Summary
from nbatools.interpretation.language import (
    Clarification,
    Unsupported,
    normalize,
    player_id,
    question_words,
)
from nbatools.interpretation.measures import canonicalize, extract_conditions
from nbatools.interpretation.research import check_bubble, contexts, split_result
from nbatools.interpretation.score_conditions import extract_state
from nbatools.interpretation.situations import previous_game
from nbatools.interpretation.subjects import _RESERVED, opponent_id
from nbatools.statistics.studies import SCORE_STATES


def _change(query):
    text = question_words(normalize(query))
    text = re.sub(r"^@ *(?=[a-z])", "at ", text)
    if not text or len(text.split()) > 128 or "@" in text:
        raise Clarification("Give one change to the previous question.")
    words = re.sub(r"^(?:what about|how about|switch to|change to) ", "", text)
    words = words.removesuffix(" instead")
    return words, words != text


def _replacement(words, previous, resolver):
    if words in _RESERVED:
        raise Clarification("Give the full name of the replacement player.")
    with player_identity_context():
        if resolver is player_id and not previous.end_season:
            pid = player_id(words, season=previous.season)
        else:
            pid = resolver(words)
    if not pid:
        raise Clarification("Give the full name of the replacement player.")
    return pid


_COMPETITION = re.compile(r"(?:in )?(?:the )?(?:playoffs?|postseason|regular season)")


def _refine_rating(previous, source, query, resolver):
    words, replace = _change(query)
    data = previous.model_dump()
    stage = data["stages"][0]
    if _COMPETITION.fullmatch(words):
        stage["season_type"] = "Regular Season" if words.endswith("regular season") else "Playoffs"
    elif replace and source.rank and source.rank.focus_id:
        from nbatools.interpretation.subjects import club_id

        stage["rank"]["focus_id"] = club_id(words, source.season, source.end_season, [])
    elif replace and len(source.player_ids or ()) == 1:
        stage["player_ids"] = [_replacement(words, source, resolver)]
    else:
        raise Unsupported(
            "Published ratings cover a full season. Change the subject or competition."
        )
    return StudyRequest.model_validate(data), ()


def _game_frequency(source, summary):
    """A rate of per-game events keeps each test on its original game."""
    events = {item.id for item in source.compute if item.op == "count_if"}
    return (
        source.groups == (*summary.by, "game")
        and not source.rank
        and all(metric.op == "sum" and metric.column in events for metric in summary.metrics)
    )


def _pooled_totals(source, summary):
    """A single unranked population can be reselected before summing its totals."""
    return (
        not (source.rank or source.having or source.minimums or source.compute)
        and set(source.groups) == {source.subject, *summary.by}
        and all(m.op == "sum" and m.column in source.measures for m in summary.metrics)
        and all(k.startswith("total_") for k in source.measures)
    )


def _break_pair(previous, query, resolver):
    """Edit the common selection, leaving both sides of a break comparison intact."""
    if len(previous.stages) not in (3, 4):
        return None
    first, last, join, *tail = previous.stages
    if tail and not (
        isinstance(tail[0], Summary)
        and tail[0].source == join.name
        and all(m.op == "distinct" for m in tail[0].metrics)
    ):
        return None
    if not (
        isinstance(first, Games)
        and isinstance(last, Games)
        and isinstance(join, Match)
        and first.steps
        and last.steps
        and (join.left, join.right) == (first.name, last.name)
        and first.steps[-1] == Context(field="all_star", value="before")
        and last.steps[-1] == Context(field="all_star", value="after")
        and first.steps[:-1] == last.steps[:-1]
        and first.model_copy(update={"steps": last.steps, "name": last.name}) == last
    ):
        return None
    common = first.selection().model_copy(update={"steps": first.steps[:-1]})
    changed, notes = refine(common, query, resolver=resolver)
    if (
        changed.season_type != "Regular Season"
        or changed.groups != common.groups
        or any(getattr(s, "field", None) == "all_star" for s in changed.steps)
    ):
        raise Clarification("Keep both sides of the break, or ask for a new sample?")
    data = previous.model_dump()
    for stage in data["stages"][:2]:
        stage.update(changed.model_dump(include={"player_ids", "opponent_ids"}))
        stage["steps"] = [*changed.steps, stage["steps"][-1]]
    return StudyRequest.model_validate(data), notes


def _refine_study(previous, query, resolver):
    """Apply an edit to one unambiguous source, preserving the qualifying calculation."""
    if pair := _break_pair(previous, query, resolver):
        return pair
    source, *tail = previous.stages
    if (
        isinstance(source, Ratings)
        and not tail
        and (source.player_ids or source.rank and source.rank.focus_id)
    ):
        return _refine_rating(previous, source, query, resolver)
    if (
        not isinstance(source, Games)
        or source.window
        or source.opposed
        or source.grid
        or source.bands
        or source.subtotals
        or len(tail) > 1
        or tail
        and (
            not isinstance(tail[0], Summary)
            or tail[0].source != source.name
            or (
                any(m.op != "distinct" for m in tail[0].metrics)
                and not _game_frequency(source, tail[0])
                and not _pooled_totals(source, tail[0])
            )
        )
    ):
        raise Clarification("Which sample or comparison step should change?")
    selection = source.selection()
    focus = source.rank and source.rank.focus_id
    if focus:
        # Expose the named subject to the usual replacement and conflict
        # checks, then keep the other peers in the source for ranking.
        target = source.subject + "_ids"
        selection = selection.model_copy(update={target: (focus,)})
    frequency = tail and _game_frequency(source, tail[0])
    if frequency:
        # Refine the denominator grouping. The event is still evaluated
        # once per game before counts are rolled up to that grouping.
        selection = selection.model_copy(update={"group_by": tail[0].by})
    changed, notes = refine(selection, query, resolver=resolver)
    data = previous.model_dump()
    stage = data["stages"][0]
    stage.update(changed.model_dump(include={"player_ids", "season_type", "opponent_ids", "steps"}))
    if focus:
        stage[target] = None
        stage["rank"]["focus_id"] = getattr(changed, target)[0]
    if changed.groups != selection.groups:
        if focus:
            stage["rank"]["within"] = [key for key in changed.groups if key != source.subject]
        elif any(s.rank and (s.rank.top or s.rank.within) for s in previous.stages):
            raise Clarification("Group qualifying games or split the existing ranks?")
        stage["by"] = (*changed.groups, "game") if frequency else changed.groups
        stage["minimums"] = changed.analysis.minimums
        if tail:
            # A count by month needs the month in both the qualifying
            # population and the final count, without changing its unit.
            added = tuple(key for key in changed.groups if key not in selection.groups)
            data["stages"][1]["by"] = tail[0].by + added
    elif tail and re.search(r"\bby (\w+)$", normalize(query)):
        raise Clarification("List the groups separately or count distinct groups?")
    try:
        return StudyRequest.model_validate(data), notes
    except ValidationError as exc:
        raise Clarification("That change conflicts with the qualifying sample.") from exc


def _game_edit(previous, words, conditions, window, notes, data):
    leftover, prior = previous_game(words)
    if prior and not leftover:
        if window:
            raise Clarification("Apply the prior-game condition before or after the window?")
        side = prior[0].side

        def same_scope(step):
            return (
                isinstance(step, Context)
                and step.field in {"previous_result", "previous_venue"}
                and step.side == side
            ) or (
                isinstance(step, Threshold)
                and step.stat == "previous_margin"
                and step.owner == side
            )

        if any(same_scope(c) and c not in previous.steps for c in conditions):
            raise Clarification("Which previous-game filter should be changed?")
        data["steps"] = [s for s in previous.steps if not same_scope(s)] + prior
        return True
    rest, extras, side, comparison = contexts(words, history=bool(previous.end_season))
    locations = {
        "home": "home",
        "at home": "home",
        "home games": "home",
        "away": "away",
        "road": "away",
        "on the road": "away",
        "road games": "away",
        "away games": "away",
        "as a visitor": "away",
        "neutral": "neutral",
        "at neutral sites": "neutral",
        "neutral site games": "neutral",
    }
    if rest in locations:
        extras.append(Location(venue=locations[rest]))
    elif rest in {"off the bench", "as a starter", "as a reserve", "when starting"}:
        if previous.subject != "player":
            raise Clarification("Select player games to apply a starter or bench role.")
        role = "bench" if rest in {"off the bench", "as a reserve"} else "starter"
        extras.append(Context(field="role", value=role))
    elif rest:
        state = extract_state(rest, notes)
        if not state or state[0] or state[2]:
            return False
        extras.extend(state[1])
    if not extras and not comparison:
        return False
    if window:
        raise Clarification("Apply this filter before or after the existing window?")
    fields = {c.field for c in extras if isinstance(c, Context)}
    if any(getattr(c, "op", None) in ("not", "or") for c in extras):
        fields.add("arena")
    if "cup_stage" in fields and previous.season_type != "Regular Season":
        raise Clarification("Cup rounds require a regular-season sample.")
    if side or comparison:
        if previous.season_type != "Regular Season" or previous.start_date or previous.end_date:
            raise Clarification("Which regular-season dates should apply to this split?")
        fields.add("all_star")
        if comparison:
            if previous.sequence or (
                ("game" in previous.groups or previous.limit)
                and previous.metric not in SCORE_STATES
            ):
                raise Clarification("Compare whole samples or the existing ranked results?")
            data["group_by"] = tuple(dict.fromkeys((*previous.groups, "all_star")))
        elif "all_star" in previous.groups:
            raise Clarification("Select one side or preserve the All-Star comparison?")
    if fields & {"calendar_day", "calendar_month"}:
        if previous.start_date or previous.end_date:
            raise Clarification("Replace the existing dates or filter within them?")
        fields.update(("calendar_day", "calendar_month"))
    if fields & {"weekday", "day_type"}:
        fields.update(("weekday", "day_type"))
    state = any(isinstance(c, Threshold) for c in extras)
    # Replace a set of physical buildings as a unit. Never flatten Boolean
    # conditions that also constrain another dimension of the sample.
    site_sets = [
        step
        for step in previous.steps
        if "arena" in fields
        and isinstance(step, Logic)
        and step.op in ("or", "not")
        and all(isinstance(s, Context) and s.field == "arena" for s in step.conditions)
    ]
    remaining = [s for s in previous.steps if s not in site_sets]
    replaced = [
        c
        for c in walk_conditions(remaining)
        if getattr(c, "field", None) in fields
        or (isinstance(c, Location) and any(isinstance(s, Location) for s in extras))
        or (state and isinstance(c, Threshold) and c.stat in SCORE_STATES)
    ]
    if any(c not in previous.steps for c in replaced):
        raise Clarification("Which part of the existing condition should change?")
    if state and previous.metric in SCORE_STATES:
        raise Clarification("Change the ranking measure or add a game condition?")
    data["steps"] = [s for s in remaining if s not in replaced] + extras
    return True


def refine(previous, query, *, resolver=player_id):
    if isinstance(previous, StudyRequest):
        return _refine_study(previous, query, resolver)
    if previous.matchup or previous.basis != "game":
        raise Unsupported("Edit the paired or event sample directly to keep its evidence scope.")
    words, replace = _change(query)
    notes = []
    data = previous.model_dump()
    conditions = list(walk_conditions(previous.steps))
    window = any(isinstance(s, Last) for s in conditions)
    if _game_edit(previous, words, conditions, window, notes, data):
        check_bubble(words, previous)
    elif _COMPETITION.fullmatch(words):
        if not words.endswith("regular season") and (
            {"all_star", "cup_stage"}.intersection(previous.groups)
            or any(getattr(s, "field", None) in {"all_star", "cup_stage"} for s in conditions)
        ):
            raise Clarification(
                "Remove the All-Star or NBA Cup split before switching to playoffs."
            )
        if previous.game_ids or previous.start_date or previous.end_date:
            raise Clarification("Which dates or games should apply in the new competition?")
        if words.endswith("regular season") and (
            {"round", "series"}.intersection(previous.groups)
            or any(
                getattr(s, "field", None) in {"round", "situation"}
                or getattr(s, "stat", None) == "series_game"
                for s in conditions
            )
            or previous.calculation
            in {"series_wins", "series_losses", "series_count", "titles", "appearances", "drought"}
        ):
            raise Clarification("Which playoff restrictions should be removed?")
        data["season_type"] = "Regular Season" if words.endswith("regular season") else "Playoffs"
    elif match := re.fullmatch(r"(?:against|vs|versus) (?:the )?(.+)", words):
        opponent = opponent_id(match[1], previous, notes)
        if not opponent or opponent in (previous.team_ids or ()):
            raise Clarification("Name a different NBA team as the opponent.")
        if any(isinstance(s, Teams) and s.side == "opponent" for s in conditions) or (
            window and not previous.opponent_ids
        ):
            raise Clarification("Select games against this opponent before or after the window?")
        if len(previous.opponent_ids or ()) > 1:
            raise Clarification("Which opponent should be replaced?")
        data["opponent_ids"] = [opponent]
    elif match := re.fullmatch(
        r"(?:split )?by (month|season|venue|opponent|outcome|arena|weekday|day of (?:the )?week|"
        r"day type|calendar month|calendar day|previous result|previous venue|(?:nba )?cup stage)",
        words,
    ):
        if previous.sequence or ("game" in previous.groups and previous.metric not in SCORE_STATES):
            raise Clarification("Group whole games or the existing ranked results?")
        group = (
            "weekday"
            if match[1].startswith("day of")
            else match[1].removeprefix("nba ").replace(" ", "_")
        )
        if group == "cup_stage" and previous.season_type != "Regular Season":
            raise Clarification("Cup rounds require a regular-season sample.")
        if group in {"previous_result", "previous_venue"}:
            excluded = previous_game("by " + group)[1][0]
            if excluded not in previous.steps:
                if window:
                    raise Clarification("Exclude season openers before or after selecting games?")
                data["steps"] = [*previous.steps, excluded]
        data["group_by"] = tuple(dict.fromkeys((*previous.groups, group)))
    elif match := re.fullmatch(r"when (he|they) (.+)", words):
        if match[1] == "he" and (
            previous.subject != "player" or len(previous.player_ids or ()) != 1
        ):
            raise Clarification("Which player should meet the condition?")
        rest, predicates = extract_conditions(canonicalize(match[2]), notes=notes)
        if rest != "!" or len(predicates) != 1 or "stat" not in predicates[0]:
            raise Unsupported("Give one game statistic and threshold for this follow-up.")
        predicate = predicates[0]
        existing = [
            s
            for s in conditions
            if isinstance(s, Threshold) and s.stat == predicate["stat"] and s.owner == "subject"
        ]
        if existing:
            if (
                len(existing) != 1
                or existing[0] not in previous.steps
                or (existing[0].min_value is None) != ("min_value" not in predicate)
                or (existing[0].max_value is None) != ("max_value" not in predicate)
            ):
                raise Clarification("Which existing threshold should change?")
            steps = list(data["steps"])
            steps[previous.steps.index(existing[0])] = predicate
            data["steps"] = steps
        elif window:
            raise Clarification("Apply this condition before or after selecting recent games?")
        else:
            data["steps"] = [*data["steps"], predicate]
    elif replace:
        if previous.subject != "player" or len(previous.player_ids or ()) != 1:
            raise Clarification("Which player should be replaced?")
        pid = _replacement(words, previous, resolver)
        if pid == previous.split_by_player or any(
            isinstance(s, Presence) and s.player_id == pid for s in conditions
        ):
            raise Clarification("Name a player distinct from the participation conditions.")
        data["player_ids"] = [pid]
    else:
        raise Unsupported("Specify the player, opponent, competition, game condition or grouping.")
    try:
        result = type(previous).model_validate(data)
        return split_result(result, tuple(notes), existing=previous.groups, question=words)
    except ValidationError as exc:
        raise Clarification("That change conflicts with the existing sample or grouping.") from exc
