"""Shared lexical rules. Only known vocabulary and resolved identities may be consumed."""

import re
import unicodedata
from collections.abc import Callable

from nbatools.data.identity import entity_resolution
from nbatools.data.identity.aliases import NEVER_AUTO_RESOLVE_LAST_NAMES

Resolver = Callable[[str], int | None]


class Clarification(ValueError):
    """Several readings could produce different answers."""


class Unsupported(ValueError):
    """An expressed condition cannot be represented safely."""


def player_id(phrase: str) -> int | None:
    """Resolve a complete mention without choosing among people with the same name."""
    name = entity_resolution.resolve_player(phrase)
    if name.is_ambiguous or phrase in NEVER_AUTO_RESOLVE_LAST_NAMES:
        candidates = name.candidates or entity_resolution.player_last_name_candidates(phrase)
        examples = ", ".join(candidates[:3])
        message = "Which player? Please give the full name."
        if examples:
            message += f" Possible matches include {examples}."
        raise Clarification(message)
    if not name.is_confident:
        return None
    ids = entity_resolution.player_ids_for_name(name.resolved)
    if len(ids) > 1:
        raise Clarification("Several players share that name. Use a player ID in the builder.")
    return int(next(iter(ids))) if ids else None


_NUMBERS = dict(
    enumerate(
        (
            "zero one two three four five six seven eight nine ten eleven twelve thirteen "
            "fourteen fifteen sixteen seventeen eighteen nineteen"
        ).split()
    )
)
_NUMBERS.update(
    {
        i * 10: word
        for i, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)
    }
)
_BY_NAME = {word: str(n) for n, word in _NUMBERS.items()}


def normalize(query: str) -> str:
    text = unicodedata.normalize("NFKD", query.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub("[‐‑‒–—−]", "-", text).replace("’", "'").replace("≥", ">=").replace("≤", "<=")
    text = re.sub(r"(?<=[a-z])\.", "", text)
    text = re.sub(r"'s\b|[!?,():;]|\.(?!\d)", " ", text)
    text = re.sub(r"(?<=\w)\s*-\s*(?=[a-z])", " ", text)
    # Hyphenated and written compound numerals are one value.
    text = re.sub(
        r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety) "
        r"(one|two|three|four|five|six|seven|eight|nine)\b",
        lambda m: str(int(_BY_NAME[m[1]]) + int(_BY_NAME[m[2]])),
        text,
    )
    text = re.sub(r"\b(?:" + "|".join(_BY_NAME) + r")\b", lambda m: _BY_NAME[m[0]], text)
    return " ".join(text.split())


def unique(options, message: str, default=None):
    values = set(options)
    if len(values) > 1:
        raise Clarification(message)
    return next(iter(values), default)
