"""Translate basketball questions into ordered selections and a separate measurement."""

import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import player_identity_context, resolve_team
from nbatools.data.player_games import BOX
from nbatools.data.ratings import RATINGS
from nbatools.engine import AnalysisRequest, PlayerGameRequest
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.context import (
    dated_games,
    extract_basis,
    extract_context,
    winner_question,
)
from nbatools.interpretation.language import (
    Clarification,
    Resolver,
    Unresolved,
    Unsupported,
    normalize,
    player_id,
    question_words,
    unique,
)
from nbatools.interpretation.logic import compile_conditions
from nbatools.interpretation.measures import (
    METRICS as _STATS,
)
from nbatools.interpretation.measures import (
    PER_GAME,
    PLAYER_RATES,
    RATES,
    achievement_words,
    allowed_measure,
    canonicalize,
    extract_attempt_floor,
    extract_conditions,
    extract_game_floor,
    verify_basis,
    verify_rate_owners,
)
from nbatools.interpretation.measures import (
    STAT as _METRIC,
)
from nbatools.interpretation.plans import (
    first_games,
    opponent_production,
    role_condition,
    role_production,
    verify_meaning,
)
from nbatools.interpretation.rotations import rotation_question
from nbatools.interpretation.sequences import extract_sequence, extract_window
from nbatools.interpretation.subjects import (
    direct_ids,
    full_names,
    subjects,
    team_meetings,
)
from nbatools.interpretation.views import count_games, extract_view

_DIRECTION = {
    "most": "desc",
    "highest": "desc",
    "descending": "desc",
    "desc": "desc",
    "top": "desc",
    "best": "desc",
    "fewest": "asc",
    "lowest": "asc",
    "ascending": "asc",
    "asc": "asc",
    "bottom": "asc",
    "worst": "asc",
}
# Leave negation, alternatives and unsupported modifiers unconsumed.
_LINKS = set(
    (
        "in for by of the a an nba league during someone player players team teams "
        "among did do does on what which who "
        "when where had have has with they he his their was were is are and such qualifying "
        "matching season please me tell get score scored games game times appearances play played "
    ).split()
)


@dataclass
class _Slots:
    notes: list[str] = field(default_factory=list)
    directions: list[str] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    modes: list[str] = field(default_factory=list)
    rank: bool = False
    list_games: bool = False
    comparison: bool = False


def _consume(words: list[str], slots: _Slots):
    unresolved = []
    for i, word in enumerate(words):
        if word == "record":
            slots.modes.append("record")
        elif word in _STATS:
            slots.metrics.append(_STATS[word])
            if word in PER_GAME:
                slots.modes.append("average")
        elif word in _DIRECTION:
            slots.directions.append(word)
        elif word in {"average", "averaged", "averages", "averaging", "avg"}:
            slots.modes.append("average")
        elif word in {"total", "totals", "sum", "combined"}:
            slots.modes.append("total")
        elif word in {"count", "frequency"}:
            slots.modes.append("count")
        elif word in {
            "rank",
            "ranked",
            "ranking",
            "leaders",
            "leaderboard",
            "led",
            "leads",
            "leader",
            "leading",
            "sort",
        }:
            slots.rank = True
        elif word in {"show", "list", "log", "find", "logs", "display"}:
            slots.list_games = True
        elif word in {"compare", "comparison"}:
            slots.comparison = True
        elif word not in _LINKS:
            unresolved.append(i)
    if unresolved:
        start = unresolved[0]
        stop = start + 1
        while stop in unresolved:
            stop += 1
        raise Unresolved(" ".join(words[start:stop]))


def _ranking(slots, *, automatic, limited, defense):
    """Read explicit numerical order independently from basketball evaluations."""
    words = set(slots.directions)
    if limited and words - {"top", "bottom"}:
        # In "top five highest ratings" top five sets the size of the list.
        words -= {"top", "bottom"}
    order = _DIRECTION
    if defense:
        if not words and automatic:
            words.add("best")
        if words.intersection({"best", "worst", "top", "bottom"}):
            order = order | {"best": "asc", "top": "asc", "worst": "desc", "bottom": "desc"}
            slots.notes.append("Lower values rank better on defense.")
    return unique(
        [order[w] for w in words], "Rank highest or lowest first?", "desc" if automatic else None
    )


