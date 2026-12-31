"""Bind game predicates to their owners and compile bounded Boolean expressions."""

import re

from nbatools.interpretation.language import Clarification, Unsupported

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
