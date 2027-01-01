"""Resolve the oriented side, denominator and any signed game margins independently."""

import re

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import resolve_team
from nbatools.data.identity.franchise import franchise_team_id
from nbatools.engine.models import PlayerGameRequest
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import CALENDAR_SCOPE, extract_calendar
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.measures import canonicalize
from nbatools.interpretation.subjects import Subjects, _clubs


def group_names(text):
    words = text.split()
    ids = []
    while words:
        if words[0] in {"and", "the", "&"}:
            words.pop(0)
            continue
        for n in range(min(len(words), 5), 0, -1):
            team = resolve_team(" ".join(words[:n]))
            if team.is_confident and (team_id := franchise_team_id(team.resolved)):
                ids.append(team_id)
                del words[:n]
                break
        else:
            raise Clarification(f"Check the team name near “{words[0][:50]}”.")
    return ids


def _ranked_matrix(words, text, calendar):
    """Only a defined metric and clock establish the group. Never assume a final table."""
    if not re.search(r"\b(?:top|bottom) \d+\b", words):
        return None
    each = r"(?:each other|1 another)"
    words = re.sub(
        r"^(?:what (?:are|were) |show (?:me )?)?(?:the )?records? (?:for |of )?", "", words
    )
    words = re.sub(rf"\b(?:against|vs|versus) {each}\b", "", words)
    words = re.sub(r"\b(?:records?|among|for|of|the)\b", "", words)
    words = " ".join(words.split())
    group = re.fullmatch(
        r"(top|bottom) (\d+) (?:nba )?teams? (?:ranked )?by (final )?"
        r"(?:win (?:percentage|pct|%)|win%|winning percentage|win_pct)"
        r"( entering each game| before each game| going into each game| at season end)?",
        words,
    )
    if not group:
        raise Clarification(
            "Choose teams by win percentage and give a date, final or entering each game."
        )
    dated = re.search(r"\bas of\b", text)
    final = group[3] or group[4] == " at season end"
    entering = group[4] and not group[4].endswith("season end")
    if sum(map(bool, (dated, final, entering))) != 1 or dated and not calendar["end_date"]:
        raise Clarification(
            "Which ranking should apply? Use as of a date, final, or entering each game."
        )
    if calendar["season_type"] != "Regular Season" or calendar["end_season"]:
        raise Clarification("Rank teams in one regular season.")
    return dict(
        kind="matrix",
        ranking=dict(
            clock="as_of" if dated else "final" if final else "entering",
            size=int(group[2]),
            order="desc" if group[1] == "top" else "asc",
        ),
    )


_MARGIN = r"(?:(?:(at least|exactly) )?(\d+)(\+)?)"
_ATTEMPT = {"ftm": "fta", "fgm": "fga", "fg3m": "fg3a"}
_SIDE = r"(?:(?:the|a) )?(?:teams?|side)"
_SHARE = r"(?:in )?what (?:fraction|percentage|share|percent) of (?:all )?games"


def _difference(words: str, notes: list[str]) -> tuple[str, bool, int, bool] | None:
    """One signed box difference, relative to the same team throughout."""
    words = re.sub(r"^(?:that|who|with|when|they) ", "", words)
    words = re.sub(r"\bout ?rebound(s|ed|ing)? opponents?\b", r"outrebound\1 their opponent", words)
    battle = re.fullmatch(r"(lost|loses?|losing|won|wins?|winning) (?:the )?(\w+)( battle)?", words)
    if battle:
        lost = battle[1].startswith("lo")
        negative = bool(battle[3]) and battle[2] in ("pf", "tov")
        return battle[2], lost == negative, 1, False
    rebound = re.fullmatch(
        r"(?:(is|are|was|were|gets?|got|being|getting) )?out ?rebound(?:s|ed|ing)?"
        r"(?: (?:their|its|the) (?:opponents?|other team))?"
        rf"(?: by {_MARGIN})?",
        words,
    )
    if rebound:
        stat, more = "reb", rebound[1] is None
        mode, number, plus = rebound.groups()[1:]
    else:
        comparison = re.fullmatch(
            r"(?:(made|makes?|making|had|has|have|having|attempts?|attempted|attempting"
            r"|takes?|took|taking|gets?|got|getting|grabs?|grabbed|grabbing|hit|hits|hitting"
            r"|commits?|committed|committing|recorded|records?) )?"
            rf"(?:{_MARGIN} )?(more|fewer) (\w+)"
            r"(?: than (?:their|its|the) (?:opponents?|other team|loser|winner))?",
            words,
        )
        if not comparison:
            return None
        verb, mode, number, plus, direction, stat = comparison.groups()
        more = direction == "more"
        if verb and verb.startswith(("take", "taking", "took", "attempt")):
            stat = _ATTEMPT.get(stat, stat)
            if stat not in _ATTEMPT.values():
                raise Clarification("Which shooting attempts should be compared?")
        elif verb and verb.startswith(("ma", "hit")) and stat in _ATTEMPT.values():
            raise Clarification("Should the comparison use makes or attempts?")
    if mode == "exactly" and plus:
        raise Clarification("Should the difference be exact or a minimum?")
    if number and not (mode or plus):
        notes.append(f"Using a difference of at least {number}. Say exactly for an exact margin.")
    return stat, more, int(number or 1), mode == "exactly"


