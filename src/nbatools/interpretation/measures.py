"""Basketball vocabulary and explicit comparison bounds, independent of data access."""

import re

from nbatools.data.ratings import RATINGS
from nbatools.engine.summary import ADVANCED as PLAYER_RATES
from nbatools.engine.summary import ATTEMPTS, SHOTS
from nbatools.engine.summary import RATES as GAME_RATES
from nbatools.interpretation.language import Clarification, Unsupported, unique
from nbatools.notes import Note

# Lexical aliases only. Formulas, input availability and aggregation belong to the engine.
TERMS = {
    "pts": "points|point|pt|scoring|scorers|scorer",
    "reb": "rebounds|rebound|rebs|boards|board|rebounding",
    "ast": "assists|assist|asts|dimes|dime",
    "oreb": "offensive rebounds|offensive boards|off rebounds|orb",
    "dreb": "defensive rebounds|defensive boards|def rebounds|drb",
    "stl": "steals|steal|stls",
    "blk": "blocks|block|blocked shots|blks",
    "tov": "turnovers|turnover|tos",
    "pf": "personal fouls|fouls|foul",
    "minutes": "minute|mins",
    "plus_minus": "plus minus|plus/minus|+/-|±",
    "fgm": "field goals made|made field goals|field goals|field goal",
    "fga": "field goal attempts|field goals attempted|shots attempted",
    "fg3m": "3pm|3ptm|threes made|made threes|3 pointers made|3 pointers|threes"
    "|3 point field goals made|made 3 point field goals|3 point field goals|3 point field goal",
    "fg3a": "3pa|3pta|3 point attempts|3 pointers attempted|threes attempted"
    "|3 point field goal attempts|3 point field goals attempted|3 point shots attempted",
    "ftm": "free throws made|made free throws|free throws|free throw",
    "fta": "free throw attempts|free throws attempted",
    "fta_rate": "free throw attempt rate|free throw rate|fta rate|fta per fga|fta/fga|ftr",
    "fg_pct": "field goal percentage|field goal %|field goal%|fg%|fg percentage|fg pct",
    "fg3_pct": "3 point shooting|3pt shooting|3p%|3pt%|fg3%|3 point percentage|3 point %|3 point%"
    "|3 point field goal percentage|3 point field goal %|3 point field goal%|3 point fg%"
    "|3 point shooting percentage|3p percentage|3pt percentage|3p pct|3pt pct",
    "ft_pct": "ft%|free throw percentage|free throw %|free throw%|ft percentage|ft pct",
    "efg_pct": "effective field goal percentage|effective fg%|efg%|efg",
    "ts_pct": "true shooting percentage|true shooting %|true shooting%|true shooting|ts%",
    "usg_pct": "usage percentage|usage rate|usg%|usage%|usage",
    "ast_pct": "assist percentage|assist rate|ast%|assist%",
    "reb_pct": "rebound percentage|rebounding percentage|rebound rate|reb%|trb%",
    "tov_pct": "turnover percentage|turnover rate|tov%|to%",
    "off_rating": "offensive rating|off rating|ortg|offrtg",
    "def_rating": "defensive rating|def rating|drtg|defrtg",
    "net_rating": "net rating|netrtg",
    "pace": "pace",
    "clutch_events": "clutch_events",
    "game_score": "game score|gmsc",
    "double_double": "double double|double doubles",
    "triple_double": "triple double|triple doubles",
    "margin": "margin of victory|point differential|scoring margin|net points",
    "abs_margin": "absolute margin|score gap",
    "final_margin": "final margin|final scoring margin|final point differential",
    "final_abs_margin": "absolute final margin|final absolute margin|final score gap",
    "combined_pts": "combined points|combined score",
    "opp_pts": "points allowed|opponent points|opponents points",
    "win_pct": "winning percentage|win percentage|win%|win pct",
    "experience_years": "years of experience|years in the league|years of nba experience",
}
PER_GAME = {
    "ppg": "pts",
    "apg": "ast",
    "rpg": "reb",
    "bpg": "blk",
    "spg": "stl",
    "mpg": "minutes",
    "tpg": "tov",
    "topg": "tov",
    "orpg": "oreb",
    "drpg": "dreb",
    "fpg": "pf",
}
RATES = GAME_RATES | RATINGS
ALIASES = {term: metric for metric, terms in TERMS.items() for term in terms.split("|")}
_ALIASES = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + r")(?!\w)"
)
METRICS = {**{x: x for x in TERMS}, **PER_GAME}
STAT = r"(?:" + "|".join(METRICS) + r")"
_RATE_UNIT = re.compile(
    rf"(?<!\w)({_ALIASES.pattern}|{STAT}|attempts|shots|allowed|scored|made|score|average|"
    r"games|appearances|wins|losses|(?:get|got|have|record|recorded|play|played)(?! a game\b)) "
    r"a (game|minute|min|season|year|quarter|half|possession)\b(?! (?:high|low)s?\b)"
)
BOUNDS = {
    r"at least|>=|minimum(?: of)?|min": ">=",
    r"more than|over|above|greater than|>": ">",
    r"at most|no more than|up to|<=": "<=",
    r"fewer than|less than|below|under|<": "<",
    r"not equal to|≠": "!=",
    r"exactly|equal to|=": "=",
}
COMPARISON = "|".join(BOUNDS)
NUMBER = r"(?:no|[+-]?(?:\d+(?:\.\d+)?|\.\d+)%?)"
_CONDITION = re.compile(
    rf"(?<!\S)(?:(score|scored|scoring|record|recorded|recording) )?"
    rf"(?:({COMPARISON}) *)?({NUMBER})(\+| or more| or fewer)? ({STAT})\b"
    r"( or more(?! than)| or fewer(?! than))?"
)
_MINIMUM = r"(?:min(?:imum)?(?: of)?|at least)"
_GAMES = r"(?:(?:such|qualifying|matching) )?(?:games?|appearances?|gp|meetings?)\b"
_ATTEMPTS = r"(?:attempts|fga|fg3a|fta)\b"
_VOLUME = rf"\d+(?:\.\d+)? (?:{_GAMES}|(?:total )?(?:attempts|{STAT})\b(?: per game)?)(?: played)?"
_COORDINATED = re.compile(rf"\b{_MINIMUM} ({_VOLUME}(?: (?:(?:and|&) )?{_VOLUME})+)")
_GAME_FLOOR = re.compile(
    rf"\b{_MINIMUM} (\d+) {_GAMES}|"
    rf"\b(\d+)(?:\+| or more) {_GAMES}|"
    # A prefix for the next quantity cannot also end a window.
    rf"\b(\d+) {_GAMES} min(?:imum)?\b(?! (?:of )?\d)"
)
FLOOR_SCOPE = (
    r"(?:(?:per|for each|in each|each) "
    r"(?P<key>player|team|season|month|opponent|venue|outcome|conference|division|round|role)"
    r"|(?P<against>(?:against|vs|versus) (?:this|that|each|every|the same) (?:team|opponent))"
    r"|(?P<overall>overall|in total|total(?=$| (?:in|during|and|\d{4}-\d\d)\b)"
    r"|across all (?:games|opponents|teams|seasons)"
    r"|(?:for|in|across|over) (?:the|his|their) (?:entire |full |whole )?"
    r"(?:(?:regular )?season|sample)))\b"
)
_SCOPED_GAMES = re.compile(rf"(?P<floor>{_GAME_FLOOR.pattern})(?: played)? {FLOOR_SCOPE}")
_ATTEMPT_FLOOR = re.compile(
    rf"\b{_MINIMUM} (\d+) ({_ATTEMPTS})|"
    rf"(?<!\S)(\d+)(?:\+| or more) ({_ATTEMPTS})"
)
_SCOPED_ATTEMPTS = re.compile(rf"(?P<floor>{_ATTEMPT_FLOOR.pattern}) {FLOOR_SCOPE}")
_NEXT_MINIMUM = tuple(
    re.compile(rf"({floor.pattern}) (?:and )?(?={_VOLUME})")
    for floor in (_SCOPED_GAMES, _SCOPED_ATTEMPTS)
)
GAME_ATTEMPTS = re.compile(
    r"\b(?:(?:when|where)(?: (?:he|they|players|teams))?(?: (?:had|has|have))?|games? with)(?: a)?$"
)
WINDOW_WITH = re.compile(r"\b(?:last|first|past) \d+ games with(?: a)?$")