def interpret(
    query: str, *, resolver: Resolver = player_id
) -> tuple[PlayerGameRequest | StudyRequest, tuple[str, ...]]:
    """Translate the complete question and report applied defaults without querying statistics."""
    with player_identity_context():
        text = question_words(normalize(query))
        request, notes = _translate(text, resolver)
        verify_meaning(text, request)
        return request, notes


def _translate(text: str, resolver: Resolver):
    text = re.sub(r"\b(best|worst) (3 point|3pt) shooting team\b", r"\1 \2 shooting teams", text)
    text = re.sub(
        r"\b(best|worst|(?:top|bottom) \d+) (?:defen[cs]es?|defensive teams?) "
        r"(?:(?:by|in) )?(points allowed|opponent ppg|defensive rating|drtg)\b",
        r"\1 \2",
        text,
    )
    if re.search(
        r"\b(?:best|worst|(?:top|bottom) \d+) (?:team defen[cs]e|defen[cs]e|defensive teams?)\b",
        text,
    ) and not re.search(r"\b(?:points allowed|opponent ppg|defensive ratings?|drtg)\b", text):
        raise Clarification("Rank defenses by points allowed per game or defensive rating?")
    if re.match(r"^(?:when|(?:on )?(?:what|which) dates?) (?:will|do|does) ", text):
        raise Unsupported("Search can list completed games. Upcoming schedules are unavailable.")
    if re.match(r"^(?:what|how) about\b", text):
        raise Clarification("Which previous question should this change apply to?")
    if re.search(r"\b(?:best|worst) shooter\b", text):
        raise Clarification("Which shooting measure? Choose FG%, 3P%, eFG% or TS%.")
    if not text or len(text.split()) > 128:
        raise Clarification("Ask a single basketball question.")
    if text.count("(") != text.count(")") or text.count("(") > 8:
        raise Clarification("Check the parentheses around the conditions.")
    from nbatools.interpretation.studies import team_history

    if history := team_history(text, resolver):
        return history
    if re.search(
        r"\b(?:when|with|without|against|versus|vs|by|excluding|except|per|and|or)$", text
    ):
        raise Clarification("Finish the condition or relationship at the end of the question.")
    text = re.sub(r"(?<=\w)\s*@\s*(?=[a-z])", " at ", text)
    if "@" in text:
        raise Unsupported("Use names and write against to identify an opponent.")
    if rotations := rotation_question(text, resolver):
        return rotations
    if re.search(
        r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekday|weekend)s?\b",
        text,
    ):
        raise Unsupported("Filtering by day of the week is unavailable. Use specific dates.")
    if re.search(r"\b(?:injured|injury|healthy|inactive)\b", text):
        raise Unsupported("Appearance records cannot establish an injury or health status.")
    if re.search(r"\b(?:on|off) (?:the )?(?:court|floor)\b", text) and not re.search(
        r"\bon(?: */ *| (?:and |vs |versus )?)off\b", text
    ):
        raise Unsupported("On-court comparisons require rotation coverage for specific games.")
    if re.search(r"\b(?:(?:point|shooting) guards?|(?:power|small) forwards?)\b", text):
        raise Unsupported("Position evidence covers guards, forwards and centers.")
    # Unqualified period shot attempts use the box-score FGA basis. A
    # specific three or free throw attempt phrase must keep its own unit.
    text = re.sub(
        r"\b(q[1-4]|[12]h|(?:first|second|third|fourth) quarter) attempts\b", r"\1 total fga", text
    )
    from nbatools.interpretation.frequency import frequency_question
    from nbatools.interpretation.matchups import matchup_line

    text = team_meetings(text)
    if paired := matchup_line(text):
        return paired
    if occurrence := frequency_question(text, lambda words: _measurement(words, resolver)):
        return occurrence
    return _measurement(text, resolver)