def _population(words: str) -> tuple[str, str | None, bool, bool] | None:
    """Extract the comparison, named club, all-final denominator and side reversal."""
    winner = re.fullmatch(
        rf"(?:{_SHARE}|how often) (?:did|does) (?:the )?"
        r"(winner|winning team|loser|losing team) (.+)",
        words,
    )
    if winner:
        return winner[2], None, True, winner[1] in ("loser", "losing team")
    passive = re.fullmatch(
        r"how often (?:was|were|is|are) (?:the )?(winners?|losers?) (out ?rebounded.*)", words
    )
    if passive:
        return "were " + passive[2], None, True, passive[1].startswith("loser")
    if record := re.fullmatch(
        r"(?:(?:what (?:is|was) )?(?:the )?)(.+?) (?:record|win rate) (?:when|if|while) (.+)",
        words,
    ):
        subject = None if re.fullmatch(_SIDE, record[1]) else record[1]
        return record[2], subject, False, False
    rate = re.fullmatch(
        rf"(?:what (?:is|was) )?(?:the )?(?:win rate|records?) (?:of|for) {_SIDE} (.+)", words
    )
    if rate:
        return rate[1], None, False, False
    # A win-rate question needs an outcome. Merely mentioning two differentials
    # does not mean the user wants the win rate of the side meeting them.
    outcome = re.fullmatch(
        rf"(how often|{_SHARE}) (?:did|does|do) {_SIDE} (.+?) (?:win|won)", words
    )
    if outcome:
        return outcome[2], None, outcome[1] != "how often", False
    leading = re.fullmatch(
        r"how often (?:did|do|does) (.+?) win (?:when|if|despite|while|even after) (.+)",
        words,
    )
    if leading:
        club = None if re.fullmatch(_SIDE, leading[1]) else leading[1].removeprefix("the ")
        clause = leading[2]
        if re.match(r"out ?rebounded(?: by|$)", clause):
            clause = "were " + clause
        return clause, club, False, False
    return None


def _scores(text):
    """A scoreboard has one row per final, with both teams and both scores."""
    outcome = re.match(r"^(?:who|which teams?|what teams?) (won|lost) (?:the )?", text)
    if outcome:
        text = text[outcome.end() :]
        # Series, numbered games and win-count leaderboards have their own grammar.
        if text in {"yesterday", "today"} or re.search(
            r"\b(?:finals|championship|title|games|game \d+|most|fewest|series)\b", text
        ):
            return None
        text = re.sub(r"^game between (?:the )?", "games between ", text)
    elif not re.search(r"\b(?:scoreboard|scores?)\b", text) or re.search(
        r"\b(?:how|who|when|game|combined|highest|lowest|points|pts|gap|average|per)\b", text
    ):
        return None
    notes = []
    words, calendar = extract_calendar(text, notes, [], scoreboard=not outcome)
    leading = re.match(r"^(?:in|for) ", text)
    if leading and CALENDAR_SCOPE.match(text, leading.end()):
        words = re.sub(r"^(?:in|for) (?:the )?", "", words)
    scope = Subjects(team=True)
    words = _clubs(words, scope, calendar["season"], notes, calendar["end_season"])
    if outcome:
        if words not in {"", "game", "games", "in", "game in", "games in"}:
            return None
        if words == "game" and not scope.teams:
            raise Clarification("Which team's game did you mean?")
        if not calendar["start_date"] and not (scope.teams and scope.opponents):
            if scope.teams and "game" in words:
                raise Clarification("Which game do you mean? Give the date or the opponent.")
            return None
    else:
        noun = re.fullmatch(
            r"(?:(?:what (?:was|were|is|are) |show (?:me )?|list |what ))?(?:the )?"
            r"(?:nba )?(?:final )?(scores?|scoreboard)(?: (?:for|of|in|the))*",
            words,
        )
        if not noun:
            return None
        if not scope.teams and (
            scope.opponents or noun[1] == "score" or not calendar["start_date"]
        ):
            raise Clarification("Which team or date should the scores be for?")
    if len(scope.teams) > 1:
        raise Clarification("Separate team scores or only games against one another?")
    ids = scope.fields()
    games = dict(kind="games", subject="team", **calendar)
    selection = dict(team_ids=ids["team_ids"], opponent_ids=ids["opponent_ids"])
    steps = []
    if outcome and scope.teams:
        # Each named team must be in the game, but either one can have
        # won. Filtering the first club by W would hide every loss.
        steps = [
            dict(op="or", conditions=[dict(side=side, ids=clubs) for side in ("team", "opponent")])
            for clubs in selection.values()
            if clubs
        ]
        selection = {}
    if outcome or not scope.teams:
        steps.append(dict(wl="L" if outcome and outcome[1] == "lost" else "W"))
    stage = dict(
        **games,
        **selection,
        name="scores",
        steps=steps,
        by=["game", "team", "opponent"],
        measures=["total_pts", "total_opp_pts"],
    )
    try:
        return StudyRequest(version="2", stages=[stage]), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Check the teams, competition and dates for these scores.") from exc