def game_units(text: str) -> str:
    """An adjacent measure licenses the unit. Keep 'in a game' as an event."""

    def unit(match):
        stat, basis = match.groups()
        if basis in {"season", "year"}:
            raise Clarification("Do you want totals by season or an average across seasons?")
        if basis not in {"game", "min", "minute"}:
            raise Clarification(f"Do you want a per-{basis} rate or a particular game sample?")
        if stat in PER_GAME and basis != "game":
            raise Clarification("Measure that statistic per game or per minute?")
        return f"{stat} per " + ("game" if basis == "game" else "minute")

    return _RATE_UNIT.sub(unit, text) if " a " in text else text


def score_words(text, scope, notes):
    """A named scorer or an explicit scoring average can supply the points unit."""
    if "score" not in text.split() or re.search(rf"\b(?:{STAT}|did|do|does)\b", text):
        return text
    average = re.search(r"\b(?:average|avg) score\b", text)
    player = not scope.team and len(scope.players) == 1
    if scope.team and scope.opponents and re.search(r"\b(?:average|avg) score of\b", text):
        raise Clarification("Do you want one team's scoring average or the scores of both teams?")
    if (player or average and scope.teams) and not re.search(r"\b(?:and|or|the) score\b", text):
        notes.append("Reading score as points scored by the subject.")
        return re.sub(r"\bscore\b", "pts", text)
    return text


