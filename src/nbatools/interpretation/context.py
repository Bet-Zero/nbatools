"""Game context, kept separate from identity, measurement and calendar resolution."""

import re
from dataclasses import dataclass, field

from nbatools.interpretation.calendar import CALENDAR_SCOPE
from nbatools.interpretation.language import GAME_DATES, Clarification, Unsupported, unique
from nbatools.interpretation.measures import COMPARISON, STAT, inferred_margin, threshold
from nbatools.interpretation.situations import extract_situations


@dataclass
class Context:
    steps: list[dict] = field(default_factory=list)
    calculation: str | None = None
    playoffs: bool = False
    players: bool = False
    teams: bool = False
    period: str | None = None
    record_test: dict | None = None
    point_results: list[tuple[str | None, str, str | None]] = field(default_factory=list)

    def mark(self, **condition):
        # A separate marker prevents a nearby player from taking ownership of a
        # game-level condition, e.g. "without Davis in elimination games".
        self.steps.append(condition)
        tag = "a" if condition.get("field") in {"role", "position", "rookie"} else "c"
        return f" @{tag}{len(self.steps) - 1} "

    def point_result(self, match):
        head = match.string[: match.start()]
        if re.search(r"\b(?:score|scored|scoring|total|average|between \d+ and) $", head):
            return match[0]
        self.point_results.append(match.groups())
        return f"@result{len(self.point_results) - 1} "

    def resolve_results(self, text: str, team: bool, notes: list[str]):
        """Bind 'N-point wins' only after resolving players, clubs and opponents."""
        if not self.point_results:
            return text

        def bind(match):
            before, number, after = self.point_results[int(match[1])]
            result = match[2]
            # Soft language cues from the 2015-16 through 2024-25 regular seasons:
            # 99.5th percentile absolute margin and 0.5th percentile team score.
            # Explicit scoring and 'by N' never pass through this choice.
            if team and int(number) <= 45:
                if not (before or after):
                    before = inferred_margin(number, False, notes)
                stat = "final_abs_margin" if self.period else "abs_margin"
                return result + self.mark(**threshold(stat, number, before, after))
            if team and int(number) < 78:
                raise Clarification("Do the points describe the team's score or the final margin?")
            actor = "team" if team else "player"
            notes.append(f"Using points scored by the {actor} in those games.")
            if not (before or after) and int(number):
                notes.append(f"Using at least {number} points.")
            return self.mark(**threshold("pts", number, before, after)) + result

        return _MARKED_RESULT.sub(bind, text)

    def player_conditions(self, expression: str, conditions: list[dict]):
        """Make personal attributes available to the same logic as box thresholds."""

        def marker(match):
            conditions.append(self.steps[int(match[1])])
            return f"!{len(conditions) - 1}"

        expression = re.sub(r"@a(\d+)", marker, expression)
        expression = re.sub(r"\b(?:has|have|had|with|was|is|he) ", "", expression)
        return re.sub(r"(?<=\d) (?=!)", " and ", expression)

    def bind(self, text: str, conditions: list[dict]):
        start = len(conditions)
        conditions.extend(self.steps)
        return re.sub(r"@[ac](\d+)", lambda m: f"!{start + int(m[1])}", text)


_ROUNDS = {
    "1st round": "First Round",
    "first round": "First Round",
    "round 1": "First Round",
    "2nd round": "Second Round",
    "second round": "Second Round",
    "round 2": "Second Round",
    "conference semifinals": "Second Round",
    "conference finals": "Conference Finals",
    "nba finals": "Finals",
    "finals": "Finals",
}
_PLAYOFF_MEASURES = {
    "drought": r"(?:longest )?(?:playoff|postseason) droughts?",
    "appearances": r"(?:playoff|postseason|finals) appearances?",
    "series_wins": r"series (?:wins?|won|victor(?:y|ies))|won (?:the )?series",
    "series_losses": r"series (?:loss(?:es)?|lost|defeats?)|lost (?:the )?series",
    "series_count": r"(?<!by )(?<!in )(?<!per )(?<!and )series(?! clinching)(?: count| played)?",
    "titles": r"(?:nba )?(?:titles?|championships?|rings?)",
}
_PLAYOFF_MEASURE = re.compile(
    r"\b(?:" + "|".join(f"(?P<{key}>{v})" for key, v in _PLAYOFF_MEASURES.items()) + r")\b"
)
_SITUATION = re.compile(
    r"\b(?:(opponent|opposing) )?(?:facing )?"
    r"(elimination|close ?out|deciding|winner take all|clincher|series clinching|comeback)s?\b"
)


