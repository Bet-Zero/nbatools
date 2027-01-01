"""Apply one contextual edit to a validated request. No server-side conversation state."""

import re

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import player_identity_context
from nbatools.engine.models import (
    ATTEMPTS,
    Last,
    Outcome,
    Presence,
    Teams,
    Threshold,
    walk_conditions,
)
from nbatools.engine.study.models import Games, Ratings, StudyRequest, Summary
from nbatools.interpretation.calendar import date_edit
from nbatools.interpretation.language import (
    Clarification,
    Unsupported,
    normalize,
    player_id,
    question_words,
)
from nbatools.interpretation.measures import canonicalize, extract_conditions
from nbatools.interpretation.plans import regroup_minimum
from nbatools.interpretation.qualification import attempt_units
from nbatools.interpretation.splits import edit_split
from nbatools.interpretation.subjects import _RESERVED, opponent_id


def _change(query):
    text = question_words(normalize(query))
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


def _refine_study(previous, query, resolver):
    """Apply an edit to one unambiguous source, preserving the qualifying calculation."""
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
    stage.update(
        changed.model_dump(
            include={"player_ids", "season_type", "opponent_ids", "steps", "start_date", "end_date"}
        )
    )
    if focus:
        stage[target] = None
        stage["rank"]["focus_id"] = getattr(changed, target)[0]
    if changed.groups != selection.groups:
        if focus:
            stage["rank"]["within"] = [key for key in changed.groups if key != source.subject]
        elif any(s.rank and (s.rank.top or s.rank.within) for s in previous.stages):
            raise Clarification("Group qualifying games or split the existing ranks?")
        stage["by"] = (*changed.groups, "game") if frequency else changed.groups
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
    if dates := date_edit(words, previous, notes, window=window):
        data.update(dates)
    elif _COMPETITION.fullmatch(words):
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
    elif match := re.fullmatch(r"(?:split )?by (month|season|venue|opponent|outcome)", words):
        if previous.sequence or "game" in previous.groups:
            raise Clarification("Group whole games or the existing ranked results?")
        data["group_by"] = tuple(dict.fromkeys((*previous.groups, match[1])))
    elif (previous.split_by_player or previous.rank and previous.groups == ("player",)) and (
        outcome := re.fullmatch(r"(?:in )?(?:only )?(wins|losses|w|l)(?: only)?", words)
    ):
        existing = [s for s in conditions if isinstance(s, Outcome)]
        steps = list(data["steps"])
        change = {"wl": outcome[1][0].upper()}
        if existing:
            if len(existing) != 1 or existing[0] not in previous.steps:
                raise Clarification("Which win or loss condition should change?")
            steps[previous.steps.index(existing[0])] = change
        elif window:
            raise Clarification("Apply the outcome before or after selecting recent games?")
        else:
            steps.append(change)
        data["steps"] = steps
    elif match := re.fullmatch(r"when (he|they) (.+)", words):
        if match[1] == "he" and (
            previous.subject != "player" or len(previous.player_ids or ()) != 1
        ):
            raise Clarification("Which player should meet the condition?")
        clause = canonicalize(match[2])
        if previous.metric in ATTEMPTS:
            line = getattr(previous, "analysis", None)
            measures = line.measures if line else (previous.metric,)
            clause = attempt_units(clause, measures=measures)
            if clause.split()[-1] in ATTEMPTS.values():
                clause = re.sub(r"^(?:had|has|have) ", "", clause)
        rest, predicates = extract_conditions(clause, notes=notes)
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
    elif updated := edit_split(
        previous, words, conditions, lambda name: _replacement(name, previous, resolver)
    ):
        data = updated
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
        changed = type(previous).model_validate(data)
        return regroup_minimum(previous, changed, notes), tuple(notes)
    except ValidationError as exc:
        raise Clarification("That change conflicts with the existing sample or grouping.") from exc