def allowed_measure(text: str):
    """Separate the defensive side from the box credit it concedes."""
    # Points allowed has a native paired measure. For other credits the
    # statistical plan must sample the opposite box of the same game.
    stat = r"(?:ast|reb|oreb|dreb|stl|blk|fg3m|fgm|ftm|fg3a|fga|fta|fg_pct|fg3_pct|ft_pct)"
    text = re.sub(
        rf"\b(?:allow(?:ed|s|ing)?|gave up|give up|conceded) (?:the )?"
        rf"((?:most|fewest|highest|lowest) (?:total )?{stat})\b",
        r"\1 allowed",
        text,
    )
    # In "opponents' FG% vs A", A is the defense whose games we need.
    text = re.sub(
        rf"^(?:the )?opponents? ({stat}) (?:against|vs|versus|facing)\b",
        r"\1 allowed for",
        text,
    )
    text = re.sub(rf"\bopponents? ({stat})\b", r"\1 allowed", text)
    hit = re.search(rf"\b({stat}) (?:allowed|conceded|given up)\b", text)
    if not hit:
        return text, None
    return text[: hit.start()] + hit[1] + text[hit.end() :], hit[1]


def achievement_words(text: str) -> str:
    """Keep the credited event distinct from the players or games containing one."""
    if not {"double_double", "triple_double"}.intersection(text.split()):
        return text
    event = r"(?:double_double|triple_double)"
    text = re.sub(
        rf"\b(how many (?:total )?{event}) "
        r"(?:were there|were (?:recorded|posted)|"
        r"did (?:players|the league|the nba) (?:record|have))\b",
        r"\1",
        text,
    )
    text = re.sub(
        rf"\bhow many games (?:had|featured|saw) (?:a )?({event})\b",
        r"how many nba games 1+ \1",
        text,
    )
    text = re.sub(rf"\bleague ?wide ({event})\b", r"league total \1", text)
    if text.startswith("list games "):
        text = re.sub(
            r"\b(?:get|record|have|post) (?:his |their |the )?(first|last) "
            rf"({event})\b",
            r"\1 game 1+ \2",
            text,
        )
    if re.search(r"\b(?:how many (?:players|(?:nba )?games|times)|list games)\b", text):
        text = re.sub(
            r"\b(?:have|had|has|record(?:ed)?|get|got|post(?:ed)?|made|notched) "
            rf"(?:a )?({event})\b",
            r"1+ \1",
            text,
        )
    # Category means belong to a study. If a requested split was not
    # recognized there, the flag's mean would give a different answer.
    if re.search(rf"\baverag(?:e|ed|ing|es) (?:a )?{event}\b", text):
        raise Unsupported("The requested split of category averages is unavailable.")
    return text


