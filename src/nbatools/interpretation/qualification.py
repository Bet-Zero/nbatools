"""Bind thresholds to the selected sample before extracting individual game tests."""

import re

from nbatools.engine.models import ATTEMPTS
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.measures import (
    COMPARISON,
    GAME_ATTEMPTS,
    METRICS,
    NUMBER,
    PER_GAME,
    STAT,
    WINDOW_WITH,
    expand_minimums,
)
from nbatools.interpretation.stat_lines import column_cutoff, line_words
from nbatools.interpretation.subjects import roster_population
from nbatools.interpretation.views import GROUPING
from nbatools.statistics.stat_lines import MEASURES

_POPULATION = re.compile(
    r"^(?:(?:list|show) (?:all )?)?(?:(how many|which|what) )?(who|players?|teams?) "
    r"(?:(?:who|that) )?"
    r"(?:(?:have|has|had) (?=had|recorded|posted|put up|scored|played|logged|totaled|reached))?"
    r"(?:(had|have|has|with|recorded|posted|put up|scored|played|logged|totaled|"
    r"finished with|reached) )?"
)
_SCOPE = re.compile(
    r"\b(?:\d{4}-\d{2}(?!-)|(?:this|last|current|previous|regular|a|single) season|"
    r"playoffs?|postseason|career|all time|(?:first|last|past) \d+ (?:games|seasons))\b"
)
_GAME = re.compile(
    r"\b(?:(?:a|one|1|any|each|every|same|single) (?:single )?(?:game|appearance|win|loss)|"
    r"(?:how many|which|most|fewest) (?:games|appearances)|"
    rf"(?:highest|lowest|top|bottom|best|worst) (?:\d+ )?(?:{STAT} )?games?|"
    r"streak|times|performances?|consecutive|game log|game by game)\b"
)
_RANK = re.compile(
    r"\b(?:highest|lowest|(?<!at )(?<!no )most|fewest|top|bottom|best|worst|"
    r"leaders?|led|leads|rank)\b"
)
_GAME_INTRO = re.compile(r"\b(?:when|where|(?:in|such|qualifying|\d+) games with|record with)\b")
_OUTCOME_COUNT = re.compile(
    r"\b(?:most|fewest|how many) (?:(?:team|player|road|away|home) )*(?:wins|losses)\b"
)
_FREQUENCY = re.compile(
    r"\bin (?:at least \d+|\d+(?:\+| or more)) (?:such |qualifying )?(?:games|appearances)\b"
)
_AMOUNT = re.compile(
    rf"(?<!\S)(?:(?P<mode>total|average) )?(?:(?P<prefix>{COMPARISON}) *)?"
    rf"(?P<number>{NUMBER})(?P<suffix>\+| or more| or fewer)? "
    rf"(?:(?P<unit>total|career) )?(?P<stat>{STAT})\b(?P<per> per game)?"
)
_TRIES = r"(?:attempts|fg3a|fga|fta)"
_TAKING = r"(?:attempt(?:ing|ed)?|takes?|taking|took)"
_BOUND = rf"(?:(?:{COMPARISON}) *)?{NUMBER}(?:\+| or more| or fewer)?"
_ATTEMPT_TEST = re.compile(
    rf"(?<!\S)(?:(?P<verb>averaging|(?:an )?average of) )?(?P<amount>{_BOUND}) "
    rf"(?P<total>(?:total|cumulative) )?(?P<stat>{_TRIES})\b(?P<per> per game)?"
    r"(?P<each> (?:in |for )?(?:each|every) (?:qualifying |selected )?game)?"
)