def _shooting_comparison(words, calendar, notes):
    """Compare the winner and loser of each final by actual shooting percentages."""
    match = re.fullmatch(
        rf"how often (?:does|do|did) {_SIDE} (?:that |which )?"
        r"(?:shoots?|shot) (better|worse) (?:from|at) "
        r"(the field|the floor|3|3pt|deep|the line) (?:win|won)",
        words,
    )
    if not match:
        return None
    rate = {"the field": "fg_pct", "the floor": "fg_pct", "the line": "ft_pct"}.get(
        match[2], "fg3_pct"
    )
    attempts = {"fg_pct": "fga", "fg3_pct": "fg3a", "ft_pct": "fta"}[rate]
    stages = []
    for label, outcome in (("winner", "W"), ("loser", "L")):
        # Only one team per final can have this result. Keep game as
        # the shared key and require a defined rate on both sides.
        stages.extend(
            [
                dict(
                    kind="games",
                    name=label + "_boxes",
                    **calendar,
                    subject="team",
                    by=["team", "game"],
                    measures=[rate],
                    steps=[dict(wl=outcome), dict(stat=attempts, min_value=1)],
                ),
                dict(
                    kind="summary",
                    name=label,
                    source=label + "_boxes",
                    by=["game"],
                    metrics=[dict(id=rate, op="max", column=rate)],
                ),
            ]
        )
    test = dict(column=f"winner.{rate}", value=f"loser.{rate}")
    stages.extend(
        [
            dict(
                kind="match",
                name="finals",
                left="winner",
                right="loser",
                on=["game"],
                compute=[
                    dict(
                        id="success",
                        op="count_if",
                        tests=[dict(**test, op="gt" if match[1] == "better" else "lt")],
                    )
                ],
                having=[dict(**test, op="ne")],
            ),
            dict(
                kind="summary",
                name="record",
                source="finals",
                by=[],
                metrics=[
                    dict(id="wins", op="sum", column="success"),
                    dict(id="games", op="count"),
                    dict(id="win_rate", op="mean", column="success"),
                ],
            ),
        ]
    )
    notes.append(
        "Comparing percentages. Excluding ties and games where either side had no attempts."
    )
    return StudyRequest(version="2", stages=stages), tuple(notes)