def canonicalize(text: str) -> str:
    # Bind the verb to a scoring amount. Leftover scoreboard nouns must
    # never become an instruction to calculate individual points.
    text = re.sub(
        rf"\bscores (?=(?:the )?(?:{COMPARISON}|{NUMBER}|most|fewest|points|pts)\b)",
        "scored ",
        text,
    )
    text = re.sub(r"\bdefensive ratings\b", "defensive rating", text)
    text = re.sub(r"\bshot attempts\b", "shots attempted", text)
    text = re.sub(r"(?<!at )\bleast (?=(?:points|pts)\b)", "fewest ", text)
    text = re.sub(
        r"\b(?:points|pts) (in (?:a |1 )?(?:single )?game )combined\b",
        r"combined points \1",
        text,
    )
    text = re.sub(r"\b(?:(?:points|pts) combined|combined pts)\b", "combined points", text)
    text = re.sub(
        r"\b(?:ppg allowed|opponent ppg|opp ppg|points per game allowed)\b",
        "points allowed per game",
        text,
    )
    text = re.sub(r"(\d) percent\b", r"\1%", text)
    text = re.sub(
        r"\b(better|worse) than (?=\d+(?:\.\d+)?%)",
        lambda m: "over " if m[1] == "better" else "under ",
        text,
    )
    # The number in "top N MIN" is a rank cutoff followed by a club,
    # unlike a player's "N min" box condition.
    text = re.sub(
        r"(?<!top )(?<!bottom )(?<!\S)(\d{1,3}\+?) min\b(?! (?:of )?\d+\b(?!-))",
        r"\1 minutes",
        text,
    )
    text = re.sub(
        rf"(?<!\S)(?!\d{{4}}\b)((?:score |scored )?(?:(?:{COMPARISON}) )?{NUMBER}"
        r"(?:\+| or more| or fewer)?) "
        r"(bench|starter|reserve) (points|pts|assists|ast|rebounds|reb)\b",
        r"\2 \1 \3",
        text,
    )
    text = re.sub(
        rf"\b(when|where) playing (?=(?:(?:{COMPARISON}) )?{NUMBER}\+? min(?:ute)?s?\b)",
        r"\1 played ",
        text,
    )
    # Keep the shooter next to the predicate for subject/owner binding.
    text = re.sub(
        r"\b(\d+(?:\.\d+)?%) or (better|higher|worse|lower)\b",
        lambda m: ("at least " if m[2] in {"better", "higher"} else "at most ") + m[1],
        text,
    )
    text = re.sub(
        r"\bhow many (total )?(?:points|pts)( per game)? (did|do|does) (.+?) "
        r"(?:allow|concede|give up)\b( to)?",
        lambda m: (
            f"how many {m[1] or ''}points allowed{m[2] or ''} {m[3]} {m[4]}"
            + (" against" if m[5] else "")
        ),
        text,
    )
    text = re.sub(
        r"\b(?:points|pts) (?:scored )?(in (?:a |1 )?(?:single )?game )?by (?:both|2) teams\b",
        r"combined points \1",
        text,
    )

    text = re.sub(r"\b(\d+(?:\.\d+)?%\+?) shooting games\b", r"games shooting \1", text)
    text = re.sub(
        rf"\b(?:shoots?|shot|shooting) ((?:(?:{COMPARISON}) )?\d+(?:\.\d+)?%\+?)"
        r"(?=$| (?:and|or|in|at home|against|(?:19|20)\d\d|this|last|home|away)\b)",
        r"shoot \1 from the field",
        text,
    )

    def shooting(m):
        bound, value, plus, zone = m.groups()
        if not value.endswith("%") and not re.fullmatch(r"0?\.\d+", value):
            raise Clarification("Is that a shooting percentage, makes or attempts?")
        metric = {"the field": "fg_pct", "the line": "ft_pct", "the floor": "fg_pct"}.get(
            zone, "fg3_pct"
        )
        return f"{bound or ''}{value}{plus or ''} {metric}"

    text = re.sub(
        rf"(?:\b(?:shoots?|shot|shooting) |(?<=and )|(?<=or ))((?:{COMPARISON}) )?({NUMBER})(\+)? "
        r"(?:from|at|on) (the field|the floor|the line|3|3pt|deep|downtown|beyond the arc)\b",
        shooting,
        text,
    )
    text = re.sub(
        r"\b(?:allow(?:ed|ing|s)?|conceded|gave up|give up|giving up) "
        r"(?:the )?(fewest|most) (total )?(?:points|pts)\b",
        r"\1 \2points allowed",
        text,
    )
    text = re.sub(
        r"\b(?:points conceded|pts allowed|opp pts|allowed points|points given up|"
        r"opponent scoring(?= average))\b",
        "points allowed",
        text,
    )
    text = re.sub(
        r"\b(?:(?:gives?|gave|giving) up|allow(?:s|ed|ing)?|concede[ds]?) "
        rf"(?=(?:(?:{COMPARISON}) )?{NUMBER})",
        "allowed ",
        text,
    )
    text = re.sub(
        rf"\ballowed ((?:(?:{COMPARISON}) )?{NUMBER}\+?)"
        r"(?=$| (?:and|or|in|against|vs|when|at|on)\b)",
        r"allowed \1 pts",
        text,
    )
    # Descriptive verbs remain attached to the following condition.
    text = re.sub(
        r"\bscoring (?!(?:19|20)\d\d\b)(?=(?:(?:" + COMPARISON + r") )?" + NUMBER + r")",
        "scored ",
        text,
    )
    text = re.sub(r"\bfta\s*/\s*fga\b", "fta/fga", text)
    # Fold the shot type before matching shorter phrases like 'field goal'.
    text = re.sub(r"\b3 ?pt (?=field goals?\b|attempts\b|fg%|shooting\b)", "3 point ", text)
    text = _ALIASES.sub(lambda m: ALIASES[m[0]], text)
    text = re.sub(
        r"\b(?:shoots?|shot) (?:the )?(?=(?:best|worst|highest|lowest) (?:fg|fg3|ft|efg|ts)_pct\b)",
        "had ",
        text,
    )
    text = re.sub(
        rf"\b({STAT}|attempts) (?:in )?totals?"
        r"(?= (?:and|without|with|in|on|for|during|against)\b|$)",
        r"total \1",
        text,
    )
    # Expand slash units only on a recognized field. In particular FTA/FGA
    # and assist-to-turnover ratios must stay intact.
    return re.sub(
        rf"\b({STAT}|attempts)\s*(?:/\s*(?:g|game)| per (?:appearance|contest))\b",
        r"\1 per game",
        text,
    )