_SEASON = r"(?:(?:19|20)\d\d(?:-\d\d)?|(?:this|last|previous) season)"


def dated_games(text):
    """A leading date question requests games. In 'record when' it introduces a predicate."""
    prefix = GAME_DATES.match(text)
    if not prefix:
        return text, False
    clause = text[prefix.end() :]
    # A series was won on its clincher. Winning *in* the Finals can mean
    # any game of that round, so require the series as the direct object.
    if series := re.fullmatch(
        rf"(.+?) (win|lose|won|lost) (?:the )?({_SEASON} )?(?:nba )?"
        rf"(conference finals|finals|title|championship)((?: in)? {_SEASON})?",
        clause,
    ):
        result = "clincher wins" if series[2] in {"win", "won"} else "opponent clincher losses"
        stage = "conference finals" if series[4] == "conference finals" else "finals"
        clause = f"{series[1]} {result} {series[3] or ''}{stage}{series[5] or ''}"
    if event := re.search(
        r"\b(first|last|most recently) (play|meet|face|beat|lose to|score|record|get|have)\b",
        clause,
    ):
        order = "first" if event[1] == "first" else "last"
        # Select the first or last match after applying opponent and event filters.
        clause = f"{order} game " + clause[: event.start()] + clause[event.start(2) :]
    return "list games " + clause, True


def winner_question(text: str, notes: list[str]) -> str:
    """The series winner won its clincher. A numbered game has a different winner test."""
    if re.search(r"\b(?:mvp|most valuable player)\b", text):
        raise Unsupported("The game records do not establish award winners.")
    season = _SEASON
    text = re.sub(
        rf"^(?:who (?:were|are) (?:the )?)?({season} )?(?:nba )?"
        rf"(?:champions?|champs|finals winners?)( (?:in )?{season})?$",
        r"who won \1finals\2",
        text,
    )
    if re.fullmatch(r"who (?:won|lost)(?: the game)?", text):
        raise Clarification("Which game, date or series do you mean?")
    text = re.sub(
        r"^(?:who|which teams?|what teams?) (?:beat|defeated) ", "teams wins against ", text
    )
    question = re.match(r"^(?:who|which teams?|what teams?) (won|lost) (?:the )?", text)
    if not question:
        return text
    body = text[question.end() :]
    won = question[1] == "won"
    result = "wins" if won else "losses"
    if body in {"today", "yesterday"} or re.search(r"\bgame [1-7]\b", body):
        return f"teams {result} count {body}"
    body = re.sub(
        rf"^({season} )?(east|west)(?:ern)?(?: conference)?(?=$| (?:in )?{season}$)",
        r"\1\2ern conference finals",
        body,
    )
    if winner := re.fullmatch(
        rf"({season} )?(?:nba )?(?:(eastern |western )?(conference )?finals|"
        rf"playoffs|championship|title)( (?:in )?{season})?",
        body,
    ):
        year, region, conference, tail = winner.groups()
        if region:
            notes.append(f"Using the {region.title()}Conference Finals series result.")
        clincher = "clincher" if won else "opponent clincher"
        return (
            f"{region or ''}teams {year or ''}{conference or ''}finals "
            f"{clincher} {result} count{tail or ''}"
        )
    if re.search(r"\bfinals\b", text) and not re.search(r"\bgames?\b", text):
        raise Clarification("Which Finals series or game do you want the winner of?")
    return text


