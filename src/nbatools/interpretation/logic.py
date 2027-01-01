"""Bind game predicates to their owners and compile bounded Boolean expressions."""

import math
import re

from nbatools.data.player_games import BOX
from nbatools.engine.models import Location, Logic, Outcome, Presence, Threshold
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.statistics.stat_lines import MEASURES

_OWNER = re.compile(
    r"\b(?:(?:the|their|his) )?(team|opponents?|opp|both teams(?: each)?) "
    r"(?:(?:has|have|had|made|with|recorded) )?(?:an? )?(!\d+(?: (?:and|or) !\d+)*)"
)
_OUTCOME = {
    "wins": "W",
    "win": "W",
    "won": "W",
    "victories": "W",
    "losses": "L",
    "loss": "L",
    "lost": "L",
    "defeats": "L",
}
_VENUE = {"home": "home", "away": "away", "road": "away", "neutral": "neutral"}
_OPERATORS = {"and", "or", "not", "(", ")"}


_PREDICATES = re.compile(r"\( ((?:not )?!\d+(?: (?:and|or) (?:not )?!\d+)*) \)")


_MARGINS = {"margin", "abs_margin", "final_margin", "final_abs_margin"}
_COUNTS = (
    (set(BOX) - {"minutes"})
    | _MARGINS
    | {
        "opp_pts",
        "combined_pts",
        "double_double",
        "triple_double",
        "overtimes",
        "series_game",
    }
)
_SIGNED = {"plus_minus", "margin", "final_margin", "game_score", "net_rating", "rest_advantage"}
_FRACTIONS = {
    key: field.maximum_fraction for key, field in MEASURES.items() if field.maximum_fraction
} | {"standing_pct": 1, "pregame_pct": 1}


def _required(steps):
    # Neither alternatives nor negations imply that every child must hold.
    for step in steps:
        if isinstance(step, Logic):
            if step.op == "and":
                yield from _required(step.conditions)
        else:
            yield step


def explain_order(steps, notes):
    """Distinguish a venue on the selected games from a venue inside a cut or exclusion."""
    window = None
    excluded = False
    for step in steps:
        if "first" in step or "last" in step:
            side = "first" if "first" in step else "last"
            window = f"{side} {step[side]}"
        if step.get("op") == "not":
            excluded = True
        if venue := step.get("venue"):
            if window:
                notes.append(f"Choosing the {window} games before keeping only {venue} games.")
            elif excluded:
                notes.append(f"Keeping only {venue} games, with the exclusion applied.")


def _intersect(box, test, period):
    stat = test.stat
    lo, hi = box.get(stat, (-math.inf if stat in _SIGNED else 0, math.inf))
    if (value := test.min_value) is not None:
        lo = max(lo, math.nextafter(value, math.inf) if test.strict_min else value)
    if (value := test.max_value) is not None:
        hi = min(hi, math.nextafter(value, -math.inf) if test.strict_max else value)
    if stat in _COUNTS:
        lo = math.ceil(lo) if math.isfinite(lo) else lo
        hi = math.floor(hi) if math.isfinite(hi) else hi
    if stat in _FRACTIONS and lo > _FRACTIONS[stat]:
        label = MEASURES[stat].label if stat in MEASURES else "Winning percentage"
        raise Unsupported(f"{label} cannot exceed {_FRACTIONS[stat]:.0%} in one game.")
    if stat in _MARGINS and (not period or stat.startswith("final_")) and lo == hi == 0:
        raise Unsupported("An NBA game cannot end in a tie.")
    if lo > hi:
        unit = "whole number" if stat in _COUNTS else "value"
        raise Unsupported(f"No {unit} can meet those {stat} limits in the same game.")
    box[stat] = lo, hi


def check_game_limits(steps, subject, period):
    """Check necessary conditions on one box, never historical records or season totals."""
    boxes = {}
    venue = outcome = None
    for step in _required(steps):
        if isinstance(step, Location):
            if venue and venue != step.venue:
                raise Clarification("A game has one venue. Use OR or ask for a venue breakdown.")
            venue = step.venue
        elif isinstance(step, Outcome):
            if outcome and outcome != step.wl:
                raise Clarification("A team cannot both win and lose the same game.")
            outcome = step.wl
        elif isinstance(step, Presence):
            check_game_limits(step.conditions, "player", period)
        elif isinstance(step, Threshold):
            owner = subject if step.owner == "subject" else step.owner
            _intersect(boxes.setdefault(owner, {}), step, period)

    for owner, box in boxes.items():
        for credit, total in (
            ("fg3m", "fg3a"),
            ("fgm", "fga"),
            ("ftm", "fta"),
            ("fg3m", "fgm"),
            ("fg3a", "fga"),
            ("fg3m", "fga"),
            ("oreb", "reb"),
            ("dreb", "reb"),
        ):
            if credit in box and total in box and box[credit][0] > box[total][1]:
                raise Unsupported(
                    f"{credit.upper()} cannot exceed {total.upper()} in the same game."
                )
        if "minutes" in box:
            # No fixed cap on overtimes. Only apply an established clock.
            duration = 48 + 5 * box.get("overtimes", (0, math.inf))[1]
            if period in {"Q1", "Q2", "Q3", "Q4", "quarters"}:
                duration = 12
            elif period in {"H1", "H2", "halves"}:
                duration = 24
            maximum = duration * (1 if owner == "player" else 5)
            if box["minutes"][0] > maximum:
                raise Unsupported(f"Only {maximum} minutes are available in that time span.")


