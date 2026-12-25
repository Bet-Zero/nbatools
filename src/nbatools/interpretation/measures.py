"""Basketball vocabulary and explicit comparison bounds, independent of data access."""

import re

from nbatools.data.ratings import RATINGS
from nbatools.engine.summary import ADVANCED as PLAYER_RATES
from nbatools.engine.summary import ATTEMPTS, SHOTS
from nbatools.engine.summary import RATES as GAME_RATES
from nbatools.interpretation.language import Clarification, Unsupported, unique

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
_COORDINATED = re.compile(
    rf"\b{_MINIMUM} (\d+ {_GAMES} and \d+ {_ATTEMPTS}|\d+ {_ATTEMPTS} and \d+ {_GAMES})"
)
_GAME_FLOOR = re.compile(
    rf"\b{_MINIMUM} (\d+) {_GAMES}|"
    rf"\b(\d+)(?:\+| or more) {_GAMES}|"
    # A prefix for the next quantity cannot also end a window.
    rf"\b(\d+) {_GAMES} min(?:imum)?\b(?! (?:of )?\d)"
)
_ATTEMPT_FLOOR = re.compile(
    rf"\b{_MINIMUM} (\d+) ({_ATTEMPTS})|"
    rf"\b(\d+)\+ ({_ATTEMPTS})"
)


def canonicalize(text: str) -> str:
    # Descriptive verbs remain attached to the following condition.
    text = re.sub(r"\bscoring (?=(?:(?:" + COMPARISON + r") )?" + NUMBER + r")", "scored ", text)
    text = re.sub(r"\bfta\s*/\s*fga\b", "fta/fga", text)
    # Fold the shot type before matching shorter phrases like 'field goal'.
    text = re.sub(r"\b3 ?pt (?=field goals?\b|fg%|shooting\b)", "3 point ", text)
    text = _ALIASES.sub(lambda m: ALIASES[m[0]], text)
    text = re.sub(
        rf"\b({STAT}) (?:in )?totals?(?= (?:and|without|with|in|on|for|during|against)\b|$)",
        r"total \1",
        text,
    )
    # Expand slash units only on a recognized field. In particular FTA/FGA
    # and assist-to-turnover ratios must stay intact.
    return re.sub(
        rf"\b({STAT})\s*(?:/\s*(?:g|game)| per (?:appearance|contest))\b", r"\1 per game", text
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


def extract_game_floor(text: str):
    # A shared qualifier binds games and attempts in either order. Leave
    # ordinary box-score conjunctions for game selection.
    text = _COORDINATED.sub(lambda m: "minimum " + m[1].replace(" and ", " and minimum "), text)
    minimum = unique(
        (int(next(g for g in m.groups() if g)) for m in _GAME_FLOOR.finditer(text)),
        "Choose one minimum number of games.",
        1,
    )
    return _GAME_FLOOR.sub(" ", text), minimum


def extract_attempt_floor(text: str):
    """An explicit minimum qualifies the sample. Attempts can also filter games."""
    floors = []
    has_rate = bool(ATTEMPTS.keys() & set(text.split()))

    def floor(m):
        first, unit, second, other = m.groups()
        basis = unit or other
        if not (m[0].startswith("min") or basis == "attempts"):
            if not has_rate or re.search(r"\b(?:games?|appearances?)\b", text[: m.start()]):
                return m[0]
        floors.append((int(first or second), basis))
        return " "

    text = _ATTEMPT_FLOOR.sub(floor, text)
    if len(floors) > 1:
        raise Clarification("Choose one attempt minimum.")
    return (text, *floors[0]) if floors else (text, None, None)


def extract_conditions(text: str, *, period: str | None = None):
    """Replace each threshold with an ordered marker, preserving its owner and connectives."""

    def margin(m):
        event, before, number, after, suffix = m.groups()
        if after and suffix:
            raise Clarification("Give one comparison for the scoring margin.")
        before = before or ("" if after or suffix else "exactly")
        stat = "final_abs_margin" if period else "abs_margin"
        return f"{event} {before} {number}{after or suffix or ''} {stat}".replace("  ", " ")

    text = re.sub(
        rf"\b(wins?|won|losses|loss|lost|victories|defeats?|games?) (?:decided )?by "
        rf"(?:({COMPARISON}) )?({NUMBER})(\+| or more| or fewer)?(?: pts)?"
        r"( or more| or fewer)?(?=$| )",
        margin,
        text,
    )
    # Scoring verbs carry the points unit even when the noun is omitted.
    text = re.sub(
        rf"\b(?:score|scored|scoring) (?:(?:{COMPARISON}) )?{NUMBER}(?:\+| or more| or fewer)?"
        rf"(?=$| (?:each|and|or(?! more| fewer)|in|with|against|vs|when|where|per|while|@a\d+)\b)",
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
    for m in _CONDITION.finditer(text):
        if re.search(r"\b(?:averaging|averages?|averaged|total) $", text[: m.start()]) or text[
            m.end() :
        ].startswith(" per game"):
            raise Clarification("Do you mean a game threshold or a group average?")
        conditions.append(_condition(m))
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