def _postseason(text: str, context: Context):
    def measure(match):
        if context.calculation:
            raise Clarification("Choose a single playoff measure.")
        context.calculation = match.lastgroup
        return " finals " if match[0].startswith("finals") else " "

    text = _PLAYOFF_MEASURE.sub(measure, text)
    if context.calculation:
        context.playoffs = True
        text = " ".join(text.split())
        if context.calculation == "series_count":
            if re.search(r"\b(?:win|won)\b", text):
                context.calculation = "series_wins"
            elif re.search(r"\b(?:lose|lost)\b", text):
                context.calculation = "series_losses"
        if context.calculation in {"titles", "series_wins"}:
            text = re.sub(r"\b(?:win|won)\b", " ", text)
        elif context.calculation == "series_losses":
            text = re.sub(r"\b(?:lose|lost)\b", " ", text)
        elif context.calculation == "appearances":
            text = re.sub(r"\b(?:make|made)\b", " ", text)
        text = re.sub(r"\b(?:how many|number of|total|count)\b", " ", text)
        if context.calculation != "appearances":
            context.teams = True

    def round_name(match):
        context.playoffs = True
        return context.mark(field="round", value=_ROUNDS[match[0]])

    text = re.sub(r"\b(?:" + "|".join(_ROUNDS) + r")\b", round_name, text)

    def situation(match):
        context.playoffs = True
        value = {
            "winner take all": "deciding",
            "series clinching": "clincher",
            "close out": "closeout",
        }.get(match[2], match[2])
        return context.mark(field="situation", value=value, side="opponent" if match[1] else "team")

    text = _SITUATION.sub(situation, text)

    def numbered(match):
        context.playoffs = True
        number = int(match[1])
        # Keep the predicate next to a preceding exclusion, while preserving
        # the game unit for distinct league counts.
        return context.mark(stat="series_game", min_value=number, max_value=number) + " games "

    text = re.sub(rf"(?<!per )\bgame ([1-7])s?\b(?!\+| {STAT}\b)", numbered, text)
    if re.search(r"\bby (?:round|series)\b", text):
        context.playoffs = True
    return text


_PLAYERS = {
    ("role", "bench"): (
        r"(?:(?:came|comes?|coming) )?off (?:the )?bench|"
        r"(?:as )?(?:a )?(?:bench(?: players?)?|reserves?)"
    ),
    ("role", "starter"): r"(?:as )?(?:a )?starters?|(?:when )?(?:he )?start(?:ed|s)?",
    ("position", "G"): r"(?:as )?(?:a )?guards?",
    ("position", "F"): r"(?:as )?(?:a )?forwards?",
    ("position", "C"): r"(?:as )?(?:a )?(?:centers?|centres?)",
    ("rookie", "no"): r"non rookies?",
    ("rookie", "yes"): r"(?:as )?(?:a )?rookies?",
}
_SIDE = r"(?:(against|versus|vs|facing|opposing|opponents?) (?:the )?)?"
_ALIGNMENT = re.compile(
    rf"\b{_SIDE}(?:"
    r"(east|west)(?:ern)?(?: conference)?|"
    r"(atlantic|central|midwest|pacific|northwest|southeast|southwest) division|"
    r"(non )?(?:playoff|postseason) (?:teams?|entrants?|opponents?)"
    r")(?: teams?| opponents?)?\b"
)


def _population(text: str, context: Context):
    text = re.sub(
        r"\b(?:starters? (?:vs|versus|and) (?:bench|reserves?)|bench (?:vs|versus) starters?)\b",
        "by role",
        text,
    )
    if re.search(r"\bby (?:role|position)\b|\bexperience_years\b", text):
        context.players = True
    for (kind, value), pattern in _PLAYERS.items():

        def actor(_match, field=kind, value=value):
            return context.mark(field=field, value=value)

        text = re.sub(rf"\b(?:{pattern})\b", actor, text)

    def alignment(match):
        side, conference, division, missed = match.groups()
        if match[0] in {"east", "west"} and not text[: match.start()].endswith("the "):
            return match[0]
        if conference:
            field, value = "conference", conference.title()
        elif division:
            field, value = "division", division.title()
        else:
            field, value = "playoff_team", "no" if missed else "yes"
        opponent = side or "opponent" in match[0]
        if not opponent and "team" in match[0]:
            context.teams = True
        return context.mark(field=field, value=value, side="opponent" if opponent else "team")

    return _ALIGNMENT.sub(alignment, text)


_PERIODS = {
    "Q1": "1st quarter|first quarter|q1|1q",
    "Q2": "2nd quarter|second quarter|q2|2q",
    "Q3": "3rd quarter|third quarter|q3|3q",
    "Q4": "4th quarter|fourth quarter|q4|4q",
    "H1": "1st half|first half|1h|h1",
    "H2": "2nd half|second half|2h|h2",
    "OT": "overtime|ot",
}
_PERIOD = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _PERIODS.items()) + r")s?\b")