def owned(tree, side):
    if "op" in tree:
        return dict(tree, conditions=[owned(child, side) for child in tree["conditions"]])
    if tree["stat"] == "opp_pts":
        raise Clarification("Which side does the scoring condition describe?")
    return dict(tree, owner=side)


def bind_owners(text, conditions):
    """An owner on a group scopes each statistical leaf, including either OR branch."""

    def group(match):
        conditions.append(condition_tree(match[1].split(), conditions))
        return f"!{len(conditions) - 1}"

    while _PREDICATES.search(text):
        text = _PREDICATES.sub(group, text)

    def qualify(match):
        owner, refs = match.groups()
        for index in map(int, re.findall(r"!(\d+)", refs)):
            condition = conditions[index]
            if owner.startswith("both"):
                conditions[index] = {
                    "op": "and",
                    "conditions": [owned(condition, s) for s in ("team", "opponent")],
                }
            else:
                conditions[index] = owned(condition, "team" if owner == "team" else "opponent")
        if owner == "team" and (
            match.start() == 0 or text[: match.start()].endswith(("which ", "what "))
        ):
            return "team " + refs
        return refs

    text = _OWNER.sub(qualify, text)
    if re.search(r"\b(?:team|opponent|both teams) (?:had |has |have )?\( ", text):
        raise Clarification("Identify the owner of each condition in the group.")
    return text


def player_predicate(step, expression, conditions):
    """Conjunctions share an appearance. Alternatives must still belong to that player."""

    def qualify(tree):
        if "op" not in tree:
            if tree.get("owner") or tree.get("stat") == "opp_pts":
                raise Clarification("State the player and team filters separately.")
            return dict(step, conditions=[tree])
        if tree["op"] == "not":
            # Negating a player statistic still requires that player to appear.
            negative = {"op": "not", "conditions": [qualify(tree["conditions"][0])]}
            return {"op": "and", "conditions": [step, negative]}
        children = [qualify(child) for child in tree["conditions"]]
        if tree["op"] == "and" and all("player_id" in child for child in children):
            return dict(step, conditions=[c for child in children for c in child["conditions"]])
        return dict(tree, conditions=children)

    return qualify(condition_tree(expression.split(), conditions))


def condition_tree(tokens: list[str], conditions: list[dict], depth=1):
    """A row must match one OR branch. AND binds more tightly within a branch."""
    if not tokens or depth > 6:
        raise Clarification("Check the order and nesting of the game conditions.")
    for op in ("or", "and"):
        level = 0
        parts = []
        start = 0
        for i, token in enumerate(tokens):
            if token == "(":
                level += 1
            elif token == ")":
                level -= 1
            elif token == op and level == 0:
                parts.append(tokens[start:i])
                start = i + 1
            if level < 0:
                raise Clarification("Check the parentheses around the game conditions.")
        if level:
            raise Clarification("Check the parentheses around the game conditions.")
        if parts:
            return {
                "op": op,
                "conditions": [
                    condition_tree(t, conditions, depth + 1) for t in [*parts, tokens[start:]]
                ],
            }
    if tokens[0] == "not":
        return {"op": "not", "conditions": [condition_tree(tokens[1:], conditions, depth + 1)]}
    if tokens[0] == "(" and tokens[-1] == ")":
        return condition_tree(tokens[1:-1], conditions, depth + 1)
    if len(tokens) == 1 and tokens[0].startswith("!"):
        return conditions[int(tokens[0][1:])]
    raise Clarification("Connect game conditions with AND or OR.")


def compile_conditions(text: str, conditions: list[dict]):
    """Consume only complete predicates. Unread words must still pass intent validation."""
    tokens = []
    for word in text.split():
        if word in _OUTCOME or word in _VENUE:
            tokens.append(f"!{len(conditions)}")
            conditions.append(
                {"wl": _OUTCOME[word]} if word in _OUTCOME else {"venue": _VENUE[word]}
            )
        else:
            tokens.append(word)
    # "Excluding home wins" rejects only the intersection, leaving road wins
    # and every loss. Explicit Boolean NOT keeps its ordinary precedence.
    expression = re.sub(
        r"\b(?:except|excluding|outside of) (?:in |on )?(!\d+(?: !\d+)+)?",
        lambda m: f"not ( {m[1]} )" if m[1] else "not ",
        " ".join(tokens),
    )
    words = []
    steps = []
    part = []

    def flush():
        if not part:
            return
        if not any(token.startswith("!") for token in part):
            if "or" in part or "not" in part:
                raise Unsupported("Apply alternatives and negations to explicit game conditions.")
            part.clear()
            return
        if part[0] == "and":
            part.pop(0)
        if part[-1] == "and":
            part.pop()
        tree = condition_tree(part, conditions)
        if tree.get("op") == "and":
            steps.extend(tree["conditions"])
        else:
            steps.append(tree)
        part.clear()

    for word in expression.split():
        if word.startswith("!") or word in _OPERATORS:
            if (
                part
                and (part[-1].startswith("!") or part[-1] == ")")
                and (word.startswith("!") or word in {"(", "not"})
            ):
                part.append("and")
            part.append(word)
        else:
            flush()
            words.append(word)
    flush()
    if len({step["venue"] for step in steps if "venue" in step}) > 1:
        raise Clarification("Choose a venue or a split.")
    if len({step["wl"] for step in steps if "wl" in step}) > 1:
        raise Clarification("Choose wins or losses.")
    return words, steps
