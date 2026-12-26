"""Recognize ordered teammate comparisons before resolving the ordinary split."""

import re

from nbatools.engine.models import ATTEMPTS, Last, Outcome, Presence
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.measures import METRICS, PER_GAME, RATES, STAT, canonicalize
from nbatools.statistics.stat_lines import MEASURES

# A threshold ("with 5+ assists") still belongs to the selection grammar.
_SIDE = r"\b(with|without)\b(?! (?:\d{1,3}(?!\d)|[<>]|at least |at most |more than |fewer than ))"
_MORE = re.compile(r"^how (much|many) more\b")
_DIRECTION = "Which way should I subtract, with minus without or without minus with?"


def split_words(text: str, *, contextual=False) -> tuple[str, str | None]:
    """Leave names, measures and game conditions for the normal question grammar."""
    if re.search(r"(?:\bpercent(?:age)?|%) more\b", text):
        raise Unsupported("Relative percent change is unavailable. Ask for a signed difference.")
    more = _MORE.match(text)
    if not more and not re.search(
        r"\b(?:with|without) .*?(?<!plus )\bminus (?:with|without)\b", text
    ):
        return text, None
    sides = list(re.finditer(_SIDE, text))
    if not sides or len(sides) > 2:
        raise Clarification(_DIRECTION)
    first = sides[0]
    direction = "with_minus_without" if first[1] == "with" else "without_minus_with"
    before, after = text[: first.start()], text[first.end() :]
    if more:
        # Retain the usual quantity vs per-game distinction for "how many".
        before = _MORE.sub("how many" if more[1] == "many" else "", before).lstrip()
    if len(sides) == 2:
        second = sides[1]
        between = text[first.end() : second.start()].strip()
        tail = text[second.end() :].strip()
        if first[1] == second[1]:
            raise Clarification(_DIRECTION)
        if between == "minus" or (more and between == "than"):
            after = " " + tail
        else:
            connector = re.fullmatch(r"(.+?) (minus|than|vs|versus|compared to)", between)
            if not connector or (not more and connector[2] != "minus"):
                raise Clarification(_DIRECTION)
            # Consume only a pronoun or a repeated mention of the same person.
            name = connector[1]
            other = re.match(rf"^(?:him|them|{re.escape(name)})\b", tail)
            if other:
                tail = tail[other.end() :]
            elif tail and not re.match(r"(?:in |during |for |\d)", tail):
                raise Clarification("Name the same teammate on both sides of the split.")
            after = " " + name + " " + tail
    if not contextual and (not after.strip() or re.match(r"^(?:him|them)\b", after.strip())):
        raise Clarification("Name the teammate for the with and without comparison.")
    return " ".join((before + "with and without" + after).split()), direction


def edit_split(previous, words, conditions, resolve):
    """Apply one local edit. The caller revalidates the entire changed request."""
    text, direction = split_words(words, contextual=True)
    if not previous.split_by_player:
        if direction:
            raise Clarification("Which player and teammate should I split by?")
        return None

    data = previous.model_dump()
    if not direction:
        text = re.sub(r"^with(?: (?:vs|versus) | */ *)without\b", "with and without", text)
        text = re.sub(
            r"^with (.+?) (?:vs|versus|and|compared to) without him$", r"with and without \1", text
        )
    if side := re.fullmatch(
        r"(?:(?:only|just|compare) )?(with and without|with|without)(?: (.+?))?(?: only)?", text
    ):
        name = side[2]
        if name in (None, "him", "them"):
            if any(isinstance(step, Presence) for step in conditions):
                raise Clarification("Which teammate do you mean?")
        elif resolve(name) != previous.split_by_player:
            raise Clarification("Should the split teammate change?")
        if direction:
            data["split_difference"] = direction
        else:
            data.pop("split_difference", None)
            if side[1] != "with and without":
                teammate = data.pop("split_by_player")
                data["steps"] = [*data["steps"], dict(player_id=teammate, state=side[1])]
        return data
    if direction:
        raise Clarification("Specify one direction for the existing teammate split.")

    if outcome := re.fullmatch(r"(?:in )?(?:only )?(wins|losses|w|l)(?: only)?", words):
        existing = [s for s in conditions if isinstance(s, Outcome)]
        steps = list(data["steps"])
        change = {"wl": outcome[1][0].upper()}
        if existing:
            if len(existing) != 1 or existing[0] not in previous.steps:
                raise Clarification("Which win or loss condition should change?")
            steps[previous.steps.index(existing[0])] = change
        elif any(isinstance(s, Last) for s in conditions):
            raise Clarification("Apply the outcome before or after selecting recent games?")
        else:
            steps.append(change)
        data["steps"] = steps
        return data

    text = canonicalize(words)
    if edit := re.fullmatch(rf"(?:(average|avg|total) )?({STAT})( per game)?", text):
        unit, word, per_game = edit.groups()
        metric = METRICS[word]
        average = per_game or word in PER_GAME or unit in ("average", "avg")
        if previous.calculation not in ("average", "total", "rate") or (
            unit == "total" and (average or metric in RATES)
        ):
            raise Clarification("Which calculation should the split use?")
        if metric in RATES:
            calculation = "rate"
        elif unit == "total" or (previous.calculation == "total" and not average):
            calculation = "total"
        else:
            calculation = "average"
        if previous.min_attempts and (
            metric not in ATTEMPTS or ATTEMPTS[metric] != ATTEMPTS.get(previous.metric)
        ):
            raise Clarification("Which attempt minimum should apply to the new measure?")
        if plan := data.get("analysis"):
            keys = [
                key
                for key, spec in MEASURES.items()
                if (spec.metric, spec.calculation) == (metric, calculation)
            ]
            if len(keys) != 1 or len(plan["measures"]) != 1 or plan["having"] or plan["rank_by"]:
                raise Clarification("Which stat line column and qualifications should change?")
            plan["measures"] = keys
        data.update(metric=metric, calculation=calculation)
        return data
    if previous.split_difference and re.search(rf"\b{STAT}\b|\brecord\b", text):
        raise Clarification("Which single statistic should the difference measure?")
    return None