def _value(number: str, stat: str):
    value = 0 if number == "no" else float(number.removesuffix("%"))
    # Shooting and standings are fractions. Player rates already use percentage
    # points, and team ratings and pace are counts per 100 possessions or 48 min.
    fractional = stat in SHOTS or stat in {"standing_pct", "pregame_pct"}
    if number.endswith("%") and not fractional and stat not in PLAYER_RATES:
        raise Clarification("Which percentage is the threshold for?")
    if fractional and (number.endswith("%") or (value > 1 and stat != "fta_rate")):
        value /= 100
    return value


def _condition(match: re.Match):
    verb, before, number, middle, stat, suffix = match.groups()
    if verb in {"score", "scoring", "scored"} and METRICS[stat] != "pts":
        raise Clarification("Which statistic applies to the scoring condition?")
    if middle and suffix:
        raise Clarification("Choose one comparison for the game threshold.")
    after = middle or suffix
    if stat in PER_GAME:
        raise Clarification("Do you mean a single-game threshold or a per-game average?")
    if stat == "win_pct":
        raise Clarification("Specify a team’s standings or its record entering the game.")
    return threshold(stat, number, before, after)


def threshold(stat, number, before=None, after=None):
    if before and after or number == "no" and (before or after):
        raise Clarification("Choose one comparison for the game threshold.")
    comparator = next((v for k, v in BOUNDS.items() if before and re.fullmatch(k, before)), None)
    if after:
        comparator = "<=" if after == " or fewer" else ">="
    value = _value(number, stat)
    if comparator is None and value > 0:
        comparator = ">="
    condition = {"stat": stat}
    if comparator not in ("<", "<="):
        condition["min_value"] = value
    if comparator not in (">", ">="):
        condition["max_value"] = value
    if comparator == ">":
        condition["strict_min"] = True
    if comparator == "<":
        condition["strict_max"] = True
    if comparator == "!=":
        return {"op": "not", "conditions": [condition]}
    return condition