def _record_words(text):
    """Identify requests for actual record games, including repeated highs by one holder."""
    text = re.sub(r"\b(in|for) 1 (single )?game\b", r"\1 a \2game", text)
    single = re.search(r"\b(?:single game|in a game|season high|season low)\b", text)
    if not single:
        return text, False
    records = re.search(r"\b(tie|ties|tied|holders?|record|share|shared)\b", text)
    if records:
        text = re.sub(
            r"^(?:show |list )?(?:all )?(?:tied )?(?:record )?holders? (?:of|for) (?:the )?",
            "who had the ",
            text,
        )
        text = re.sub(
            r"^((?:which (?:players?|teams?)|who)) (?:hold|holds|held|share|shared|tied)"
            r"(?: for)? (?:the )?",
            r"\1 had the ",
            text,
        )
        text = re.sub(r"\b(?:including|include|with) (?:all )?ties\b", " ", text)
        text = re.sub(r"\brecord (?:for|in)\b", "high in", text)
        text = re.sub(r"\b(high|low) for\b", r"\1 in", text)
    return " ".join(text.split()), bool(records)


def _measurement(text, resolver):
    from nbatools.interpretation.stat_lines import named_columns, stat_line
    from nbatools.interpretation.studies import study_line

    text, record_games = _record_words(text)
    text = winner_question(text)
    if re.fullmatch(
        r"(?:what (?:is|was) (?:the )?)?(?:score|scores|scored)(?: yesterday| today)?", text
    ):
        raise Clarification("Which team or game should the score be for?")
    if re.search(r"\b(?:highest|lowest) scoring game (?:in|during) a (?:win|loss)\b", text):
        raise Clarification("Do you want a player's or a team's single-game points?")
    text = re.sub(r"\b(highest|lowest) scoring game by\b", r"\1 points in a game by", text)
    text = re.sub(
        r"^((?:what (?:is|was) (?:the )?)?)(highest|lowest) scoring game\b",
        r"\1\2 combined points in a game",
        text,
    )
    text = re.sub(
        r"\b(highest|lowest) combined score\b(?! (?:in|per) (?:a )?game)",
        r"\1 combined points in a game",
        text,
    )
    text = re.sub(
        r"\b(?:what|which) (?:nba )?game (?:had|has|featured) (?:the )?"
        r"(most|fewest|highest|lowest) combined (?:points|score)\b",
        r"\1 combined points in a game",
        text,
    )
    explicit_extreme = re.search(r"\b(?:career|season) (?:high|low)s?\b", text)
    if explicit_extreme and re.search(r"\b(?:ppg|apg|rpg|per game|averag\w*)\b", text):
        raise Clarification("Choose a single-game high or low, or a season average.")
    text = re.sub(r"\bwin rate\b", "win percentage", text)
    # On-court player possessions cannot be inferred from team pace.
    text = re.sub(r"\bper 36(?!\d| (?:minutes?|mins?|possessions?)\b)", "per 36 minutes", text)
    if re.search(r"\bper 100 (?:possessions?|poss)\b", text):
        if re.search(r"\b(?:player|players)\b", text):
            raise Unsupported(
                "Per-player possession counts are not verified. Choose a team rating."
            )
        text = re.sub(
            r"\b(points allowed|opponent points|points scored|points|pts|net points)"
            r" per 100 (?:possessions?|poss)\b",
            lambda m: (
                "defensive rating"
                if m[1] in ("points allowed", "opponent points")
                else "net rating"
                if m[1] == "net points"
                else "offensive rating"
            ),
            text,
        )
    if study := study_line(text, resolver):
        return study
    text, dates_requested = dated_games(text)
    series_dates = dates_requested and "clincher" in text.split()
    if re.search(r"\b(?:team (?:first|last) \d+|(?:first|last) \d+ team games?)\b", text):
        raise Clarification(
            "Specify a player, measure and team-game window, or ask for a team's own games."
        )
    if "league average" in text:
        raise Clarification(
            "Choose a pooled league statistic or specify a comparison with the league average."
        )
    if line := stat_line(text):
        return line
    if re.search(r"\b(?:vs|versus)\b", text):
        # A bare list of names gets the same stat line as a bare pair.
        # Measured questions still need the relationship grammar below.
        notes = []
        pair_words, dates = extract_calendar(text, notes, [])
        names = re.split(
            r" (?:vs|versus) ", pair_words.removeprefix("compare ").removesuffix(" in")
        )
        if len(names) > 1 and not any(resolve_team(name).is_confident for name in names):
            ids = [resolver(name) for name in names]
            if all(ids):
                if len(set(ids)) < len(ids):
                    raise Clarification("Choose different players for the comparison.")
                return AnalysisRequest.model_validate(
                    dict(
                        **dates,
                        player_ids=ids,
                        analysis=dict(
                            version="1", measures=["avg_pts", "avg_reb", "avg_ast", "fg_pct"]
                        ),
                    )
                ), tuple(
                    [*notes, "Separate player appearances. Add head to head for opposing games."]
                )
    text = re.sub(
        r"\b(?:(?:win loss|w l) records?|records|(?<!in )wins and losses)\b", "record", text
    )
    text, game_ids = direct_ids(text)
    text = full_names(text, resolver)
    text, basis = extract_basis(text, game_ids)
    individual_role = re.search(
        r"\b(?:a (?:reserve|starter|bench player)|"
        r"(?:bench|reserve|starter) (?:players?|scorers?))\b",
        text,
    ) or (re.search(r"\b(?:leaders?|leaderboard)\b", text) and not re.search(r"\bteams?\b", text))
    text, allowed = allowed_measure(canonicalize(text))
    text = achievement_words(text)
    text = re.sub(
        r"\b(in|during) (?:a single|1(?: single)?) (win|loss|victory|defeat)\b",
        r"\1 a \2",
        text,
    )
    text = re.sub(
        rf"\b(\d{{1,3}}) (best|worst|highest|lowest) ((?:{_METRIC} )?games)\b",
        lambda m: ("top " if m[2] in {"best", "highest"} else "bottom ") + m[1] + " " + m[3],
        text,
    )
    # A double-double is a Boolean per appearance. A minimum count
    # therefore applies to the sample of matching games.
    text = re.sub(
        r"^(?:(?:list|show) )?(?:all |which )?players with "
        r"(?:at least (\d+)|(\d+)\+) (triple_double|double_double)\b",
        lambda m: f"players with {m[3]} minimum {m[1] or m[2]} games",
        text,
    )
    slots = _Slots()
    individual = re.search(
        r"\b(?:who|which player|leaders?|players|rank(?:ed)?|top|bottom)\b", text
    )
    collective_role = re.search(
        rf"\b(?:bench|starters?|reserves?) (?:total |average )?{_METRIC}\b", text
    )
    text, context = extract_context(text, slots.notes)
    if context.calculation:
        slots.modes.append(context.calculation)
    if "first" in text.split():
        text = re.sub(r"\b(?:in|of) (?:each|every|any|a) season\b", "by season", text)
    text, view = extract_view(text)
    career_window = "career" in text.split() and "first" in text.split()
    # A four-digit game or attempt minimum can look like a calendar year.
    text, minimum = extract_game_floor(text)
    text, attempts, attempt_basis = extract_attempt_floor(text)
    dated_window = dates_requested and re.search(r"\b(?:first|last|most recent) game\b", text)
    text, calendar = extract_calendar(
        text,
        slots.notes,
        game_ids,
        historical=view.historical or series_dates or bool(dated_window),
    )
    single_stretch = bool(re.search(r"\b(?:stretch|window|span)\b", text))
    text, sequence, length = extract_sequence(text, slots.notes)
    text = " ".join(text.split())
    rolling = sequence.get("sequence") == "rolling"
    if sequence and not rolling:
        slots.modes.append("count")
        if length:
            if minimum not in {1, length}:
                raise Clarification("Choose one minimum streak length.")
            minimum = length
    limits = []

    def limit(m):
        # Keep the direction for _consume, which reads it once.
        limits.append(int(m[2]))
        return m[1]

    text = re.sub(r"\b(top|bottom) (\d+)\b", limit, text)
    ranked_games = re.search(rf"\b(?:top|bottom|best|worst) (?:{_METRIC} )?games?\b", text)
    one_outcome = re.search(
        r"\b(?:in|during) (?:a|1) (?:single )?(?:win|loss|victory|defeat)\b", text
    ) and re.search(r"\b(?:highest|lowest|most|fewest|best|worst|top|bottom)\b", text)
    # A direction alone must not be turned into a ranking by appearances.
    unqualified_extreme = re.search(r"\b(?:high|low)s?\b|\b(?:best|worst) game\b", text)
    game_extreme = bool(explicit_extreme or ranked_games or one_outcome) or bool(
        re.search(
            rf"\b(?:in|for) (?:a|1) (?:single )?game\b|"
            rf"\bsingle game (?:{_METRIC})\b|"
            rf"\b(?:highest|lowest|best|worst|top|bottom) (?:{_METRIC}) games?\b|"
            rf"\b(?:{_METRIC}) (?:high|low)\b|\b(?:high|low)s? (?:in )?(?:{_METRIC})\b",
            text,
        )
    )
    text = re.sub(r"\bsingle game\b", "game", text)
    text = re.sub(r"\b(high|low)s?\b", lambda m: "highest" if m[1] == "high" else "lowest", text)
    count_unit = view.count
    text, window = extract_window(text, slots.notes)
    if (sequence and not rolling) or re.search(r"\b(?:when|where|with|record)\b", text):
        text = re.sub(r"(?<!\d )(?<!\+ )(double_double|triple_double)\b", r"1+ \1", text)
    remaining, conditions = extract_conditions(" ".join(text.split()), period=context.period)
    markers = iter(range(len(conditions)))
    remaining = re.sub("!", lambda m: f"!{next(markers)}", remaining)
    text, scope = subjects(
        remaining,
        conditions,
        calendar["season"],
        calendar["season_type"],
        slots.notes,
        resolver,
        end_season=calendar["end_season"],
        lineup=basis == "lineup",
        context=context,
        team_scope=context.teams
        or allowed is not None
        or bool((RATINGS | {"opp_pts", "combined_pts"}).intersection(remaining.split())),
    )
    text = re.sub(r"\( *\)", " ", text)
    text = context.bind(text, conditions)
    if window:
        words, conditions, steps = window.compile(text, conditions)
    else:
        words, conditions = compile_conditions(text, conditions)
        steps = conditions
    text = " ".join(words)
    text, count_unit = count_games(
        text, count_unit, scope, conditions, player_population=context.players
    )
    if (
        not scope.players
        and not scope.teams
        and re.search(r"\b(?:he|his)\b", text)
        and not (individual or re.search(r"\b(?:players?|most|fewest|best|worst)\b", text))
    ):
        raise Clarification("Whose games should this condition apply to?")
    if (
        not scope.players
        and not scope.teams
        and scope.opponents
        and not scope.team
        and not (individual or re.search(r"\b(?:most|fewest|best|worst|players?)\b", text))
    ):
        raise Clarification("Whose games against that opponent should be measured?")
    role_team = (
        not individual_role
        and not scope.players
        and not count_unit
        and not re.search(r"\bplayers?\b", text)
        and (any(step.get("field") == "role" for step in steps) or "role" in view.dimensions)
        and (
            (bool(scope.teams) or collective_role)
            and not re.search(r"\b(?:who|which player|players?)\b", text)
            or bool(re.search(r"\bteams?\b", text))
            or "team" in view.dimensions
            and not individual
        )
    )
    team_population = role_team or (
        context.players
        and scope.teams
        and not scope.players
        and not individual
        and (not individual_role or re.search(r"\b(?:games|times)\b", text))
        and not count_unit
    )
    if team_population and re.search(r"\bhow many (?:games|times)\b", text):
        slots.modes.append("distinct_games")
        text = re.sub(r"\bhow many (?:games|times)\b", " ", text)
    role_tests = [s for s in steps if s.get("stat") and not s.get("owner")] if role_team else []
    if role_team and not role_tests and "record" in text.split():
        raise Clarification("Which starter or bench condition should qualify the team’s record?")
    measured_words = text
    text = re.sub(r"\bper game\b", "average", text)
    quantity = bool(re.search(rf"\bhow many (?:total )?{_METRIC}\b", text))
    text = re.sub(r"\bhow many\b", " " if quantity else "count", text)
    if re.search(r"\b(?:stats|statistics)\b", text):
        if not scope.players and not scope.teams:
            raise Clarification("Whose statistics would you like?")
        text = re.sub(r"\b(?:stats|statistics)\b", " ", text)
        if not any(word in _STATS for word in text.split()):
            if basis == "game" and not context.period and not sequence:
                slots.metrics.extend(
                    ("pts", "reb", "ast", "stl", "blk", "tov", "fg_pct", "fg3_pct", "ft_pct")
                )
                slots.notes.append(
                    "Counting statistics per game and combined shooting percentages."
                )
            else:
                slots.metrics.append("pts")
                slots.notes.append(
                    "Points per game shown with totals for other available box scores."
                )
    _consume(text.split(), slots)
    named = bool(scope.teams if scope.team or team_population else scope.players)
    if explicit_extreme and not (named or individual) and len(slots.directions) > 1:
        raise Clarification("Rank all players’ highs or lows, or give one player’s full name?")
    if slots.metrics in (["double_double"], ["triple_double"]) and not scope.players:
        # A team or league total counts player achievements, including
        # multiple players in the same game. A leaderboard keeps the player.
        if scope.team or ("team" in view.dimensions and "player" not in view.dimensions):
            scope.team = False
            team_population = True
        elif (
            (quantity or "total" in slots.modes)
            and not (slots.rank or slots.directions or "player" in view.dimensions)
            and not re.search(r"\b(?:who|which players?)\b", text)
        ):
            scope.overall = True
        if scope.overall or team_population:
            slots.notes.append("Counting individual achievements across qualifying appearances.")
    if count_unit:
        slots.modes.append(count_unit)
        scope.overall = True
    primary = "team" if team_population else scope.subject
    if basis == "lineup":
        primary = "lineup"
    group = view.grouping(primary, scope.overall)
    if len(scope.teams) > 1 and {"combined", "combined_pts"}.intersection(text.split()):
        raise Clarification(
            "Combine both scores in head-to-head games or sum separate team totals?"
        )
    if len(scope.players) > 1 and {"combined", "combined_pts"}.intersection(text.split()):
        raise Unsupported("A combined total across different players is unavailable.")

    if allowed and (not scope.team or slots.metrics != [allowed] or role_team):
        raise Clarification("Choose one team defensive statistic to measure in opposing boxes.")
    rank = _ranking(
        slots,
        automatic=slots.rank or (not named and not scope.overall),
        limited=bool(limits),
        defense=allowed or {"def_rating", "opp_pts"}.intersection(slots.metrics),
    )
    if (
        basis != "lineup"
        and len(scope.players) > 1
        and not slots.comparison
        and (conditions or window)
    ):
        raise Clarification("Do you want a comparison or games when both players qualified?")
    if slots.comparison and max(len(scope.players), len(scope.teams)) < 2:
        raise Clarification("Which players should be compared?")
    first_cut = next((i for i, step in enumerate(steps) if "first" in step), None)
    # A list of measures for named subjects has one common population.
    # Never choose a ranking column or infer thresholds from such a list.
    if (
        len(slots.metrics) > 1
        and named
        and not rank
        and not (sequence or limits or attempts or count_unit or game_extreme)
        and basis == "game"
        and not context.period
        and (
            group == scope.subject
            or (
                len(scope.players or scope.teams) == 1
                and group
                in {
                    "player_venue",
                    (scope.subject, "outcome"),
                    (scope.subject, "venue"),
                    ("player", "role"),
                }
            )
        )
        and (not quantity or re.search(r"\bhow many total\b", measured_words))
        and not (slots.list_games and {"games", "log", "logs"}.intersection(text.split()))
        and set(slots.modes) <= {"average", "total"}
    ):
        keys = named_columns(measured_words, slots.metrics)
        floors = [dict(stat="games", minimum=minimum, by=[scope.subject])] if minimum > 1 else []
        try:
            request = AnalysisRequest.model_validate(
                dict(
                    **calendar,
                    **scope.fields(),
                    game_ids=game_ids or None,
                    steps=steps if first_cut is None else (),
                    group_by=group,
                    rank=None,
                    analysis=dict(version="1", measures=keys, minimums=floors),
                )
            )
            if first_cut is not None:
                request = first_games(
                    request, steps, first_cut, career=career_window, measures=keys
                )
            return request, tuple(slots.notes)
        except ValidationError as exc:
            raise Clarification("Check the subjects, games and stat line columns.") from exc
    metric = unique(slots.metrics, "Which statistic should the answer measure?")
    mode = unique(slots.modes, "Do you want a total, a per-game average, or a game count?")
    if (
        named
        and metric == "game_score"
        and rank
        and not mode
        and not sequence
        and group == scope.subject
    ):
        game_extreme = True
    if ranked_games and not metric:
        raise Clarification(
            "Which statistic should rank the games? Try points, assists or Game Score."
        )
    if not metric and (explicit_extreme or unqualified_extreme):
        label = explicit_extreme[0] if explicit_extreme else "single-game high or low"
        raise Clarification(f"Which statistic for the {label}? Try points, rebounds or assists.")
    if not metric and re.search(r"\b(?:score|scored)\b", text):
        if mode == "count":
            raise Clarification("Count games with points or total the points scored?")
        metric = "pts"
    if sequence and not rolling and not conditions:
        raise Clarification("What has to happen each game for the streak to continue?")
    if rolling:
        if not (rank and metric):
            raise Clarification("Give a statistic and direction for the ranked stretches.")
        candidates = scope.teams if scope.team else scope.players
        if (
            single_stretch
            and len(candidates) == 1
            and group == scope.subject
            and not (limits or slots.rank or slots.comparison)
            and re.search(r"\b(?:best|worst|highest|lowest|most|fewest)\b", text)
        ):
            limits.append(1)
    if (
        metric
        and metric not in RATES
        and not mode
        and rank
        and named
        and not (sequence or slots.comparison or view.dimensions or limits or role_team or allowed)
        and len(scope.teams if scope.team else scope.players) == 1
        and re.search(r"\b(?:highest|lowest|most|fewest)\b", text)
        and not game_extreme
    ):
        game_extreme = True
        slots.notes.append("Ranking individual games for this subject.")
    if (
        metric == "combined_pts"
        and rank
        and slots.directions
        and not (slots.modes or scope.teams or re.search(r"\bteams?\b", text))
    ):
        game_extreme = True
    if metric == "opp_pts" and not scope.team:
        raise Clarification("Points allowed measures a team’s opponents. Which team should I use?")
    if metric == "combined_pts" and scope.players:
        raise Unsupported("Combined game scores use both teams, not a sum of named players.")
    if metric == "combined_pts" and not game_extreme and not scope.teams and mode == "total":
        raise Clarification("Total both sides in which games? Specify a team or rank single games.")
    if context.calculation and metric:
        raise Clarification("Choose a playoff result or a statistical measure.")
    if context.calculation and not scope.team and context.calculation != "appearances":
        raise Unsupported("A team result cannot establish a player’s titles or series wins.")
    if mode == "record" and metric:
        raise Clarification("Do you want a record or a measured statistic?")
    if (mode == "count" or count_unit) and metric:
        raise Clarification("Do you want the number of games or a statistic over those games?")
    if basis == "on_off" and not metric:
        raise Clarification("Compare on/off plus-minus or minutes?")
    if (quantity or (basis != "game" and metric)) and not mode:
        mode = "total"
    if not metric and not steps and not named and not mode:
        raise Clarification("Which statistic should the answer measure?")
    if mode is None:
        if (
            slots.list_games
            and metric
            and not rank
            and (
                "games" in text.split()
                or window
                and {"list", "log", "logs"}.intersection(text.split())
            )
        ):
            mode = "games"
        elif metric:
            mode = (
                "total"
                if (rank and (not named or rolling) or metric in {"triple_double", "double_double"})
                else "average"
            )
        elif window and window.first and not rank:
            mode = "games"
        elif scope.team and "games" in text.split() and conditions and not rank:
            mode = "games"
        elif scope.team and not scope.overall and not slots.list_games and not rank:
            mode = "record"
        else:
            mode = "count" if rank else "games"
    if role_team and not slots.modes and not quantity and metric and not game_extreme:
        if {"most", "fewest"}.intersection(text.split()):
            mode = "total"
        elif metric not in RATES:
            mode = "average"
            slots.notes.append("Team production per game. Ask for a total to sum games.")
    if (
        (metric == "opp_pts" or allowed)
        and not slots.modes
        and not quantity
        and not game_extreme
        and metric not in RATES
    ):
        mode = "average"
        slots.notes.append("Allowed per team game. Ask for a total to sum games.")
    if mode == "average" and not metric and len(scope.players) == 1 and not rank:
        metric = "pts"
        slots.notes.append("Average interpreted as points per game.")
    if mode in {"average", "total"} and not metric:
        raise Clarification("Which statistic should the answer measure?")
    verify_basis(metric, attempts, attempt_basis)
    verify_rate_owners(steps, scope.subject)
    if metric in PLAYER_RATES and scope.team:
        raise Clarification("Give a player or player population for this rate.")
    if metric in RATINGS and not scope.team:
        raise Unsupported("Ratings and pace use team results.")
    if metric in RATES:
        if "total" in slots.modes:
            raise Clarification("Rates cannot be added. Which measurement should be totalled?")
        mode = "rate"
    if view.season_ranking:
        if not rank or not (metric or conditions or mode == "record"):
            raise Clarification("Choose a measure and sort direction for the seasons.")
        if metric and metric not in RATES and not slots.modes:
            if not {"most", "fewest"}.intersection(text.split()):
                raise Clarification("Rank seasons by total or per-game average?")
            mode = "total"
        if named and not limits:
            limits.append(1)
    if role_team and metric in PLAYER_RATES:
        raise Unsupported("Player rates require individual players. Choose a group shooting rate.")
    if game_extreme and "average" in slots.modes:
        raise Clarification("Rank single games or compare per-game averages?")
    if game_extreme and (metric or rank):
        if not metric or not rank or group != primary:
            raise Clarification("Which statistic and direction for the game ranking?")
        if role_team:
            group = ("team", "game")
            mode = "rate" if metric in RATES else "total"
        elif metric == "combined_pts" and scope.team:
            # Both team rows carry the same combined score. Group by the
            # actual game, retaining a single copy even at league scope.
            group = "game"
            mode = "high" if rank == "desc" else "low"
        elif named or record_games or ranked_games or one_outcome:
            if one_outcome and not named and not scope.team:
                slots.notes.append(
                    "Ranking individual player games. Ask for a team to compare team scores."
                )
            group = (scope.subject, "game")
            mode = "rate" if metric in RATES else "total"
        else:
            mode = "high" if rank == "desc" else "low"
        # "Best game" asks for the top rank including ties. A plural,
        # unnumbered list of games uses the normal ranked pagination.
        if (
            not limits
            and group != primary
            and not (ranked_games and ranked_games[0].endswith("games"))
        ):
            limits.append(1)
    if dates_requested and mode != "games":
        raise Clarification("Which individual games and dates should I list?")
    if mode == "count" and not sequence and not metric:
        # Keep the count's auxiliary totals on the question's box statistic.
        measured = {s["stat"] for s in steps if s.get("stat") in BOX and not s.get("owner")}
        if len(measured) == 1:
            metric = measured.pop()
    try:
        request = PlayerGameRequest(
            **calendar,
            **sequence,
            basis=basis,
            period=context.period,
            game_ids=game_ids or None,
            **scope.fields(),
            steps=steps if first_cut is None else (),
            metric=metric or "pts",
            calculation=mode,
            minimum=minimum,
            min_attempts=attempts,
            group_by=group,
            rank=rank,
            limit=unique(limits, "Choose one result limit."),
            include_ties=True if limits and rank and mode != "games" else None,
        )
        if allowed:
            if first_cut is not None:
                raise Unsupported("Opening windows for opposing box credits are unavailable.")
            request = opponent_production(request, slots.notes)
        elif role_team and window:
            if role_tests or career_window:
                raise Unsupported("Separate the team game window and the role threshold.")
            request = role_production(request, slots.notes, steps)
        elif first_cut is not None:
            request = first_games(request, steps, first_cut, career=career_window)
        elif role_tests:
            request = role_condition(request, role_tests)
        elif (
            role_team
            and metric
            and (
                mode not in {"rate", "count", "distinct_games"}
                or mode == "rate"
                and (minimum > 1 or attempts)
            )
        ):
            request = role_production(request, slots.notes)
    except ValidationError as exc:
        raise Clarification("Check the game thresholds, limits and player names.") from exc
    return request, tuple(slots.notes)


def translate(query: str, *, resolver: Resolver = player_id) -> PlayerGameRequest | StudyRequest:
    return interpret(query, resolver=resolver)[0]
