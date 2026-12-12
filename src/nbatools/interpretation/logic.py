"""Bind game predicates to their owners and compile bounded Boolean expressions."""

import re

from nbatools.interpretation.language import Clarification, Unsupported

_OWNER = re.compile(
    r"\b(?:(?:the|their|his) )?(team|opponents?|opp|both teams(?: each)?) "
    r"(!\d+(?: and !\d+)*)"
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


def bind_owners(text, conditions):
    """Resolve modifiers before person references so an external filter stays external."""

    def qualify(match):
        owner, refs = match.groups()
        both = owner.startswith("both")
        side = "team" if owner == "team" else "opponent"
        for index in map(int, re.findall(r"!(\d+)", refs)):
            condition = conditions[index]
            if condition["stat"] == "opp_pts":
                raise Clarification("Which side does the scoring condition describe?")
            if both:
                conditions[index] = {
                    "op": "and",
                    "conditions": [dict(condition, owner=s) for s in ("team", "opponent")],
                }
            else:
                condition["owner"] = side
        return refs

    return _OWNER.sub(qualify, text)


def _tree(tokens: list[str], conditions: list[dict], depth=1):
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
                "conditions": [_tree(t, conditions, depth + 1) for t in [*parts, tokens[start:]]],
            }
    if tokens[0] == "not":
        return {"op": "not", "conditions": [_tree(tokens[1:], conditions, depth + 1)]}
    if tokens[0] == "(" and tokens[-1] == ")":
        return _tree(tokens[1:-1], conditions, depth + 1)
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
        tree = _tree(part, conditions)
        if tree.get("op") == "and":
            steps.extend(tree["conditions"])
        else:
            steps.append(tree)
        part.clear()

    for word in tokens:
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
