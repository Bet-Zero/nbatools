"""Bind thresholds to the selected sample before extracting individual game tests."""

import re

from nbatools.interpretation.language import Clarification
from nbatools.interpretation.measures import (
    COMPARISON,
    METRICS,
    NUMBER,
    PER_GAME,
    STAT,
    expand_minimums,
)
from nbatools.interpretation.stat_lines import column_cutoff, line_words
from nbatools.statistics.stat_lines import MEASURES

_POPULATION = re.compile(
    r"^(?:(?:list|show) (?:all )?)?(?:(how many|which) )?(who|players|teams) "
    r"(?:(?:who|that) )?(?:(had|have|has|with|recorded|scored|played|logged|totaled) )?"
)
_SCOPE = re.compile(
    r"\b(?:\d{4}-\d{2}(?!-)|(?:this|last|current|previous|regular|a|single) season|"
    r"playoffs?|postseason|career|all time|(?:first|last|past) \d+ (?:games|seasons))\b"
)
_GAME = re.compile(
    r"\b(?:(?:a|one|1|any|each|every|single) (?:single )?(?:game|appearance|win|loss)|"
    r"(?:how many|which|most|fewest) (?:games|appearances)|"
    rf"(?:highest|lowest|top|bottom|best|worst) (?:\d+ )?(?:{STAT} )?games?|"
    r"streak|times|performances?|consecutive|game log|game by game)\b"
)
_RANK = re.compile(
    r"\b(?:highest|lowest|(?<!at )(?<!no )most|fewest|top|bottom|best|worst|"
    r"leaders?|led|leads|rank)\b"
)
_GAME_INTRO = re.compile(r"\b(?:when|where|(?:in|such|qualifying|\d+) games with)\b")
_AMOUNT = re.compile(
    rf"(?<!\S)(?:(?P<mode>total|average) )?(?:(?P<prefix>{COMPARISON}) *)?"
    rf"(?P<number>{NUMBER})(?P<suffix>\+| or more| or fewer)? "
    rf"(?:(?P<unit>total|career) )?(?P<stat>{STAT})\b(?P<per> per game)?"
)


def _unit(m):
    average = m["per"] or m["stat"] in PER_GAME or m["mode"] == "average"
    if m["unit"] or m["mode"] == "total":
        if average:
            raise Clarification("Is the cutoff a total or a per-game average?")
        return "total"
    if average:
        return "average"


def _volume(m):
    # A detached box line is not a season total. Use the size of a credit
    # count only as a cue inside an already scoped population or ranking.
    return (m["prefix"] or "").startswith("min") or bool(re.fullmatch(r"\d{3,}", m["number"]))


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
        if _GAME.search(text) or re.search(
            r"\bin (?:at least \d+|\d+\+) (?:such |qualifying )?(?:games|appearances)\b", text
        ):
            return None
        cumulative = head[3] == "totaled" or re.search(
            r"\b(?:career|all time|in a season|on the season)\b", text
        )
        if not cumulative and not _SCOPE.search(text):
            return None
        if not cumulative and not any(_volume(m) or _unit(m) == "total" for m in amounts):
            # A scoped population with an explicit bound, or a count of
            # qualifying people, can describe smaller seasonal milestones too.
            # Keep shorthand box lines and scoring events on individual games.
            bounded = first["prefix"] or first["suffix"]
            if metric == "pts" or not (head[1] or bounded):
                return None
            if head[2] == "who":
                if not first["prefix"]:
                    return None
                raise Clarification(
                    "Should that cutoff apply to one game or the total over the selected games?"
                )
        mode = "total"

    if re.match(r"or\b", rest):
        raise Clarification("Should all the cutoffs apply, or just one?")
    tests, comparison = [], ">="
    for current in amounts:
        # A separate volume requirement does not inherit a preceding average.
        mode = _unit(current) or ("total" if _volume(current) else mode)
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
    base = f"{head[2]} {primary.calculation} {primary.metric} {rest}".strip()
    return base, tests, head[1] == "how many"


def _requirement(m):
    """Identify an additional floor without detaching a test from its owner."""
    words = m.string
    stat = METRICS[m["stat"]]
    # Attempts have a separate grammar which checks the shooting-rate basis.
    if stat in ("fga", "fg3a", "fta") or "total_" + stat not in MEASURES:
        return None
    before = words[: m.start()].rstrip()
    if re.search(r"\b(?:top|bottom|averaged?|averaging)$", before):
        return None
    mode = _unit(m)
    if not (m["prefix"] or m["suffix"]):
        if not (re.search(r"\bwith$", before) and (mode or _volume(m))):
            return None
    if not _RANK.search(words) and (stat != "minutes" or not (mode or _volume(m))):
        return None
    if m["unit"] == "career" and not re.search(r"\b(?:career|all time)\b", before):
        raise Clarification("Should both the ranking and the cutoff cover the player's career?")
    # In "last 10 games with a minimum ..." the minimum qualifies the
    # window. In "40 games with 5 assists" the box condition comes first.
    clause = re.sub(r"\b(?:last|first|past) \d+ games with\b", "", before)
    intro = _GAME_INTRO.split(clause)
    minimum = (m["prefix"] or "").startswith("min")
    in_game = len(intro) > 1 and not (minimum and _AMOUNT.search(intro[-1]))
    if _GAME.search(words) or in_game:
        if mode:
            raise Clarification("Should that cutoff apply to a game or the whole sample?")
        return None
    if not mode:
        if stat != "minutes" and not (minimum or _volume(m) and _SCOPE.search(words)):
            return None
        if not (m["prefix"] or _SCOPE.search(words)):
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
    words = re.sub(r"\b((?:at least|min(?:imum)?(?: of)?) \d+) min\b(?! \d)", r"\1 minutes", text)
    if match := re.match(r"^(?:in )?(\d{4}-\d{2}|this season|last season) (.+)", words):
        if _POPULATION.match(match[2]):
            words = f"{match[2]} in {match[1]}"
    if not (
        _POPULATION.match(words)
        or _RANK.search(words)
        or re.search(r"\b(?:min(?:ute)?s?|mpg)\b", words)
    ):
        return text, [], False
    words = expand_minimums(line_words(words))
    words = re.sub(r"\ba total of\b", "total", words)
    words = re.sub(r"\bminutes a game\b", "minutes per game", words)
    words = re.sub(rf"\b({NUMBER}) ({STAT}) or (more|fewer)\b(?! than)", r"\1 or \3 \2", words)
    words = re.sub(r"\b(\d+ (?:total )?minutes) minimum\b(?! (?:of )?\d)", r"minimum \1", words)
    words, tests, count = _achievement(words) or (words, [], False)

    def take(m):
        if test := _requirement(m):
            tests.append(test)
            return " "
        return m[0]

    remaining = _AMOUNT.sub(take, words)
    if not tests:
        return text, [], False
    return " ".join(remaining.split()), tests, count