def attempt_units(words, *, measures=()):
    """Resolve 'attempts' against one shooting rate before extracting any floor."""
    rates = ATTEMPTS.keys() & (measures or words.split())
    bases = {ATTEMPTS[key] for key in rates}
    # "Taking five threes" describes attempts even though "five threes"
    # on its own denotes makes. Only read "attempts" as a verb in a
    # clause like "he attempts", never in "100 attempts, 2 threes".
    shots = {"shots": "fga", "fgm": "fga", "fg3m": "fg3a", "ftm": "fta"}
    words = re.sub(
        rf"\b(?:{_TAKING}|(?<=\bhe )attempts|^attempts) ({_BOUND}) (shots|fgm|fg3m|ftm)\b",
        lambda m: f"{m[1]} {shots[m[2]]}",
        words,
    )
    words = re.sub(rf"(?<!\S)({_BOUND}) shots\b", r"\1 fga", words)
    words = re.sub(
        rf"(?<!\S)({NUMBER}) ({_TRIES}) or (more|fewer)\b(?! than)", r"\1 or \3 \2", words
    )

    def leading_unit(match):
        # A unit attached to a count belongs to it, even right before
        # another minimum. Generic "attempts" has no metric key yet.
        before = words[: match.start()].rstrip()
        last = before.rsplit(" ", 1)[-1]
        if last == "attempts" or (last in METRICS and last not in ATTEMPTS):
            return match[0]
        if GAME_ATTEMPTS.search(before) and not WINDOW_WITH.search(before):
            return match[1]
        return f"{match[1]} per game"

    if bases:
        words = re.sub(
            rf"\bper (?:game|appearance|contest) (min(?:imum)?(?: of)? {NUMBER} "
            rf"(?:(?:total|cumulative) )?{_TRIES})\b",
            leading_unit,
            words,
        )

    def bind(m):
        stat = m["stat"]
        average = m["verb"] or m["per"]
        if (average and m["total"]) or (m["each"] and (average or m["total"])):
            raise Clarification("Test total attempts, average attempts or each game's attempts?")
        if stat == "attempts":
            if len(bases) != 1:
                if measures or average or m["each"] or m["total"]:
                    raise Clarification(
                        "Do you mean field goal, three-point or free throw attempts?"
                    )
                return m[0]
            stat = next(iter(bases))
        elif average and bases and stat not in bases and _RANK.search(words):
            raise Clarification("Specify matching attempts for the shooting rate.")
        amount = m["amount"]
        before = words[: m.start()].rstrip()
        if m["each"] and not re.search("qualifying|selected", m["each"]):
            raise Clarification("Filter to games meeting the cutoff or require it in every game?")
        if average:
            if m["verb"] and re.fullmatch(NUMBER, amount):
                amount = "at least " + amount
            return f"{amount} {stat} per game"
        if m["total"]:
            if GAME_ATTEMPTS.search(before) and not WINDOW_WITH.search(before):
                raise Clarification("Is the attempt minimum for each game or the whole sample?")
            if bases and (
                floor := re.fullmatch(
                    r"(?:(?:minimum(?: of)?|min|at least) (\d+)|(\d+)\+?)", amount
                )
            ):
                amount = f"minimum {floor[1] or floor[2]}"
            return f"{amount} total {stat}"
        # Keep the relationship when the game minimum is extracted later.
        numbered = re.search(r"\b\d+\+? games with(?: a)?$", before)
        if (
            m["each"]
            or _FREQUENCY.match(words[m.end() :].lstrip())
            or (numbered and not amount.startswith("min"))
        ):
            return f"in games with {amount} {stat}"
        if bases and before.endswith(" on") and amount.isdigit():
            return f"minimum {amount} {stat}"
        # A volume appended to the breakdown qualifies its rows. "With",
        # "when" and other game links interrupt the attachment.
        if bases and (cut := re.fullmatch(r"at least (\d+)|(\d+)(?:\+| or more)", amount)):
            if re.search(rf"{GROUPING.pattern}(?: (?:in )?\d{{4}}-\d\d)?$", before):
                return f"minimum {cut[1] or cut[2]} {stat}"
        return f"{amount} {stat}"

    return _ATTEMPT_TEST.sub(bind, words)


def _unit(m):
    average = m["per"] or m["stat"] in PER_GAME or m["mode"] == "average"
    if m["unit"] or m["mode"] == "total":
        if average:
            raise Clarification("Is the cutoff a total or a per-game average?")
        return "total"
    if average:
        return "average"


# A common scale for comparing *unmarked* box achievements. Each pair is
# the 99.5th percentile of positive player/team credits in regular-season
# boxes from 2015-16 through 2024-25. These are language cues, never records
# or eligibility limits. Interpretation needs no access to the data being queried.
_GAME_SCALE = {
    "pts": (40, 145),
    "reb": (17, 62),
    "ast": (13, 39),
    "stl": (5, 16),
    "blk": (5, 13),
    "oreb": (8, 22),
    "dreb": (14, 49),
    "tov": (7, 24),
    "pf": (6, 32),
    "minutes": (43, 289),
    "fgm": (15, 55),
    "fga": (27, 108),
    "fg3m": (7, 23),
    "fg3a": (14, 54),
    "ftm": (13, 35),
    "fta": (15, 43),
}