def expand_minimums(text: str):
    """Expand a shared minimum before separating the different sample requirements."""
    # An explicit scope belongs to the game count, while the minimum
    # operator can still apply to a following independent quantity.
    for pattern in _NEXT_MINIMUM:
        text = pattern.sub(r"\1 minimum ", text)

    def shared(m):
        # A pair of box conditions such as "at least 5 FTA and 9 FGA"
        # has no sample-size cue.
        if not (re.search(_GAMES, m[1]) or m[0].startswith("min") or " per game" in m[1]):
            return m[0]
        if re.search(
            r"\b(?:games with|record with|when|where)(?: a)?$",
            text[: m.start()].rstrip(),
        ) and not re.search(_GAMES, m[1]):
            return m[0]
        return " ".join(f"minimum {v[0]}" for v in re.finditer(_VOLUME, m[1]))

    return _COORDINATED.sub(shared, text)


def floor_key(match):
    if match["against"]:
        return "opponent"
    if match["overall"]:
        return "season" if match["overall"].endswith(" season") else "overall"
    return match["key"]


def season_minimum(text):
    """A floor 'in the whole season' names a population, unlike 'per season'."""
    return "season" in text and any(
        (m["overall"] or "").endswith(" season")
        for pattern in (_SCOPED_GAMES, _SCOPED_ATTEMPTS)
        for m in pattern.finditer(canonicalize(text))
    )


def minimum_scopes(text):
    """Keep the attachment of each volume rule before reading grouping words."""
    games, attempts = [], []

    def scope(match):
        floor = match["floor"]
        if match.re is _SCOPED_ATTEMPTS:
            if GAME_ATTEMPTS.search(text[: match.start()].rstrip()):
                raise Clarification("Test attempts in each game or across the selected group?")
            attempts.append(floor_key(match))
            # The group makes the floor explicit, even in "20+ FGA overall".
            m = _ATTEMPT_FLOOR.fullmatch(floor)
            floor = f"minimum {m[1] or m[3]} {m[2] or m[4]}"
        else:
            games.append(floor_key(match))
        return floor + (" regular season" if "regular season" in match[0] else "")

    text = expand_minimums(text)
    if "by opponent" in text:
        for pattern in (_GAME_FLOOR, _ATTEMPT_FLOOR):
            text = re.sub(
                rf"({pattern.pattern}) "
                r"(?:against them|against each(?! team| opponent)|with each team)\b",
                r"\1 per opponent",
                text,
            )
    if "by " in text:
        for pattern in (_GAME_FLOOR, _ATTEMPT_FLOOR):
            text = re.sub(rf"({pattern.pattern}) each(?=$| in \d)", r"\1", text)
    text = _SCOPED_GAMES.sub(scope, text)
    text = _SCOPED_ATTEMPTS.sub(scope, text)
    return (
        text,
        unique(games, "Which groups must meet the games minimum?"),
        unique(attempts, "Which groups must meet the attempt minimum?"),
    )