def matchup_line(text):
    if scores := _scores(text):
        return scores
    text = re.sub(
        r"\brecords? between (?=(?:the )?(?:top|bottom) \d+ teams)", "records among ", text
    )
    if re.search(r"^records among (?:the )?(?:top|bottom) \d+ teams", text):
        text += " against each other"
    text = re.sub(
        r"\brecords? against each other final\b", "at season end records against each other", text
    )
    each = r"(?:each other|1 another)"
    if not re.search(
        rf"\b(?:{each}|more|fewer|battle|better|worse|out ?rebound(?:s|ed|ing)?)\b", text
    ):
        return None
    if not re.search(
        r"\b(?:records?|how often|fraction|percentage|share|percent|win rate|win%|win pct)(?= |$)",
        text,
    ):
        return None
    notes = []
    words, calendar = extract_calendar(text, notes, [])
    words = re.sub(r"(?: (?:during|in|for|the))+$", "", words)
    reverse = re.fullmatch(
        rf"(?:what (?:are|were) )?(?:the )?records? (?:against|vs|versus) {each} "
        r"(?:for|among|of) (.+)",
        words,
    )
    teams = reverse or re.fullmatch(
        r"(?:what (?:are|were) )?(?:the )?(?:records? (?:for |of )?)?"
        rf"(.+?)(?: records?)? (?:against|vs|versus) {each}",
        words,
    )
    base = dict(**calendar, subject="team", metric="win_pct", calculation="record")
    try:
        if shooting := _shooting_comparison(words, calendar, notes):
            return shooting
        if re.search(rf"\b(?:against|vs|versus) {each}\b", words) and (
            ranked := _ranked_matrix(words, text, calendar)
        ):
            return PlayerGameRequest(**base, group_by="team", matchup=ranked), tuple(notes)
        if teams:
            ids = group_names(re.sub(r"\b(?:vs|versus)\b", "and", teams[1]))
            if len(set(ids)) < 2:
                raise Clarification("Which other team or teams should be included in the meetings?")
            return PlayerGameRequest(
                **base,
                team_ids=ids,
                group_by="team",
                matchup={"kind": "matrix"},
            ), tuple(notes)
        words = canonicalize(re.sub(r"\b3 (?:point|pt) battle\b", "threes battle", words))
        words = re.sub(r"\bwin_pct\b", "win rate", words)
        words = re.sub(
            r"^when (?:a team|teams) (.+) what (?:is|was|were) (?:their|its) records?$",
            r"what was the win rate for teams that \1",
            words,
        )
        by_team = re.fullmatch(
            r"(?:(?:the )?teams records?|(?:each team|team) records?|records? by team) "
            r"(when|if|while) (.+)",
            words,
        )
        if by_team:
            words = "teams record " + by_team[1] + " " + by_team[2]
        # Parse optional trailing band definition before the primary comparison.
        bands = {}
        band = re.search(
            r" (?:by|grouped by) (\w+) (?:differential|difference|margin)"
            r" bands?(?: at)? ((?:-?\d+ )*-?\d+)$",
            words,
        )
        if band:
            words = words[: band.start()]
            bands = dict(band=band[1], cuts=list(map(int, band[2].split())))
        # The same denominator choice is available on the answer. Extract
        # it only for a frequency question, never for a ranked matrix.
        ties = re.search(r" (includ(?:e|ing)|exclud(?:e|ing)|with|without) ties$", words)
        if ties:
            words = re.sub(r"(?: (?:during|in|for|the))+$", "", words[: ties.start()])
        population = _population(words)
        if not population:
            return None
        clause, club, all_games, reverse = population
        if ties:
            include = ties[1] in {"include", "including", "with"}
            if all_games and not include:
                raise Clarification("Count all games, or only those that meet the comparison?")
            if include and (club or bands):
                raise Clarification("Including ties needs all games without a team or band.")
            all_games = include
        conditions = re.split(r" (?:but|and|while|despite) (?:also )?", clause, maxsplit=1)
        if not (primary := _difference(conditions[0], notes)):
            return None
        stat, more, margin, exact = primary
        secondary = {}
        if len(conditions) > 1:
            if not (extra := _difference(conditions[1], notes)):
                raise Clarification("Give the second difference for the same team.")
            key = "also_more" if extra[1] != reverse else "lose"
            secondary = {key: extra[0], "secondary_margin": extra[2], "exact_secondary": extra[3]}
        if club:
            team = resolve_team(club)
            if not team.is_confident or not (identity := franchise_team_id(team.resolved)):
                raise Clarification("Name a single team for this comparison.")
            base["team_ids"] = [identity]
        if reverse:
            notes.append("The losing side's differences are reversed for the winning side.")
        return PlayerGameRequest(
            **base,
            group_by="team" if by_team else "all",
            matchup=dict(
                kind="frequency",
                stat=stat,
                direction="more" if more != reverse else "fewer",
                margin=margin,
                exact_margin=exact,
                **secondary,
                denominator="all" if all_games else "eligible",
                **bands,
            ),
        ), tuple(notes)
    except ValidationError as exc:
        raise Clarification(
            "Choose distinct teams or supported box counts and increasing band edges."
        ) from exc