def _basis_hint(m, team):
    """Compare an unmarked amount with an ordinary large game for this actor."""
    reference = _GAME_SCALE.get(METRICS[m["stat"]])
    if reference and m["number"] != "no" and not m["number"].endswith("%"):
        size = float(m["number"]) / reference[int(team)]
        if size >= 3:
            return "total"
        if size > 1.5:
            return None
    return "game"


def _implicit_basis(amounts, team):
    """One basis for a coordinated achievement, independent of listing vs counting."""
    hints = {_basis_hint(m, team) for m in amounts}
    if "total" in hints:
        return "total"
    if hints == {"game"}:
        return "game"
    raise Clarification(
        "Should that cutoff apply to one game or the total over the selected games?"
    )


def team_outcome_threshold(words):
    """An unlabelled win/loss count may describe the team's own game box."""
    if not _OUTCOME_COUNT.match(words):
        return False
    if re.search(r"\b(?:players?|individual|opponents?)\b", words):
        return False
    hints = {
        _basis_hint(m, False)
        for m in _AMOUNT.finditer(words)
        if not _unit(m) and _basis_hint(m, True) == "game"
    }
    if None in hints and "total" not in hints:
        raise Clarification("Rank teams or players meeting the cutoff in those games?")
    return "total" in hints


def _shared_averages(words):
    """Attach the shared unit before expanding a common comparison.

    Games are a sample size. Explicit units, new comparisons and distinct
    volume requirements end the list to which 'per game' can refer.
    """
    if " per game" not in words and not PER_GAME.keys() & set(words.split()):
        return words
    pending, insert = [], []
    previous = None
    averaging = False
    team = bool(re.search(r"\bteams?\b", words)) and not re.search(r"\bplayers?\b", words)
    for m in _AMOUNT.finditer(words):
        mode = _unit(m)
        if previous and (
            words[previous.end() : m.start()].strip() not in ("", "and", "&")
            or m["prefix"]
            and (m["prefix"] != "at least" or previous["prefix"] != "at least")
        ):
            pending.clear()
            averaging = False
        previous = m
        if mode == "average":
            insert.extend(pending)
            pending.clear()
            averaging = True
        elif (
            mode == "total"
            or _basis_hint(m, team) == "total"
            or "avg_" + METRICS[m["stat"]] not in MEASURES
        ):
            pending.clear()
            averaging = False
        elif averaging:
            insert.append(m.end())
        else:
            pending.append(m.end())
    for pos in reversed(insert):
        words = words[:pos] + " per game" + words[pos:]
    return words


def _test(m, mode, inherited=">="):
    number = m["number"]
    if number == "no":
        if m["prefix"] or m["suffix"]:
            raise Clarification("Give one comparison for the cutoff.")
        number = "0"
    if float(number.rstrip("%")) == 0:
        inherited = "="
    return column_cutoff(m["prefix"], number, m["suffix"], m["stat"], mode, inherited)