def minimum_keys(subject, groups, key, notes, stat="games"):
    """Default to each displayed group, retaining an explicit wider population."""
    if key == "team" and "opponent" in groups and "team" not in groups:
        raise Clarification("Should the minimum apply to the player's team or each opponent?")
    if key:
        by = [subject] if key in {subject, "overall"} else [subject, key]
    else:
        # A game ranking can require a shooting volume in each performance.
        # An appearance count still qualifies the subject supplying the games.
        by = list(groups) if groups and (stat != "games" or "game" not in groups) else [subject]
    label = "games" if stat == "games" else "attempt"
    if len(by) > 1:
        notes.append(f"The {label} minimum applies separately by " + " and ".join(by) + ".")
    elif len(groups) > 1:
        notes.append(f"The {label} minimum applies to each {subject} before the breakdown.")
    return by


def extract_game_floor(text: str):
    text = expand_minimums(text)
    minimum = unique(
        (int(next(g for g in m.groups() if g)) for m in _GAME_FLOOR.finditer(text)),
        "Choose one minimum number of games.",
        1,
    )
    return _GAME_FLOOR.sub(" ", text), minimum


def extract_attempt_floor(text: str):
    """Protect numbers from calendar parsing, keeping implicit cutoffs in place."""
    floors, pending = [], []
    has_rate = bool(ATTEMPTS.keys() & set(text.split()))

    def floor(m):
        first, unit, second, other = m.groups()
        basis = unit or other
        before, after = text[: m.start()].rstrip(), text[m.end() :]
        # This path can express only total attempts. Never strip the
        # number and leave a rate unit to modify the ranked statistic.
        if re.match(r" (?:per|a) (?:game|appearance|contest)\b", after):
            raise Clarification("Which shooting rate should use the per-game attempt minimum?")
        game = GAME_ATTEMPTS.search(before)
        if (game and not (m[0].startswith("min") and WINDOW_WITH.search(before))) or re.match(
            r" in (?:a |1 )?(?:single )?game\b", after
        ):
            return m[0]
        amount = int(first or second)
        if not (m[0].startswith("min") or basis == "attempts"):
            if not has_rate or re.search(r"\b(?:games?|appearances?)\b", before):
                return m[0]
            # Bind owners and windows just as for every other box predicate.
            # Only an unattached leaderboard cutoff can become a sample floor.
            pending.append({"stat": basis, "min_value": amount})
            return f"!{len(pending) - 1}"
        floors.append((amount, basis))
        return " "

    return _ATTEMPT_FLOOR.sub(floor, text), floors, pending


def bind_attempt_floor(text, conditions, floors, pending, *, named):
    """An unmarked cutoff selects a named subject's games or qualifies a leaderboard."""

    def qualify(m):
        index = int(m[1])
        if index >= len(pending) or conditions[index] != pending[index]:
            return m[0]
        cutoff = pending[index]
        floors.append((cutoff["min_value"], cutoff["stat"]))
        return " "

    if pending and not named:
        text = re.sub(r"!(\d+)", qualify, text)
    if len(floors) > 1:
        raise Clarification("Choose one attempt minimum.")
    return (text, *floors[0]) if floors else (text, None, None)


def has_separate_measure(text: str) -> bool:
    """A box cutoff such as 'when they allowed under 100 points' is a condition."""
    # In "top N PPG", the number limits the board, not the statistic.
    text = re.sub(r"\b(?:top|bottom) \d+\b", " ", text)
    return bool(METRICS.keys() & set(_CONDITION.sub(" ", text).split()))


def inferred_margin(number, decided, notes):
    """A margin after 'decided by' is exact, regardless of its size."""
    before = "exactly" if decided or float(number) < 10 else "at least"
    if notes is not None:
        unit = "point" if number == "1" else "points"
        notes.append(f"Using a final margin of {before} {number} {unit}.")
    return before