def temporal_scope(text):
    """Only treat 'during' as 'in' when it introduces a time or a sample."""

    def temporal(match):
        rest = text[match.end() :]
        if (
            CALENDAR_SCOPE.match(rest)
            or _PERIOD.match(rest.removeprefix("the "))
            or re.match(
                r"(?:(?:the|his|their|a|1) )?(?:first|last|past|career|rookie season|single|games?|"
                r"home|away|road|wins?|loss(?:es)?|victories|defeats?)\b",
                rest,
            )
        ):
            return "in "
        return match[0]

    return re.sub(r"\bduring ", temporal, text)


def _period(text: str, context: Context):
    if re.search(r"\bhalf of (?:the )?(?:season|year|(?:19|20)\d\d)\b", text):
        raise Unsupported("Give a date range to select part of a season.")

    text = re.sub(
        r"\b(?:without (?:any )?|no )(?:overtime|ot)\b",
        lambda _: context.mark(stat="overtimes", min_value=0, max_value=0),
        text,
    )

    # Overtime games use complete boxes, while scoring in OT uses a period box.
    def extra(match):
        count = {None: 1, "double": 2, "triple": 3}[match[1]]
        return context.mark(
            stat="overtimes", min_value=count, max_value=count if count > 1 else None
        )

    text = re.sub(
        r"\b(?:(double|triple) )?(?:(?:games? that )?(?:went|go|going) to (?:overtime|ot)|"
        rf"(?:overtime|ot)(?= (?:(?:home|road|away|neutral) )?(?:games?\b|{_RESULT})))",
        extra,
        text,
    )
    context.period = unique(
        (m.lastgroup for m in _PERIOD.finditer(text)),
        "Select one quarter, one half or overtime.",
    )
    return _PERIOD.sub(" ", text)


_RESULT = r"(?:wins?|loss(?:es)?|victor(?:y|ies)|defeats?)\b"
_GAME_CONTEXT = r"(?:@c\d+|home|road|away|neutral)"
_MARKED_RESULT = re.compile(rf"@result(\d+) ((?:{_GAME_CONTEXT} )*{_RESULT})")
_POINT_RESULT = re.compile(
    rf"(?<!\S)(?:({COMPARISON}) )?(\d+)(\+| or more| or fewer)? pts "
    rf"(?=(?:(?:regular season|playoff|postseason|{_GAME_CONTEXT}) )*{_RESULT})"
)


def extract_context(text: str, notes: list[str]):
    context = Context()
    text = _period(text, context)
    text = _POINT_RESULT.sub(context.point_result, " ".join(text.split()))
    text = extract_situations(text, context, notes)
    text = _population(text, context)
    text = _postseason(text, context)
    if context.playoffs:
        text += " playoffs"
    return " ".join(text.split()), context


_BASIS = re.compile(
    r"\b(?:(?P<clutch>clutch(?: time)?(?:[ _]events?)?)|"
    r"(?P<on_off>on(?: */ *| (?:and |vs |versus )?)off(?: (?:the )?court)?)|"
    r"(?P<lineup>(?:5 (?:man|player) )?line ?ups?))\b"
)


def extract_basis(text: str, game_ids: list[str]):
    """Choose the evidence source explicitly, independently of participant filters."""
    # Let the relationship grammar bind a player's appearance. An explicit
    # five-player unit, a starting role and time on court are different evidence.
    text = re.sub(
        r"\b(?:(?:was|is|were|are) )?in (?:(?:the|their|his) )?line ?up\b", "@appearance", text
    )
    basis = unique(
        (m.lastgroup for m in _BASIS.finditer(text)),
        "Choose one of clutch events, matched on/off or five-player lineups.",
        "game",
    )
    if basis in {"clutch", "on_off"} and not game_ids:
        source = "clutch events" if basis == "clutch" else "on/off rotations"
        raise Unsupported(
            f"Season-wide {source} are unavailable. Only individual games can be checked "
            "for verified coverage using explicit game IDs."
        )
    if basis == "lineup" and game_ids:
        raise Unsupported("Lineup data covers season units without individual game IDs.")
    text = _BASIS.sub(lambda m: "clutch_events" if "event" in m[0] else " ", text)
    return " ".join(text.split()), basis