def _achievement(text):
    head = _POPULATION.match(text)
    if not head or not (first := _AMOUNT.match(text, head.end())):
        return None
    if head[2] in {"player", "team"} and head[1] not in {"which", "what"}:
        return None
    population = {"player": "players", "team": "teams"}.get(head[2], head[2])
    team = population == "teams"
    metric = METRICS[first["stat"]]
    if "total_" + metric not in MEASURES or _RANK.search(text[first.end() :]):
        return None
    if head[3] == "scored" and metric != "pts":
        raise Clarification("Which statistic applies to the scoring threshold?")
    if head[3] == "played" and metric != "minutes":
        return None
    # Read the whole coordinated line before choosing its grain. Changing
    # the order of two milestones must not turn them into game filters.
    amounts = [first]
    rest = text[first.end() :].strip()
    while another := _AMOUNT.match(rest.removeprefix("and ")):
        amounts.append(another)
        rest = another.string[another.end() :].strip()
    mode = _unit(first)
    if not mode:
        if _GAME.search(text) or _FREQUENCY.search(text):
            if _AMOUNT.search(rest) and any(_basis_hint(m, team) == "total" for m in amounts):
                raise Clarification("Should all the cutoffs hold in one game or is one a total?")
            return None
        overall = rest.endswith("in total")
        rest = rest.removesuffix("in total").strip()
        cumulative = (
            overall
            or head[3] == "totaled"
            or re.search(r"\b(?:career|all time|in a season|(?:on|for) the season)\b", text)
            or any(_unit(m) == "total" for m in amounts)
        )
        if not cumulative and not _SCOPE.search(text) and re.search(r"\bin (?:19|20)\d\d\b", rest):
            raise Clarification("Which season or calendar year should the cutoff cover?")
        mode = "total" if cumulative else _implicit_basis(amounts, team)
        if mode == "game":
            # Let ordered box selection bind all conditions to the same
            # appearance. The noun being counted does not change that test.
            return None

    if re.match(r"or\b", rest):
        raise Clarification("Should all the cutoffs apply, or just one?")
    tests, comparison = [], ">="
    for current in amounts:
        # A separate volume requirement does not inherit a preceding average.
        volume = _basis_hint(current, team) == "total"
        mode = _unit(current) or ("total" if volume else mode)
        if not (current["prefix"] or current["suffix"]) and re.fullmatch(
            r"(?:19|20)\d\d", current["number"]
        ):
            raise Clarification("Should that total be reached exactly or used as a minimum?")
        test, comparison = _test(current, mode, comparison)
        tests.append(test)
    # Leave player/team resolution and ordered filters to the ordinary grammar.
    primary = MEASURES[tests[0]["column"]]
    if any(m["unit"] == "career" for m in amounts):
        rest = "career " + rest
    # "In a season" supplies the unit. If that single season is also
    # named, a second grouping would make a distinct count ambiguous.
    rest = re.sub(
        r"^in a (?:single )?season (?=(?:in )?(?:\d{4}-\d\d|this season|last season)$)", "", rest
    )
    base = f"{population} {primary.calculation} {primary.metric} {rest}".strip()
    return base, tests, head[1] == "how many"


def _requirement(m, *, qualified):
    """Identify an additional floor without detaching a test from its owner."""
    words = m.string
    stat = METRICS[m["stat"]]
    if "total_" + stat not in MEASURES:
        return None
    before = words[: m.start()].rstrip()
    if re.search(r"\b(?:top|bottom|averaged?|averaging)$", before):
        return None
    mode = _unit(m)
    attempts = stat in ATTEMPTS.values()
    if attempts and not mode:
        # Ordinary attempt floors still use the original keyed minimum.
        return None
    # A ranking inside the opponent clause belongs to the opponent study.
    ranked = _RANK.search(re.split(r"\b(?:against|versus|vs)\b", words, maxsplit=1)[0])
    team = bool(re.search(r"\bteams?\b", before)) and not re.search(r"\bplayers?\b", before)
    volume = _basis_hint(m, team) == "total"
    attached = re.search(r"\b(?:with|on)$", before)
    minimum = (m["prefix"] or "").startswith("min")
    # A minutes floor coordinated with a sample size qualifies that sample.
    # A lone named player's ordinary minutes condition still selects games.
    alongside_games = minimum and re.search(r"\b(?:min(?:imum)?|at least) \d+ games\b", words)
    if not (m["prefix"] or m["suffix"]):
        if not (attached and (mode or volume)):
            return None
    if (
        not ranked
        and not (mode and attached and qualified)
        and not (attempts and ATTEMPTS.keys() & set(words.split()))
        and (stat != "minutes" or not (mode or volume or alongside_games))
    ):
        return None
    if m["unit"] == "career" and not re.search(r"\b(?:career|all time)\b", before):
        raise Clarification("Should both the ranking and the cutoff cover the player's career?")
    # "Most wins with ..." counts games satisfying the condition. In
    # "highest PPG in road wins with ..." the wins only define the sample.
    if not mode and (outcome := _OUTCOME_COUNT.search(before)):
        tail = before[outcome.end() :]
        if re.search(r"\b(?:with|scored|when)\b", tail) and not re.search(
            r"\b(?:among|by)\b", tail
        ):
            return None
    # In "last 10 games with a minimum ..." the minimum qualifies the
    # window. In "40 games with 5 assists" the box condition comes first.
    clause = WINDOW_WITH.sub("", before)
    if mode == "average":
        clause = re.sub(r"\b(?:minimum|at least|min) \d+ games with$", "", clause)
    intro = _GAME_INTRO.split(clause)
    # Once an explicit sample size follows a game predicate, another
    # qualification belongs to that selected sample, even in "N+ APG" form.
    sample_size = re.search(r"\b(?:min(?:imum)?|at least) \d+ games\b", intro[-1])
    in_game = len(intro) > 1 and not ((minimum or sample_size) and _AMOUNT.search(intro[-1]))
    if _GAME.search(words) or in_game:
        if mode:
            raise Clarification("Should that cutoff apply to a game or the whole sample?")
        return None
    if not (mode or minimum or volume):
        return None
    if re.search(r"\b(?:or|not)$", before) or re.match(r" or\b", words[m.end() :]):
        raise Clarification("Should all the minimums apply, or just one?")
    return _test(m, mode or "total")[0]