def extract_conditions(text: str, *, period: str | None = None, notes: list[str] | None = None):
    """Replace each threshold with an ordered marker, preserving its owner and connectives."""

    def margin(m):
        event, decided, before, number, after, suffix = m.groups()
        if after and suffix:
            raise Clarification("Give one comparison for the scoring margin.")
        if number == "no" or number.endswith("%"):
            raise Clarification("Give a final margin in points.")
        # "Won the most games by N" and "wins by N points" use the
        # same convention. Only "decided by" inherently means equality.
        if not (before or after or suffix):
            before = inferred_margin(number, decided, notes)
        stat = "final_abs_margin" if period else "abs_margin"
        return f"{event} {before or ''} {number}{after or suffix or ''} {stat}".replace("  ", " ")

    text = re.sub(
        rf"\b(wins?|won|losses|loss|lost|victor(?:y|ies)|defeats?|games?) (decided )?by "
        rf"(?:({COMPARISON}) *)?({NUMBER})(\+| or more| or fewer)?(?: pts)?"
        r"( or more| or fewer)?(?=$| )",
        margin,
        text,
    )
    # Scoring verbs carry the points unit even when the noun is omitted.
    text = re.sub(
        rf"\b(?:score|scored|scoring) (?:(?:{COMPARISON}) )?{NUMBER}(?:\+| or more| or fewer)?"
        r"(?=$| (?:each|and|or(?! more| fewer)|in|on|with|without|against|vs|"
        r"when|where|per|while|home|away|road|@recent|@end|@[ac]\d+)\b)",
        lambda m: m[0] + " pts",
        text,
    )
    text = re.sub(
        rf"\b({STAT})(?: of| was| is)? *({COMPARISON}) *({NUMBER})(?![\w.%])(?! (?:{STAT})\b)",
        r"\2 \3 \1",
        text,
    )
    text = re.sub(
        rf"\b({STAT})(?: of| was| is)? ({NUMBER})(\+| or more| or fewer)(?=$| )(?! {STAT}\b)",
        r"\2\3 \1",
        text,
    )
    text = re.sub(
        rf"\bbetween ({NUMBER}) and ({NUMBER}) ({STAT})\b",
        r"at least \1 \3 and at most \2 \3",
        text,
    )
    conditions = []
    implicit_minimum = False
    for m in _CONDITION.finditer(text):
        if re.search(r"\b(?:averaging|averages?|averaged|total) $", text[: m.start()]) or text[
            m.end() :
        ].startswith(" per game"):
            raise Clarification("Do you mean a game threshold or a group average?")
        condition = _condition(m)
        if not (m[2] or m[4] or m[6]) and condition.get("min_value", 0) > 0:
            implicit_minimum = True
        conditions.append(condition)
    if notes is not None and implicit_minimum:
        notes.append(
            Note(
                "game_threshold",
                "A game threshold without a comparison means at least that much. "
                "Say exactly to require equality.",
            )
        )
    remaining = _CONDITION.sub("!", text)
    remaining = re.sub(
        r"(?<=!) (and|or) (?:had|recorded|with|has|have|in) (?=!)",
        r" \1 ",
        remaining,
    )
    remaining = re.sub(r"(?<=!) with (?=!)", " and ", remaining)
    if re.search(rf"\b{STAT} and !|! and {STAT}\b", remaining):
        raise Clarification("Give a separate threshold for each statistic.")
    return remaining, conditions


def verify_basis(metric, minimum, unit):
    if minimum and (metric not in ATTEMPTS or unit not in ("attempts", ATTEMPTS[metric])):
        raise Unsupported("Use an attempt minimum matching the shooting percentage.")


def verify_rate_owners(steps, subject):
    """A named participant has player-game inputs, even in a team record."""
    for step in steps:
        stat = step.get("stat")
        individual = subject == "player" and step.get("owner", "subject") == "subject"
        if stat in PLAYER_RATES and not individual:
            raise Clarification("Which player should meet the rate condition?")
        if stat in RATINGS and individual:
            raise Clarification(
                "Should the rating or pace condition apply to the team or its opponent?"
            )
        if children := step.get("conditions"):
            verify_rate_owners(children, "player" if "player_id" in step else subject)