def sample_requirements(text):
    """Return the selection, calculated column tests and population-count intent."""
    if not re.search(r"\d", text):
        return text, [], False
    # These calculations have their own minutes and qualification rules.
    if re.search(r"\b(?:lineups?|on off|clutch|per (?:\d+|min(?:ute)?s?))\b", text):
        return text, [], False
    if match := re.match(r"^(?:in )?(\d{4}-\d{2}|this season|last season) (.+)", text):
        if _POPULATION.match(match[2]) or roster_population(match[2])[1]:
            text = f"{match[2]} in {match[1]}"
    population, filters = roster_population(text)
    if filters:
        # An adjective does not change a threshold's unit or turn a count
        # of qualifying people into a count of their appearances.
        words = line_words(population).replace(" a total of ", " total ")
        words = re.sub(r"\bplayers (?:(?:who|that) )?averag(?:ed|ing)\b", "players average", words)
        head = _POPULATION.match(words)
        if head and _AMOUNT.match(words, head.end()):
            selection, tests, count = _requirements(words)
            return f"{filters} {selection}", tests, count
    return _requirements(text)


def _requirements(text):
    text = re.sub(r"\b(players|teams) that (had|recorded|scored|made)\b", r"\1 \2", text)
    words = re.sub(r"\b((?:at least|min(?:imum)?(?: of)?) \d+) min\b(?! \d)", r"\1 minutes", text)
    if not (
        _POPULATION.match(words)
        or _RANK.search(words)
        or re.search(rf"\b(?:min(?:ute)?s?|mpg|{_TRIES}|3pa|shots|{_TAKING})\b", words)
    ):
        return text, [], False
    words = re.sub(
        r"\b(?:for the (?:entire|whole) season|as a season total)\b", "for the season", words
    )
    words = line_words(words)
    if _RANK.search(words):
        words = re.sub(
            rf"\bamong (players|teams) (?:who )?averag(?:e|ed|ing) (?:at least )?"
            rf"({NUMBER})\+? ({STAT})(?: per game)?\b",
            r"among \1 minimum \2 \3 per game",
            words,
        )
    words = re.sub(r"\ba total of\b", "total", words)
    words = re.sub(
        rf"\b({STAT}|attempts) (?:(?:a|per) (?:game|appearance|contest)|on average)\b",
        r"\1 per game",
        words,
    )
    attempts = attempt_units(words)
    shared = _shared_averages(attempts)
    # Only now can an explicit total become an ordinary keyed attempt
    # minimum. Earlier conversion would let a neighbouring average claim it.
    floors = shared
    if ATTEMPTS.keys() & set(words.split()):
        floors = re.sub(rf"\bminimum (\d+) total ({_TRIES})\b", r"minimum \1 \2", shared)
    if attempts != words or shared != floors:
        # Keep an explicit game filter even if there are no aggregate tests.
        text = floors
    words = expand_minimums(floors)
    words = re.sub(rf"\b({NUMBER}) ({STAT}) or (more|fewer)\b(?! than)", r"\1 or \3 \2", words)
    words = re.sub(r"\b(\d+ (?:total )?minutes) minimum\b(?! (?:of )?\d)", r"minimum \1", words)
    words, tests, count = _achievement(words) or (words, [], False)
    qualified = bool(tests) or bool(_POPULATION.match(words) and re.search(r"\baverag\w*\b", words))

    def take(m):
        if test := _requirement(m, qualified=qualified):
            tests.append(test)
            return " "
        return m[0]

    remaining = _AMOUNT.sub(take, words)
    if not tests:
        return text, [], False
    return " ".join(remaining.split()), tests, count
