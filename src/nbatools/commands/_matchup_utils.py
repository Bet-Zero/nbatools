"""Matchup, comparison, and entity-detection parsing helpers.

Pure functions for:
- detecting head-to-head / matchup phrasing
- extracting player and team comparisons (A vs B)
- extracting opponent references
- detecting player and team entities in free text
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import lru_cache

from nbatools.commands._constants import (
    STAT_ALIASES,
    STAT_EQUALITY_OPERATOR,
    STOP_WORDS,
    normalize_text,
)
from nbatools.commands.entity_resolution import (
    PLAYER_ALIASES,
    TEAM_ALIASES,
    ResolutionResult,
    mask_copula_team_lookalikes,
    mask_player_owned_team_words,
    phrase_has_partial_nickname_player_typo,
    player_ids_for_name,
    resolve_player_in_query,
    resolve_team_in_query,
)

# ---------------------------------------------------------------------------
# Entity detection helpers
# ---------------------------------------------------------------------------


def detect_player(text: str) -> str | None:
    result = resolve_player_in_query(text)
    return result.resolved if result.is_confident else None


def detect_player_resolved(text: str) -> ResolutionResult:
    """Like detect_player but returns full resolution result including ambiguity.

    The resolver already scans every curated alias (normalized), so there is
    no second raw-alias scan: that fallback could only bypass full-name
    precedence or turn an ambiguous last name into one arbitrary player.
    """
    return resolve_player_in_query(text)


def detect_team_in_text(text: str) -> str | None:
    scan_text = mask_player_owned_team_words(mask_copula_team_lookalikes(text))
    for key in sorted(TEAM_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", scan_text):
            return TEAM_ALIASES[key]
    # Fall back to entity resolution for abbreviations etc.
    result = resolve_team_in_query(text)
    if result.is_confident:
        return result.resolved
    return None


def detect_team_resolved(text: str) -> ResolutionResult:
    """Like detect_team_in_text but returns full ResolutionResult."""
    scan_text = mask_player_owned_team_words(mask_copula_team_lookalikes(text))
    for key in sorted(TEAM_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", scan_text):
            return ResolutionResult(
                resolved=TEAM_ALIASES[key],
                candidates=[TEAM_ALIASES[key]],
                confidence="confident",
                source="team_alias",
            )
    return resolve_team_in_query(text)


# ---------------------------------------------------------------------------
# Matchup / head-to-head helpers
# ---------------------------------------------------------------------------

MATCHUP_NOISE_PATTERN = r"\b(?:head\s*[- ]\s*to\s*[- ]\s*head|h2h|matchup|matchups)\b"


def strip_matchup_noise(text: str) -> str:
    # normalize_text here is for whitespace cleanup after regex substitution,
    # not primary normalization (text is already normalized at pipeline entry).
    return normalize_text(re.sub(MATCHUP_NOISE_PATTERN, " ", text))


def detect_head_to_head(text: str) -> bool:
    return bool(re.search(MATCHUP_NOISE_PATTERN, text)) or bool(
        re.search(r"\bgames?\s+against\s+(?:each\s+other|one\s+another)\b", text)
    )


# ---------------------------------------------------------------------------
# Comparison / opponent extraction
# ---------------------------------------------------------------------------


_OPPONENT_TEAM_PREFIX = re.compile(
    r"\b(?:vs\.?|versus|against)\s+(?:the\s+)?(?P<team>"
    + "|".join(re.escape(alias) for alias in sorted(TEAM_ALIASES, key=len, reverse=True))
    + r")(?![\w'-])"
)


def detect_opponent(text: str) -> tuple[str | None, str]:
    cleaned_text = strip_matchup_noise(text)
    scan_text = mask_player_owned_team_words(cleaned_text)

    # Consume the resolved entity span, not an open-ended phrase. Punctuation
    # and following clauses belong to the remaining request: "against Utah by
    # season:" must retain the grouping, and "against Denver scoring ..." must
    # retain the scoring predicate. Longest aliases protect multiword names.
    matched_team = _OPPONENT_TEAM_PREFIX.search(scan_text)
    if matched_team:
        opponent = TEAM_ALIASES[matched_team.group("team")]
        cleaned = cleaned_text[: matched_team.start()] + " " + cleaned_text[matched_team.end() :]
        return opponent, normalize_text(cleaned)

    # A count after the team ("vs Celtics 15+ threes") also ends the phrase;
    # "+" is outside the phrase characters, so the match failed and the
    # opponent was read as the subject team.
    count = r"\s+\d+(?:\.\d+)?(?:\+|\s)"
    patterns = [
        rf"\bvs\.?\s+([a-z0-9 .&'-]+?)(?=\s+{STOP_WORDS}\b|{count}|$)",
        rf"\bversus\s+([a-z0-9 .&'-]+?)(?=\s+{STOP_WORDS}\b|{count}|$)",
        rf"\bagainst\s+([a-z0-9 .&'-]+?)(?=\s+{STOP_WORDS}\b|{count}|$)",
    ]

    for pattern in patterns:
        m = re.search(pattern, scan_text)
        if not m:
            continue

        phrase = m.group(1).strip()
        detected = detect_team_in_text(phrase)
        if detected:
            cleaned = (cleaned_text[: m.start()] + " " + cleaned_text[m.end() :]).strip()
            # Whitespace cleanup after string surgery.
            cleaned = normalize_text(cleaned)
            return detected, cleaned

    return None, cleaned_text


def extract_player_comparison(text: str) -> tuple[str | None, str | None]:
    cleaned_text = strip_matchup_noise(text)

    for alias_a, player_a in sorted(PLAYER_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        stop = STOP_WORDS
        pattern = (  # noqa: E501
            rf"\b{re.escape(alias_a)}\b\s+(?:vs\.?|versus)\s+([a-z0-9 .&'\-]+?)"
            rf"(?=\s+(?:{stop}|against|vs\.?|versus)\b|$)"
        )
        m = re.search(pattern, cleaned_text)
        if not m:
            continue

        phrase_b = m.group(1).strip()
        if detect_team_in_text(phrase_b):
            continue
        player_b = detect_player(phrase_b)
        if player_b:
            return player_a, player_b

    explicit = _extract_full_name_comparison(cleaned_text)
    if explicit != (None, None):
        return explicit

    question_form = _extract_question_form_player_comparison(cleaned_text)
    if question_form != (None, None):
        return question_form

    choice = player_choice_operands(cleaned_text)
    if choice:
        player_a = _side_player(choice[0])
        player_b = _side_player(choice[1])
        if player_a and player_b and player_a != player_b:
            return player_a, player_b

    return _teammate_comparison(cleaned_text)


# "compare A and B" or "who's better A or B": the two forms where a side is a
# person. "compare A with B" is a with-player condition, never a second side.
_COMPARE_CONNECTOR = re.compile(r"\bcompare\s+[a-z0-9 .&'\-]+?\s+(and|with)\s+")
_WITH_WORDS = re.compile(r"\bwith(?:out)?\b")

# A bare last name fans use for one player above all others: "compare lebron
# and jordan" is Michael Jordan. Only as a comparison side, before the
# teammate reading, and only when that player is among the candidates.
FAMOUS_LAST_NAME_DEFAULTS: dict[str, str] = {"jordan": "Michael Jordan"}


def _teammate_comparison(text: str) -> tuple[str | None, str | None]:
    """ "who's better tatum or brown": a shared last name beside a named player
    reads as his only teammate of that name (Jaylen Brown, Tatum's teammate);
    "compare lebron and jordan" reads a famous last name (Michael Jordan).
    """
    if _WITH_WORDS.search(text):
        # "compare tatum with brown (and ...)": a with-player condition.
        return None, None
    connector = _COMPARE_CONNECTOR.search(text)
    if connector:
        if connector.group(1) != "and":
            return None, None
    elif not _PLAYER_CHOICE_RE.search(text):
        return None, None
    operands = comparison_operand_phrases(text)
    if not operands:
        return None, None
    (player_a, name_a), (player_b, name_b) = (comparison_side_reading(side) for side in operands)
    if player_a and name_b:
        other = _named_side(name_b, player_a)
        return (player_a, other) if other else (None, None)
    if player_b and name_a:
        other = _named_side(name_a, player_b)
        return (other, player_b) if other else (None, None)
    return None, None


def _named_side(name: str, partner: str) -> str | None:
    """The player a one-word shared last name means beside ``partner``."""
    name = name.strip()
    if len(name.split()) != 1:
        return None
    candidates = resolve_player_in_query(name).candidates
    if len(candidates) < 2 or partner in candidates:
        return None
    famous = FAMOUS_LAST_NAME_DEFAULTS.get(name)
    if famous in candidates:
        # Before the teammate reading: DeAndre Jordan was LeBron's teammate
        # (2021-22), but "compare lebron and jordan" means Michael Jordan.
        return famous
    try:
        return teammate_reading(candidates, partner)
    except _StintsUnavailable:
        return None  # a season file could not be read: don't guess


class _StintsUnavailable(Exception):
    """A season file needed for the teammate reading could not be read."""


def teammate_reading(candidates: list[str], partner: str) -> str | None:
    """The one candidate who ever shared a team and season with ``partner``.

    Raises ``_StintsUnavailable`` when a needed season file can't be read.
    """
    from nbatools.data_source import data_source_cache_key

    stints = _team_seasons(data_source_cache_key(), (partner, *sorted(candidates)))
    if stints is None:
        raise _StintsUnavailable
    partner_stints = stints.get(partner, frozenset())
    mates = [c for c in candidates if stints.get(c, frozenset()) & partner_stints]
    return mates[0] if len(mates) == 1 else None


@lru_cache(maxsize=64)
def _team_seasons(
    source_key: str, names: tuple[str, ...]
) -> dict[str, frozenset[tuple[str, str]]] | None:
    """Each named player's (season, team) stints in the partner's seasons.

    ``names[0]`` is the partner; only the seasons he played need reading.
    None when any needed season file cannot be read.
    """
    from nbatools.commands.entity_resolution import player_seasons_for_name
    from nbatools.data_source import data_glob, data_prefetch, data_read_csv

    paths = {
        str(path).rsplit("/", 1)[-1].split("_", 1)[0]: path
        for path in data_glob("raw/player_game_stats/*_regular_season.csv")
    }
    partner_seasons = player_seasons_for_name(names[0], sorted(paths))
    if partner_seasons is not None:
        paths = {season: path for season, path in paths.items() if season in partner_seasons}
    data_prefetch(paths.values())
    wanted = set(names)
    stints: dict[str, set[tuple[str, str]]] = {}
    try:
        for season, path in sorted(paths.items()):
            frame = data_read_csv(
                path,
                usecols=lambda column: column in {"player_name", "team_abbr"},
                dtype=str,
            )
            rows = frame[frame["player_name"].isin(wanted)].drop_duplicates()
            for player, team in zip(rows["player_name"], rows["team_abbr"], strict=True):
                stints.setdefault(player, set()).add((season, team))
    except Exception:
        return None
    return {player: frozenset(seasons) for player, seasons in stints.items()}


# "who's better this season tatum or brown", "Tatum or Brown, who was better".
_PLAYER_CHOICE_RE = re.compile(
    r"\bwho(?:'?s|\s+is|\s+was|\s+has\s+been|\s+would\s+be)?\s+(?:the\s+)?"
    r"better(?:\s+player)?\b"
)


# Words that make a comparison side a stat, a scope or a split, not a name:
# "compare lebron points and assists", "this season and last season",
# "wins and losses", "and the league average".
_NON_NAME_WORDS = frozenset(
    """
    last this next previous current season seasons year years career playoffs playoff
    regular postseason wins win losses loss home away road first second third fourth
    half halves quarter quarters before after during the league average averages
    teammates teammate team teams rest starter starters bench clutch non games game his
    her their he she him when trade break star all in as off on with without plays
    plays sits sat points stats stat numbers record a an of vs versus against
    """.split()
)
_SCOPE_LEAD = re.compile(
    r"^(?:(?:this|last|current|the|in|during|of|career|season|year|regular|playoffs?|"
    r"postseason|all[- ]time|(?:19|20)\d{2}(?:-\d{2})?)\s+)+"
)


def _side_name_text(phrase: str) -> str:
    """The name part of a comparison side: "this season tatum" -> "tatum"."""
    cleaned = _SCOPE_LEAD.sub("", _clean_comparison_player_phrase(phrase))
    cleaned = re.sub(rf"(?:^|\s+){_COMPARISON_TRAILING_CONTEXT}\b.*$", "", cleaned)
    return normalize_text(cleaned.strip(" .,"))


def _looks_like_a_name(text: str) -> bool:
    words = text.split()
    if not 1 <= len(words) <= 3:
        return False
    if any(not re.fullmatch(r"[a-z][a-z.'\-]*", word) for word in words):
        return False
    if any(word in _NON_NAME_WORDS or word in STAT_ALIASES for word in words):
        return False
    return not detect_team_in_text(text)


def _side_player(phrase: str) -> str | None:
    """The one player a side names; None if it names none or more than one."""
    player = _resolve_comparison_player_phrase(phrase)
    if not player:
        return None
    own_name = normalize_text(player.replace("-", " "))
    for word in _side_name_text(phrase).split():
        if word in own_name:
            continue
        other = resolve_player_in_query(word)
        if other.is_confident and other.resolved != player:
            # "who's better lebron curry or durant": two players on one side.
            return None
    return player


def comparison_side_reading(phrase: str) -> tuple[str | None, str | None]:
    """(player, unclear name) for one side of a two-player comparison.

    Exactly one of them is set when the side reads as one person; both are
    None when the side is a stat, scope, split, team or several players.
    """
    player = _side_player(phrase)
    if player:
        return player, None
    if _resolve_comparison_player_phrase(phrase):
        return None, None  # names more than one player
    name = _side_name_text(phrase)
    return (None, name) if _looks_like_a_name(name) else (None, None)


def player_choice_operands(text: str) -> tuple[str, str] | None:
    """Return the two sides of a "who's better A or B" question between people.

    None when a side is a team, carries an opponent ("vs the Celtics"), names
    several players, or is not a name at all; those stay as before.
    """
    cleaned = normalize_text(text)
    match = _PLAYER_CHOICE_RE.search(cleaned)
    if not match:
        return None
    rest = f"{cleaned[: match.start()]} {cleaned[match.end() :]}"
    if re.search(r"\b(?:vs\.?|versus|against)\b", rest):
        return None
    parts = re.split(r"\s+or\s+", normalize_text(rest).strip(" ?,.!"))
    if len(parts) != 2:
        return None
    left, right = (part.strip(" ?,.!:;") for part in parts)
    if not left or not right:
        return None
    if detect_team_in_text(left) or detect_team_in_text(right):
        return None
    if any(re.search(r"\band\b|&|,|\bwith(?:out)?\b", side) for side in (left, right)):
        # "lebron and ad or curry": a side joining players is not one person.
        return None
    readings = [comparison_side_reading(side) for side in (left, right)]
    if not all(player or name for player, name in readings):
        return None
    players = [player for player, _ in readings if player]
    if not players or len(set(players)) != len(players):
        # "who's better lebron or the king" names one player twice.
        return None
    return left, right


def comparison_operand_phrases(text: str) -> tuple[str, str] | None:
    """Return the two sides of "compare A and B" or "who's better A or B"."""
    cleaned = strip_matchup_noise(text)
    compare_and = re.search(r"\bcompare\s+([a-z0-9 .&'\-]+?)\s+(?:and|with)\s+(.+)$", cleaned)
    if compare_and:
        second = re.sub(r"\s+(?:against|vs\.?|versus)\s+.*$", "", compare_and.group(2))
        return compare_and.group(1), second
    return player_choice_operands(cleaned)


_PLAYER_AS_OPPONENT_CONTEXT_RE = re.compile(
    r"\b(?:show|list|stats?|games?|game\s+log|logs?|box\s+score|finder|"
    r"summary|averages?|record|numbers?|performance|scoring)\b"
)


def _clean_comparison_player_phrase(phrase: str) -> str:
    cleaned = normalize_text(phrase)
    cleaned = re.sub(r"^(?:compare|comparing)\s+", "", cleaned)
    cleaned = re.sub(r"\bcomparison\b.*$", "", cleaned)
    return normalize_text(cleaned.strip(" ."))


def _resolve_comparison_player_phrase(phrase: str) -> str | None:
    cleaned = _clean_comparison_player_phrase(phrase)
    if not cleaned:
        return None
    if detect_team_in_text(cleaned):
        return None
    result = resolve_player_in_query(cleaned)
    if result.is_confident:
        return result.resolved
    return detect_player(cleaned)


def _is_exact_player_reference_phrase(phrase: str, player: str) -> bool:
    cleaned = normalize_text(phrase).strip(" .?!,;:")
    if not cleaned:
        return False
    if PLAYER_ALIASES.get(cleaned) == player:
        return True
    if cleaned == normalize_text(player).strip(" .?!,;:"):
        return True
    # Complete data-backed names may omit a uniquely identified generational
    # suffix. Partial name matches and ambiguous stems are not exact operands.
    ids = player_ids_for_name(cleaned)
    return len(ids) == 1 and ids == player_ids_for_name(player)


def detect_bare_player_vs_player_query(text: str) -> tuple[str | None, str | None]:
    """Detect exact ``PLAYER vs PLAYER`` fragments that need clarification.

    This intentionally requires each side of ``vs`` to be only a player
    reference. Qualified comparison phrasing such as ``Jokic vs Embiid recent
    form`` or explicit opponent-player phrasing such as ``LeBron stats vs KD``
    remains outside this boundary.
    """
    cleaned_text = normalize_text(text).strip(" .?!,;:")
    if detect_head_to_head(cleaned_text):
        return None, None

    vs_match = re.match(
        r"^([a-z0-9 .&'\-]+?)\s+(?:vs\.?|versus)\s+([a-z0-9 .&'\-]+?)$",
        cleaned_text,
    )
    if not vs_match:
        return None, None

    left_phrase = vs_match.group(1).strip()
    right_phrase = vs_match.group(2).strip()
    if _PLAYER_AS_OPPONENT_CONTEXT_RE.search(left_phrase) or _PLAYER_AS_OPPONENT_CONTEXT_RE.search(
        right_phrase
    ):
        return None, None
    if detect_team_in_text(left_phrase) or detect_team_in_text(right_phrase):
        return None, None

    player_a = _resolve_comparison_player_phrase(left_phrase)
    player_b = _resolve_comparison_player_phrase(right_phrase)
    if (
        player_a
        and player_b
        and player_a != player_b
        and _is_exact_player_reference_phrase(left_phrase, player_a)
        and _is_exact_player_reference_phrase(right_phrase, player_b)
    ):
        return player_a, player_b

    return None, None


def _extract_full_name_comparison(cleaned_text: str) -> tuple[str | None, str | None]:
    side_by_side = re.search(
        r"\b(?:put|show)\s+(.+?)\s+and\s+(.+?)\s+side[ -]by[ -]side\b",
        cleaned_text,
    )
    if side_by_side:
        player_a = _resolve_comparison_player_phrase(re.sub(r"'s$", "", side_by_side.group(1)))
        player_b = _resolve_comparison_player_phrase(side_by_side.group(2))
        if player_a and player_b and player_a != player_b:
            return player_a, player_b

    compare_and = re.search(
        # The second phrase runs to the end and may carry filters such as
        # "with 8+ rebounds"; the player resolver reads the name off its front.
        r"\bcompare\s+([a-z0-9 .&'\-]+?)\s+(?:and|with)\s+(.+)$",
        cleaned_text,
    )
    if compare_and:
        player_a = _resolve_comparison_player_phrase(compare_and.group(1))
        # "compare lebron and curry vs the celtics": the opponent is a filter.
        second = re.sub(r"\s+(?:against|vs\.?|versus)\s+.*$", "", compare_and.group(2))
        player_b = _resolve_comparison_player_phrase(second)
        if player_a and player_b and player_a != player_b:
            return player_a, player_b

    vs_match = re.search(
        r"^(?:compare\s+)?([a-z0-9 .&'\-]+?)\s+(?:vs\.?|versus)\s+([a-z0-9 .&'\-]+)$",
        cleaned_text,
    )
    if not vs_match:
        return None, None

    left_phrase = _clean_comparison_player_phrase(vs_match.group(1))
    if _PLAYER_AS_OPPONENT_CONTEXT_RE.search(left_phrase):
        return None, None

    player_a = _resolve_comparison_player_phrase(left_phrase)
    player_b = _resolve_comparison_player_phrase(vs_match.group(2))
    if player_a and player_b and player_a != player_b:
        return player_a, player_b

    return None, None


def _extract_question_form_player_comparison(
    cleaned_text: str,
) -> tuple[str | None, str | None]:
    compare_question = re.search(
        r"\bhow\s+(?:do|did)\s+([a-z0-9 .&'\-]+?)\s+and\s+"
        r"([a-z0-9 .&'\-]+?)\s+compare\b",
        cleaned_text,
    )
    if not compare_question:
        return None, None

    player_a = _resolve_comparison_player_phrase(compare_question.group(1))
    player_b = _resolve_comparison_player_phrase(compare_question.group(2))
    if player_a and player_b and player_a != player_b:
        return player_a, player_b

    return None, None


def extract_team_comparison(text: str) -> tuple[str | None, str | None]:
    original = strip_matchup_noise(text)
    cleaned_text = mask_player_owned_team_words(original)
    question = re.search(
        r"\bhow\s+(?:do|did)\s+(?:the\s+)?(.+?)\s+and\s+(?:the\s+)?(.+?)\s+compare\b",
        cleaned_text,
    )
    if question:
        team_a = TEAM_ALIASES.get(question.group(1))
        team_b = TEAM_ALIASES.get(question.group(2))
        if team_a and team_b and team_a != team_b:
            return team_a, team_b
    # "compare the Lakers and Warriors vs the Celtics": the joined pair is
    # the subject and the "vs" team their opponent.
    team_a, team_b = _extract_compare_and_teams(cleaned_text)
    if team_a and team_b:
        if not _COMPARE_LEAD_RE.search(cleaned_text) and _LEADING_PAIR_OTHER_INTENT_RE.search(
            cleaned_text
        ):
            # "Lakers and Celtics leading scorers", "... series history": the
            # pair is not asking for a side-by-side team summary.
            return None, None
        return team_a, team_b

    team_keys = sorted(TEAM_ALIASES.keys(), key=len, reverse=True)
    for alias_a in team_keys:
        stop = STOP_WORDS
        pattern = (
            rf"\b{re.escape(alias_a)}\b\s+(?:vs\.?|versus)\s+([a-z0-9 .&'\-]+?)"
            rf"(?=\s+(?:{stop})\b|$)"
        )
        m = re.search(pattern, cleaned_text)
        if not m:
            continue

        # In "PLAYER games for TEAM vs OPPONENT", TEAM is the person's
        # explicit playing-for filter, not a second comparison subject.
        prefix = original[: m.start()]
        if re.search(r"\bfor\s+(?:the\s+)?$", prefix) and detect_player(original):
            continue

        team_a = TEAM_ALIASES[alias_a]
        phrase_b = m.group(1).strip()
        team_b = detect_team_in_text(phrase_b)
        if team_b and team_b != team_a:
            return team_a, team_b

    return None, None


_COMPARE_LEAD_RE = re.compile(r"\bcompar(?:e|ing)\s+(?:the\s+)?")
_COMPARE_JOIN_RE = re.compile(r"\s+(?:and|with|to)\s+(?:the\s+)?")


_LEADING_TEAM_RE = re.compile(r"^\s*(?:the\s+)?")
_LEADING_AND_RE = re.compile(r"\s+and\s+(?:the\s+)?")
_LEADING_PAIR_OTHER_INTENT_RE = re.compile(
    r"\b(?:leading|leaders?|scorers?|players?|most|fewest|highest|lowest|"
    r"streaks?|stretch(?:es)?|roster|standings|history|finals|rank(?:ed|ings?)?|who)\b"
)


def _extract_compare_and_teams(text: str) -> tuple[str | None, str | None]:
    """Two teams joined by "and" that the question is about.

    "compare the Lakers and Celtics when scoring 120", and also a question
    that opens with the pair: "Lakers and Warriors last 10 games".
    """
    lead = _COMPARE_LEAD_RE.search(text)
    if lead:
        start, join = lead.end(), _COMPARE_JOIN_RE
    else:
        start, join = _LEADING_TEAM_RE.match(text).end(), _LEADING_AND_RE
    mentions = _non_overlapping_team_mentions(text)
    for (start_a, end_a, team_a), (start_b, _end_b, team_b) in zip(
        mentions, mentions[1:], strict=False
    ):
        if start_a != start or team_a == team_b:
            continue
        if join.fullmatch(text[end_a:start_b]):
            return team_a, team_b
    return None, None


_ADJACENT_TEAM_SEPARATOR_RE = re.compile(r"^[\s/&,+-]+$")
# "Lakers and Nuggets playoff history", "Heat vs. Knicks series history"
_PLAYOFF_PAIR_JOIN_RE = re.compile(r"\s+(?:and|vs\.?|versus)\s+(?:the\s+)?")


def _non_overlapping_team_mentions(text: str) -> list[tuple[int, int, str]]:
    """Return longest non-overlapping team mentions in text order."""
    mentions: list[tuple[int, int, str]] = []
    text = mask_player_owned_team_words(text)

    for alias, team in sorted(TEAM_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        for match in re.finditer(rf"\b{re.escape(alias)}\b", text):
            span = match.span()
            if any(not (span[1] <= start or span[0] >= end) for start, end, _ in mentions):
                continue
            mentions.append((span[0], span[1], team))

    return sorted(mentions, key=lambda item: item[0])


def extract_adjacent_playoff_team_comparison(text: str) -> tuple[str | None, str | None]:
    """Detect adjacent team-team phrasing in playoff series/history contexts.

    This intentionally does not generalize adjacency parsing to ordinary
    comparisons. It only promotes phrases like "Heat Knicks playoff history"
    or "Warriors Cavaliers Finals history" where a playoff series/history
    context is explicit and the two team mentions are directly adjacent.
    """
    cleaned_text = strip_matchup_noise(text)
    has_playoff_context = bool(
        re.search(r"\b(?:playoff|postseason)\s+(?:history|series|matchups?|record)\b", cleaned_text)
        or re.search(r"\bseries\s+(?:history|results)\b", cleaned_text)
        or re.search(
            r"\b(?:nba\s+finals?|the\s+finals|finals?|conference\s+finals?|conf\s+finals?)"
            r"\s+(?:history|series|matchups?|record)\b",
            cleaned_text,
        )
        # "Lakers and Celtics record in the 2010 finals", as "finals record" reads.
        or re.search(
            r"\brecord\s+in\s+(?:the\s+)?(?:(?:19|20)\d{2}\s+)?(?:nba\s+)?"
            r"(?:(?:eastern|western|east|west)\s+)?(?:conference\s+|conf\s+)?"
            r"(?:finals?|semifinals|semis|(?:first|second)\s+round)\b",
            cleaned_text,
        )
    )
    if not has_playoff_context:
        return None, None

    mentions = _non_overlapping_team_mentions(cleaned_text)
    for first, second in zip(mentions, mentions[1:]):
        _, first_end, team_a = first
        second_start, _, team_b = second
        if team_a == team_b:
            continue
        separator = cleaned_text[first_end:second_start]
        if _ADJACENT_TEAM_SEPARATOR_RE.fullmatch(separator) or _PLAYOFF_PAIR_JOIN_RE.fullmatch(
            separator
        ):
            return team_a, team_b

    return None, None


# ---------------------------------------------------------------------------
# Player-vs-player-as-opponent detection
# ---------------------------------------------------------------------------


def extract_player_vs_player_as_opponent(text: str) -> tuple[str | None, str | None]:
    """Detect 'PLAYER stats/... vs PLAYER' where the second player is an opponent filter.

    Unlike extract_player_comparison (which requires 'PLAYER vs PLAYER' adjacently),
    this catches patterns where words like 'stats', 'record', 'averages' appear between
    the first player and 'vs', indicating the user wants one player's stats filtered
    to games against the second player, not a head-to-head comparison.

    Returns (player_a, opponent_player) or (None, None) if no match.
    """
    cleaned_text = strip_matchup_noise(text)

    # Pattern: PLAYER [context words] vs/against PLAYER
    context_words = (
        r"(?:stats?|averages?|record|numbers?|performance|scoring|games?|season|this season|last)"  # noqa: E501
    )

    for alias_a, player_a in sorted(PLAYER_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        stop = STOP_WORDS
        pattern = (
            rf"\b{re.escape(alias_a)}\b\s+"
            rf"(?:[\w\s]*?{context_words}[\w\s]*?\s+)?"
            rf"(?:vs\.?|versus|against)\s+"
            rf"([a-z0-9 .&'\-]+?)"
            rf"(?=\s+(?:{stop})\b|$)"
        )
        m = re.search(pattern, cleaned_text)
        if not m:
            continue

        full_match = m.group(0)
        vs_pos = re.search(r"\b(?:vs\.?|versus|against)\b", full_match)
        if vs_pos:
            between = full_match[len(alias_a) : vs_pos.start()].strip()
            if between and re.search(context_words, between):
                phrase_b = m.group(1).strip()
                player_b = detect_player(phrase_b)
                if player_b and player_b != player_a:
                    return player_a, player_b

    return None, None


def detect_opponent_player(text: str) -> tuple[str | None, str]:
    """Detect 'vs/against PLAYER_NAME' where the opponent is a player, not a team.

    This runs after detect_opponent (team-level) fails. It catches cases like
    'Jokic stats vs Embiid' where the 'vs' target is a player name.

    Returns (opponent_player_name, cleaned_text) or (None, original_text).
    """
    cleaned_text = strip_matchup_noise(text)

    patterns = [
        rf"\bvs\.?\s+([a-z0-9 .&'\-]+?)(?=\s+(?:{STOP_WORDS})\b|$)",
        rf"\bversus\s+([a-z0-9 .&'\-]+?)(?=\s+(?:{STOP_WORDS})\b|$)",
        rf"\bagainst\s+([a-z0-9 .&'\-]+?)(?=\s+(?:{STOP_WORDS})\b|$)",
    ]

    for pattern in patterns:
        m = re.search(pattern, cleaned_text)
        if not m:
            continue
        phrase = m.group(1).strip()
        player = detect_player(phrase)
        if player:
            cleaned = (cleaned_text[: m.start()] + " " + cleaned_text[m.end() :]).strip()
            # Whitespace cleanup after string surgery.
            cleaned = normalize_text(cleaned)
            return player, cleaned

    return None, cleaned_text


# ---------------------------------------------------------------------------
# Without-player detection
# ---------------------------------------------------------------------------


def _phrase_names_multiple_players(phrase: str) -> bool:
    """True if a presence/absence phrase names two distinct players.

    ``detect_player`` falls back to a substring alias scan, which will match a
    single known name embedded anywhere in the phrase even when the phrase
    actually names two players (e.g. "both Bane and Franz"). Without this
    check, presence/absence detectors silently collapse a two-player request
    down to whichever one name happens to match first, instead of surfacing
    it as unresolved.
    """
    for sep in (" and ", " & "):
        if sep not in phrase:
            continue
        left, right = phrase.split(sep, 1)
        left_player = detect_player(left.strip(" ."))
        right_player = detect_player(right.strip(" ."))
        if left_player and right_player:
            # Distinct full fragments can fall back to the same indexed
            # surname. Keep the complete list for exact pair resolution.
            return True
        if bool(left_player) != bool(right_player):
            other = (right if left_player else left).strip()
            if (
                other
                and not _tail_is_read_scope(" " + other, 0)
                and (_bare_surname(other) or not re.search(r"\d", other))
            ):
                # An unresolved second name still belongs to the request.
                # Never consume "Tatum and Blorg" as just Tatum. Numeric
                # stat clauses retain their separate threshold handling.
                return True
    return False


def _joins_second_player(text: str, m: re.Match) -> bool:
    """'with LeBron and Davis': the name list goes on past the match."""
    if m.start() == 0 and re.match(
        r"\s*[,;]\s*(?:(?!(?:and|or|with|without)\b)[a-z][a-z.'\-]*\s+){1,6}"
        r"(?:games?|stats?|averages?|summary|record)\b",
        text[m.end() :],
    ):
        # A leading condition ends before the explicit primary question,
        # "without A and B, LeBron games ...". A third comma-listed name has
        # no such operation and must remain part of the requested condition.
        return False
    nxt = re.match(
        r"\s*(?:\band\b|&|[,;/])\s*([a-z][a-z.'\-]*)(?:\s+([a-z][a-z.'\-]*(?:\s+[a-z][a-z.'\-]*)*))?"
        # A name list ends the clause; "and maxey scores 30" is his own line.
        rf"(?=\s*$|\s*[?.!,;:]|\s+(?:{STOP_WORDS}|this|since|vs|versus|against|available"
        r")\b)",
        text[m.end() :],
    )
    if not nxt:
        return False
    two = " ".join(w for w in nxt.groups() if w)
    if detect_player(two) or _bare_surname(nxt.group(1)):
        return True
    # A name need not be in the index to remain part of a requested list.
    # Preserve understood setting/team tails such as "and at home".
    from nbatools.commands._parse_helpers import detect_stat

    return bool(
        nxt.group(1) not in _NON_PLAYER_SUBJECTS
        and not detect_team_in_text(two)
        and detect_stat(two) is None
        and not _tail_is_read_scope(" " + text[m.end() + nxt.start(1) :], 0)
    )


def _bare_surname(text: str) -> bool:
    from nbatools.commands._parse_helpers import detect_stat
    from nbatools.commands.entity_resolution import (
        _get_player_first_name_index,
        player_last_name_candidates,
    )

    word = text.strip(" .")
    return bool(
        re.fullmatch(r"[a-z][a-z'\-]+", word)
        and detect_stat(word) is None
        and (player_last_name_candidates(word) or _get_player_first_name_index().get(word))
    )


# "while LeBron was out" states exactly the same availability condition as
# "when LeBron was out". Reading only one of them dropped the clause and
# answered the unfiltered question.
_ABSENCE_CONJUNCTIONS = r"when|while"


# Initial periods belong to the person, unlike sentence punctuation. Keep this
# boundary shared by resolved/unresolved presence and absence name readers.
_PERSON_CLAUSE_PUNCTUATION = r"(?:[?!,;:]|(?<!\b[a-z])\.)"


def detect_without_player(
    text: str, *, resolve_name: Callable[[str], str | None] | None = None
) -> tuple[str | None, str]:
    """Detect absence patterns like 'without PLAYER', 'w/o PLAYER',
    'when PLAYER out', 'when PLAYER didn't play', 'no PLAYER',
    'sans PLAYER', 'minus PLAYER'.

    Returns (excluded_player_name, cleaned_text) or (None, original_text).
    Used for queries like 'Warriors record without Steph Curry'.
    """
    # Receives pre-normalized text from _build_parse_state; no per-detector
    # normalization needed.
    cleaned_text = text

    # Ordered most-specific first to avoid partial matches.
    absence_patterns = [
        # `without PLAYER` / `w/o PLAYER`
        rf"\b(?:without|w/o)\s+([\w .&'\-]+?)"
        rf"(?=\s+(?:{STOP_WORDS})\b|{_PERSON_CLAUSE_PUNCTUATION}|$)",
        # `when/while PLAYER didn't/doesn't play` / `... did/does not play`
        rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)"
        r"\s+(?:didn'?t|did\s+not|doesn'?t|does\s+not)\s+play\b",
        # `when/while/and PLAYER sits`: "Lakers record when Luka sits"
        # read no absence and answered with the whole record.
        r"\b(?:when|while|and)\s+((?:(?!\b(?:and|when|while)\b)[\w .&'\-])+?)"
        r"\s+(?:sits?|sat)(?:\s+out)?\b",
        # `when/while PLAYER is/was out`
        rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)\s+(?:is|was|were|are)\s+out\b",
        # `when/while PLAYER out` (no copula)
        rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)\s+out\b",
        # `record PLAYER out`
        r"\brecord\s+([\w .&'\-]+?)\s+out\b",
        # `no PLAYER` / `sans PLAYER` / `minus PLAYER`
        rf"\b(?:no|sans|minus)\s+([\w .&'\-]+?)(?=\s+(?:{STOP_WORDS})\b|$)",
    ]

    for pattern in absence_patterns:
        m = re.search(pattern, cleaned_text)
        if m:
            phrase = m.group(1).strip()
            if re.search(r"\b(?:didn'?t|doesn'?t|did\s+not|does\s+not)\b", phrase):
                continue
            if _phrase_names_multiple_players(phrase) or _joins_second_player(cleaned_text, m):
                continue
            player = (resolve_name or detect_player)(phrase)
            if player:
                cleaned = (cleaned_text[: m.start()] + " " + cleaned_text[m.end() :]).strip()
                # Whitespace cleanup after string surgery.
                cleaned = normalize_text(cleaned)
                return player, cleaned

    return None, cleaned_text


# "35 minutes", "at least 35 minutes", "30 minutes or less", "35+ mins": a
# minutes condition, not a word that can follow bare presence.
_MINUTES_BOUND_TAIL = (
    # Any operator words ("at least", "no fewer than", "a max of") before the
    # number; the threshold reader decides which bound they state.
    r"\s+(?:[a-z]+\s+){0,3}"
    r"\d+(?:\.\d+)?\+?(?:\s+or\s+(?:more|fewer|less))?\s*"
    r"(?:minutes?|mins?)\b"
)


# Shared participation predicate vocabulary. Consumers may identify its owner
# without interpreting health/status as participation or executing a cohort.
_PARTICIPATION_PREDICATE = (
    r"(?:plays?|played|playing|sits?|sat|rests?|rested|(?:is|was)\s+resting"
    r"|(?:is|was)\s+out|out|(?:does|did)(?:n'?t|\s+not)\s+play)"
)

# "and Luka sits", "while Davis is out": another player's availability clause.
_AVAILABILITY_CLAUSE = re.compile(
    r"(?:\b(?:with|and|while|when|but)\b|[,;])\s*"
    r"((?:(?!\b(?:and|while|when|but)\b)[\w .'\-])+?)" + r"\s+" + _PARTICIPATION_PREDICATE + r"\b"
)

# "plays and scores 30", "played and had 10 assists": the player's own stat
# condition, not bare presence. Only singular or past verbs: "and score 120
# points" / "and record 30 assists" have the team as subject.
_OWN_STAT_CLAUSE = (
    r"\s+and\s+(?:(?:he|she)\s+)?(?:scores|scored|scoring|grabs|grabbed|dishes|dished|has|had"
    r"|records|recorded|puts\s+up|makes|made|hits)\b"
)
# "plays at home and scores 30": a short setting between "plays" and the clause.
_PRESENCE_SETTING = r"(?:\s+(?:at\s+home|on\s+the\s+road|away|in\s+the\s+playoffs))?"
# At or above these (near the NBA single-game records) a count can only be
# the team's total: "and scores 120 points", "and makes 15 threes".
_PLAYER_STAT_CEILING = (
    (r"points?|pts", 100),
    (r"rebounds?|boards?|rebs", 56),
    (r"assists?|dimes", 31),
    (r"threes?|3s|3pm|three[- ]pointers?", 15),
    (r"steals?", 12),
    (r"blocks?", 16),
)


def _states_own_stat(tail: str) -> bool:
    m = re.match(_PRESENCE_SETTING + _OWN_STAT_CLAUSE, tail)
    if m is None:
        return False
    if re.search(r"\band\s+(?:he|she)\s+", m.group(0)):
        # An explicit player pronoun keeps ownership even above team-like
        # numerical ceilings; it cannot become a team-total predicate.
        return True
    clause = re.split(r"\b(?:and|while|when|but)\b", tail[m.end() :], maxsplit=1)[0]
    if re.search(r"\b(?:as\s+a\s+team|team|teams|combined)\b", clause):
        return False
    for stat, ceiling in _PLAYER_STAT_CEILING:
        count = re.search(rf"(\d+)\+?\s+(?:or\s+more\s+)?(?:made\s+)?(?:{stat})\b", clause)
        if count and int(count.group(1)) >= ceiling:
            return False
    return True


def _states_player_condition(tail: str) -> bool:
    return bool(re.match(_MINUTES_BOUND_TAIL, tail) or _states_own_stat(tail))


def names_other_player_availability(
    text: str,
    player: str | None,
    read: tuple[str | None, ...] = (),
    also: tuple[str | None, ...] = (),
) -> bool:
    """True when ``text`` states availability for a player other than ``player``.

    A pronoun or a team ("and he plays well", "and the Lakers play at home")
    is not another player, nor is one named in ``read`` (the with/without
    player the route already applies); a player in ``also`` (the opponent
    player) is not a third player beside that absence. Any other subject
    counts, including a name the resolver can't match ("and Davis sits"): dropping that clause would
    answer about the first player alone.
    """
    own_words = set(player.lower().split()) if player else set()
    applied = {name.upper() for name in read if name}
    for m in _AVAILABILITY_CLAUSE.finditer(text):
        subject = re.sub(r"^(?:the|his|their)\s+", "", m.group(1).strip())
        if not subject or subject in _NON_PLAYER_SUBJECTS or subject in TEAM_ALIASES:
            continue
        # An already-read full condition name takes precedence over a different
        # indexed player sharing its surname (including source-only inactives).
        from nbatools.commands._player_identity import player_name_key

        other = next(
            (n for n in read if n and player_name_key(n) == player_name_key(subject)), None
        )
        other = other or detect_player(subject)
        if other is None:
            # "when Davis sits", read as the teammate Anthony Davis.
            other = next(
                (n for n in read if n and set(subject.split()) <= set(n.lower().split())), None
            )
        if other is None and set(subject.split()) <= own_words:
            continue
        if (
            other is not None
            and other.upper() in applied
            and _lone_absence(text, m, subject, player, other, also)
        ):
            # "when LeBron didn't play": already read as with/without_player.
            continue
        if other is None or player is None or other.upper() != player.upper():
            return True
    return False


# A clause joined after the absence that states someone else's availability.
_CLAUSE_JOIN = re.compile(
    r"\s*(?:[,;/&+\-]|\b(?:and|or|but|plus|then|as|so|also|alongside|nor|with)\b)"
)
_AVAILABILITY_WORD = re.compile(
    r"\b(?:plays?|playing|played|sits?|sitting|sat|out|rests?|resting|rested|misses|missed"
    r"|healthy|injured|available|does|doesn't|did|didn't|too|likewise|either)\b"
)


def _lone_absence(
    text: str,
    m: re.Match,
    subject: str,
    player: str | None,
    applied: str,
    also: tuple[str | None, ...] = (),
) -> bool:
    """True when clause ``m`` is the question's only availability statement:
    the applied player is not named again, and no third player (anyone but
    ``player`` and ``applied``) appears anywhere outside it. A team, a
    pronoun or another filter joined after it ("and the Sixers win", ", at
    home") is not a second player."""
    if text[m.start() :].split(maxsplit=1)[0] == "and":
        return False
    if re.search(r"\b(?:or|both|and|nor|plus|alongside|as\s+well)\b|[,&/+;]", subject):
        return False
    join = _CLAUSE_JOIN.match(text[m.end() :])
    if join and _joins_other_availability(text[m.end() + join.end() :], player):
        # "when Embiid sits, Harris plays": a name the resolver can't match.
        return False
    rest = text[: m.start()] + " " + text[m.end() :]
    for word in (player or "").lower().split():
        rest = re.sub(rf"\b{re.escape(word)}\b", " ", rest)
    named = {w for w in applied.lower().split() if len(w) > 2} | set(subject.split())
    if any(re.search(rf"\b{re.escape(w)}\b", rest) for w in named):
        # "when Joel Embiid sits and Joel scores 30".
        return False
    known = {name.upper() for name in (applied, player, *also) if name}
    pieces = re.split(
        r"\b(?:and|or|but|plus|then|as|so|also|alongside|nor|when|while|with|without|if)\b|[,;/&+]",
        rest,
    )
    for piece in pieces:
        other = detect_player(piece.strip()) if piece.strip() else None
        if other is not None and other.upper() not in known:
            # "when Embiid sits or George sits", "when Klay sits; Draymond sits".
            return False
    return True


def _joins_other_availability(tail: str, player: str | None) -> bool:
    """True when the clause joined after the absence states availability for
    someone other than the asked-about player: "Harris plays", not "he plays
    35 minutes", "Maxey plays 35 minutes" or "the Sixers win"."""
    if not _AVAILABILITY_WORD.search(tail):
        return False
    words = re.sub(r"^\s*(?:the|his|their)\s+", "", tail.strip()).split()
    if not words:
        return False
    first = words[0]
    if first in _NON_PLAYER_SUBJECTS or first in TEAM_ALIASES:
        return False
    if player and first in player.lower().split():
        return False
    resolved = detect_player(first)
    return not (resolved and player and resolved.upper() == player.upper())


_NON_PLAYER_SUBJECTS = {
    "he",
    "she",
    "they",
    "we",
    "it",
    "team",
    "teams",
    "squad",
    "game",
    "defense",
    "offense",
    "bench",
    "la",
    "los angeles",
}


def presence_states_player_condition(text: str) -> bool:
    """True when "when PLAYER plays" is followed by that player's own condition.

    "when LeBron plays and scores 30" / "plays 35 minutes": when this clause
    stays a presence filter (another player's clause follows), the team route
    would check the condition against team rows and must refuse instead.
    """
    return any(
        _states_player_condition(text[m.end() :])
        for m in re.finditer(r"\s(?:plays?|played|playing)\b", text)
    )


def _unclaimed_availability_stat_owner(
    text, condition_span, primary_player=None, *, team_stat_consumer=False
):
    """Read residual owners before any coordinate-changing scope cleanup.

    Consume the original availability span first. Only then expand shorthand,
    claim exact team subjects, and inspect every remaining numeric owner. A team
    word inside an actor's name does not establish a team subject.
    """
    from nbatools.commands._player_game_context import (
        _BOUND,
        _TEAM_STAT_VERB,
        _subject_team,
        team_subject_stat_conditions,
    )

    start, end = condition_span
    residual = text[:start] + " " * (end - start) + text[end:]
    residual = re.sub(r"(?<=[a-z])(?=\d)", " ", residual)
    for owner in team_subject_stat_conditions(residual):
        residual = (
            residual[: owner["start"]]
            + " " * (owner["end"] - owner["start"])
            + residual[owner["end"] :]
        )

    def claimed_primary(subject):
        return bool(primary_player and _is_exact_player_reference_phrase(subject, primary_player))

    for clause in re.split(r"\b(?:and|but|when|where|while|if|whenever)\b|[,;]", residual):
        clause = " " + clause.strip()
        # An inherited gerund can explicitly name the team after its bound:
        # "playing, scoring 80 points as a team". Claim only that exact
        # predicate, leaving any following named actor/extra bound to inspect.
        gerund = re.match(r"\s+scoring\s+", clause)
        bound = _BOUND.match(clause, gerund.end()) if gerund else None
        team_suffix = re.match(r"\s+as\s+a\s+team\b", clause[bound.end() :]) if bound else None
        if team_stat_consumer and bound and bound.group("stat") and team_suffix:
            end = bound.end() + team_suffix.end()
            clause = " " * end + clause[end:]
        for verb in _TEAM_STAT_VERB.finditer(clause):
            subject = clause[: verb.start()].strip()
            if _BOUND.match(clause, verb.end()) and subject and not claimed_primary(subject):
                return True
        # Gerunds and attached MIN/count bounds use the existing owner reader.
        # Empty inherited team subjects remain available to the team consumer.
        boundaries = list(re.finditer(r"\S+\s+", clause))
        has_stat_verb = bool(_TEAM_STAT_VERB.search(clause)) or any(
            _states_player_condition(" and he " + clause[b.end() :]) for b in boundaries
        )
        for boundary in boundaries:
            tail = clause[boundary.end() :]
            subject = clause[: boundary.end()].strip()
            if (
                not has_stat_verb
                and _STAT_COUNT_PHRASE.match(tail.lstrip())
                and not _subject_team(subject, tuple(set(TEAM_ALIASES.values())))
                and not claimed_primary(subject)
            ):
                return True
            if (
                re.search(r"\d", tail)
                and _states_player_condition(" and he " + tail)
                and not claimed_primary(clause[: boundary.end()].strip())
            ):
                return True
    return False


def presence_names_player_condition(
    text: str,
    player: str,
    *,
    absence_span: tuple[int, int] | None = None,
    condition_span: tuple[int, int] | None = None,
    primary_player: str | None = None,
    team_stat_consumer: bool = False,
) -> bool:
    """A named teammate owns an immediately attached numerical predicate."""
    from nbatools.commands._date_utils import strip_explicit_calendar_date_clauses

    if condition_span:
        if _unclaimed_availability_stat_owner(
            text, condition_span, primary_player, team_stat_consumer=team_stat_consumer
        ):
            return True
        # A resolved conjunction preserves each actor's exact clause boundary,
        # including PLAYING/OUT. Check its tail before masking either actor.
        tail = strip_explicit_calendar_date_clauses(text[condition_span[1] :])
        tail = re.sub(r"^\s*[,;:]\s*", " ", tail)
        tail = re.sub(r"(?<=[a-z])(?=\d)", " ", tail)
        if _states_player_condition(tail) or _states_player_condition(" and " + tail.lstrip()):
            return True
        if _STAT_COUNT_PHRASE.match(tail.lstrip()) and _states_own_stat(
            " and scores " + tail.lstrip()
        ):
            return True
    if absence_span:
        # The consumed scalar's actor is already resolved, including shorthand
        # or source-only names. Keep attached MIN/stat ownership while excluding
        # calendar numbers; masking the actor itself loses real conditions.
        tail = strip_explicit_calendar_date_clauses(text[absence_span[1] :])
        owned = re.match(_PRESENCE_SETTING + _OWN_STAT_CLAUSE, tail) or re.match(
            _OWN_STAT_CLAUSE, " and " + tail.lstrip()
        )
        if _states_player_condition(tail) or (
            owned
            and re.search(r"\d", re.split(r"\b(?:when|while|against|versus|vs|in)\b", tail)[0])
        ):
            return True
    text = strip_explicit_calendar_date_clauses(text)
    from nbatools.commands._player_game_context import team_subject_stat_conditions

    team_subjects = team_subject_stat_conditions(text) if condition_span else []
    for match in re.finditer(
        r"\b(?:with|without)\s+([\w .&'\-]+?)"
        r"(?=\s+(?:scores?|scored|scoring|grabs?|grabbed|dishes?|dished|"
        r"has|had|records?|recorded|makes?|made|hits|plays?|played|playing)\b)",
        text,
    ):
        if any(match.start(1) <= owner["start"] < match.end() for owner in team_subjects):
            # A loose name fallback must not cross a new explicit team subject
            # after a resolved availability clause and its temporal scope.
            continue
        named = detect_player(match.group(1).strip())
        if (named and named.upper() == player.upper()) or (
            not detect_team_in_text(match.group(1))
            and player.lower().startswith(match.group(1).strip().lower() + " ")
        ):
            tail = text[match.end() :]
            clause = re.split(
                r"\b(?:and|when|while|against|versus|vs|in)\b|[,;]", tail, maxsplit=1
            )[0]
            after_presence = re.sub(r"^\s+(?:plays?|played|playing)\b", "", tail)
            if re.search(r"\d", clause) or (
                after_presence != tail and _states_player_condition(after_presence)
            ):
                return True
    return False


def detect_with_player(
    text: str, *, resolve_name: Callable[[str], str | None] | None = None
) -> tuple[str | None, str]:
    """Detect whole-game presence patterns like ``with PLAYER`` / ``w/ PLAYER``.

    This is intentionally separate from on/off-court parsing. Callers should
    skip this detector for phrases like ``with Jokic on the floor``.
    """
    cleaned_text = text
    with_player_pattern = (
        rf"\b(?:with|w/)\s+([\w .&'\-]+?)"
        rf"(?=\s+(?:available|without|w/o|{STOP_WORDS})\b|{_PERSON_CLAUSE_PUNCTUATION}|$)"
    )
    presence_patterns = [
        with_player_pattern,
        rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)\s+(?:plays?|played)\b",
    ]

    for index, pattern in enumerate(presence_patterns):
        for m in re.finditer(pattern, cleaned_text):
            phrase = m.group(1).strip()
            if re.search(r"\b(?:didn'?t|doesn'?t|did\s+not|does\s+not)\b", phrase):
                continue
            if _phrase_names_multiple_players(phrase) or _joins_second_player(cleaned_text, m):
                continue
            player = (resolve_name or detect_player)(phrase)
            tail = cleaned_text[m.end() :]
            if (
                player
                and index == 1
                and _states_player_condition(tail)
                and not names_other_player_availability(tail, player)
            ):
                # "when PLAYER plays 35 minutes" / "plays and scores 30" state a
                # condition on that player. Read as presence the bound was
                # dropped (or checked against team rows) and the team's whole
                # record came back. With another player's clause after it the
                # player route would drop that clause, so it stays presence and
                # the team route refuses.
                continue
            if player:
                cleaned = (cleaned_text[: m.start()] + " " + cleaned_text[m.end() :]).strip()
                cleaned = normalize_text(cleaned)
                return player, cleaned

    return None, cleaned_text


_STAT_COUNT_QUALIFIER = (
    rf"(?:{STAT_EQUALITY_OPERATOR}\s*|at\s+(?:least|most)\s+|(?:no(?:t)?\s+)?(?:over|above|under|below)\s+"
    r"|(?:no(?:t)?\s+)?(?:more|fewer|less|greater)\s+than\s+)?"
)
# Only nouns the threshold reader turns into a stat; "3-pointers", "rebs" or
# "minutes" would skip the refusal and then apply no filter.
_STAT_COUNT_NOUN = (
    r"(?:made\s+)?(?:points?|pts|rebounds?|boards?|assists?|dimes"
    r"|threes?|3s|3pm|three[- ]pointers?|steals?|blocks?|turnovers?|fouls?)"
)
_STAT_COUNT_CLAUSE = (
    rf"{_STAT_COUNT_QUALIFIER}\d+\+?(?:\s+or\s+(?:more|fewer|less))?\s+"
    # "with 15 opponent turnovers": the opponent's count, still not a teammate;
    # "with 230 combined points": the game's two-team total.
    rf"(?:opponents?(?:'s?|s')?\s+|combined\s+)?{_STAT_COUNT_NOUN}"
    r"(?:\s+or\s+(?:more|fewer|less|better))?(?:\s+(?:allowed|given\s+up))?"
)
# "120 points", "15+ threes and 30 assists": every clause is a count of a
# box-score stat. "1 day of rest", "2 players scoring 30" and "23" are not.
_STAT_COUNT_PHRASE = re.compile(
    rf"{_STAT_COUNT_CLAUSE}(?:\s*(?:,|and|,\s*and)\s+{_STAT_COUNT_CLAUSE})*(?![\w-])"
)


def _stat_count_phrase(text: str, pos: int) -> re.Match | None:
    """Consume a count list with explicit team owners using the shared reader.

    Keep the existing unread-tail checks: recognizing a count cannot hide a
    trailing name, unknown unit or another unexecuted predicate.
    """
    from nbatools.commands._player_game_context import (
        _TEAM_NOUN_BOUND,
        _TEAM_NOUN_EQUALITY,
        team_noun_stat_conditions,
    )

    last = None
    while True:
        ordinary = _STAT_COUNT_PHRASE.match(text, pos)
        owned = _TEAM_NOUN_BOUND.match(text, pos) or _TEAM_NOUN_EQUALITY.match(text, pos)
        if owned and not team_noun_stat_conditions(owned.group(0)):
            owned = None
        reverse = re.compile(
            rf"(?:opponents?(?:'s?|s')?\s+)?{_STAT_COUNT_NOUN}\s*"
            rf"{STAT_EQUALITY_OPERATOR}\s*\d+(?:\.\d+)?(?![\d.])"
        ).match(text, pos)
        matches = [m for m in (ordinary, owned, reverse) if m]
        if not matches:
            return last
        last = max(matches, key=lambda m: m.end())
        join = re.match(r"\s*(?:,\s*(?:and\s+)?|and\s+)", text[last.end() :])
        if not join:
            return last
        pos = last.end() + join.end()


_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october"
    r"|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)
_SEASON = r"(?:(?:19|20)\d{2}(?:-\d{2}(?:\d{2})?)?)"
# Scope the parser applies after a stat-count bound. The whole tail must be
# made of these, so nothing after the bound ("in games where Davis sits",
# "before the all-star break", ", 2 days rest") is silently dropped.
_READ_SCOPE_UNIT = (
    r"(?:(?:in|during|for)\s+(?:the\s+)?)?"
    + _SEASON
    + r"(?:\s+(?:and|vs\.?|versus)\s+"
    + _SEASON
    + r")*"
    + r"(?:\s+(?:season|regular\s+season))?"
    r"|by\s+season"
    r"|(?:this|last)\s+(?:season|year)"
    r"|since\s+(?:" + _SEASON + r"|" + _MONTH + r"(?:\s+" + _SEASON + r")?)"
    r"|(?:in\s+)?" + _MONTH + r"(?:\s+" + _SEASON + r")?"
    r"|(?:vs\.?|versus|against)\s+(?:teams\s+(?:over|under|above|below)\s+\.500"
    r"|(?:good|bad|winning|losing)\s+teams"
    r"|(?:the\s+)?(?P<opp>[a-z]+))"
    r"|at\s+home|on\s+the\s+road|home|road|away"
    r"|(?:in\s+the\s+)?(?:playoffs|postseason|regular\s+season)"
    r"|in\s+(?:a\s+)?(?:win|loss|wins|losses)"
    r"|(?:in|within|among|of)\s+(?:(?:the|their|his|its)\s+)?last\s+(?:\d+\s+)?(?:(?:qualifying|original)\s+)?(?:games?|meetings?|matchups?)"
    r"|after\s+the\s+all[- ]star\s+break"
    r"|if\s+(?P<plr>[a-z][\w.'\-]*(?:\s+[a-z][\w.'\-]*)?)\s+plays?"
)
_READ_SCOPE_STEP = re.compile(rf"\s+(?:{_READ_SCOPE_UNIT})(?![\w.-])")
_READ_TAIL_END = re.compile(r"\s*[?.!]?\s*$")
_CONFERENCE_OPPONENTS = {"east", "west", "eastern conference", "western conference"}


def _opponent_quality_end(text: str, pos: int) -> int | None:
    # _parse_helpers imports this module, so load it lazily.
    from nbatools.commands._parse_helpers import opponent_quality_span_end

    return opponent_quality_span_end(text, pos)


def _tail_is_read_scope(text: str, pos: int) -> bool:
    """Whether everything from ``pos`` on is scope the parser applies.

    Opponents must resolve to a team or conference and "if X plays" to a
    player, so "vs playoff teams" or "if anyone plays" is never dropped.
    """
    while not _READ_TAIL_END.match(text, pos):
        gap = re.compile(r"\s+").match(text, pos)
        quality_end = _opponent_quality_end(text, gap.end()) if gap else None
        if quality_end is not None:
            # "vs playoff teams", "against top-10 defenses": glossary terms
            # the opponent-quality filter applies.
            pos = quality_end
            continue
        step = _READ_SCOPE_STEP.match(text, pos)
        if not step:
            return False
        pos = step.end()
        if step.group("opp") is not None:
            # The longest run of up to three words that names a team or
            # conference: "the boston celtics", "golden state", "the east".
            words = re.match(r"[a-z]+(?:\s+[a-z]+){0,2}", text[step.start("opp") :])
            names = words.group(0).split() if words else []
            for n in range(len(names), 0, -1):
                name = " ".join(names[:n])
                if name in TEAM_ALIASES or name in _CONFERENCE_OPPONENTS:
                    pos = step.start("opp") + len(name)
                    break
            else:
                return False
        if step.group("plr") is not None and not detect_player(step.group("plr")):
            return False
    return True


_CONDITIONAL_CLAUSE = re.compile(r"\b(?:when|if|while|whenever)\b")


def _names_conditional_player(text: str) -> bool:
    cond = _CONDITIONAL_CLAUSE.search(text)
    return bool(cond and detect_player(text[cond.end() :]))


_PEOPLE_WORDS = re.compile(
    r"\b(?:teammates?|guards?|forwards?|centers?|bench|players?|starters?|lineups?|"
    r"coach(?:es)?|rookies?|scorers?|shooters?|defenders?|roster|duo|trio|big\s+men)\b"
)


def _superlative_names_a_stat(phrase: str, text: str) -> bool:
    """ "the best record", "the most turnovers": a stat, not a person or group."""
    sup = r"(?:the\s+)?(?:most|fewest|least|highest|lowest|best|worst)"
    rest = re.sub(rf"^{sup}\b\s*", "", phrase).strip()
    if not rest:
        # The phrase stopped at a word the player pattern drops ("record").
        m = re.search(
            rf"\bwith\s+{sup}\s+(.+?)(?=\s+(?:in|this|since|over|from|during|of|for|with|"
            r"without|by|vs|against)\b|[,?.]|$)",
            text,
        )
        rest = m.group(1).strip() if m else ""
    if not rest or _PEOPLE_WORDS.search(rest):
        return False
    if re.search(r"\b(?:home|road|away)\b", rest):
        # No home/road season board yet: keep the refusal.
        return False
    if re.fullmatch(r"(?:(?:regular[\s-]season|playoff)\s+)?(?:record|wins|losses)", rest):
        return True
    from nbatools.commands._parse_helpers import detect_stat

    return detect_stat(rest) is not None


_NEGATED_BOUND = r"(?:(?:more|fewer|less|greater)\s+than|over|above|under|below)\s+\d"

# "last 10 games with stats", "with the box scores": a request to show the
# numbers, which every game list already does. It names no teammate.
_DISPLAY_ONLY_WITH = re.compile(
    r"(?:(?:the|his|her|their|its|all|all\s+the|full|complete|every)\s+)*"
    r"(?:(?:full|complete|basic|detailed|game|player)\s+)?"
    r"(?:stats?|statistics|stat\s*lines?|box\s*scores?|numbers|details)"
)


def detect_unresolved_availability_player(
    text: str, *, mode: str, resolve_name: Callable[[str], str | None] | None = None
) -> str | None:
    """Return a raw availability name fragment that was requested but unresolved."""
    if mode == "without":
        patterns = [
            rf"\b(?:without|w/o)\s+([\w .&'\-]+?)"
            rf"(?=\s+(?:{STOP_WORDS})\b|{_PERSON_CLAUSE_PUNCTUATION}|$)",
            rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)"
            r"\s+(?:didn'?t|did\s+not|doesn'?t|does\s+not)\s+play\b",
            rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)\s+(?:is|was|were|are)\s+out\b",
            rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)\s+out\b",
            r"\brecord\s+([\w .&'\-]+?)\s+out\b",
            # "when Davis sits"; not "when they sit atop the standings".
            r"\b(?:when|while|and)\s+(?!(?:they|he|she|we|it|the)\b)"
            r"((?:(?!\b(?:and|when|while)\b)[\w .&'\-])+?)"
            r"\s+(?:sits?|sat)(?:\s+out)?\b"
            r"(?!\s+(?:atop|at|in|on|near|behind|ahead)\b)",
            # "no more than 10 turnovers" is a bound, not a missing player.
            rf"\b(?:no|sans|minus)\s+(?!{_NEGATED_BOUND})([\w .&'\-]+?)"
            rf"(?=\s+(?:{STOP_WORDS})\b|$)",
        ]
    elif mode == "with":
        with_player_pattern = (
            rf"\b(?:with|w/)\s+([\w .&'\-]+?)"
            rf"(?=\s+(?:available|without|w/o|{STOP_WORDS})\b|{_PERSON_CLAUSE_PUNCTUATION}|$)"
        )
        patterns = [
            with_player_pattern,
            rf"\b(?:{_ABSENCE_CONJUNCTIONS})\s+([\w .&'\-]+?)\s+(?:plays?|played)\b",
        ]
    else:
        raise ValueError(f"Unsupported availability mode: {mode}")

    for pattern in patterns:
        for m in re.finditer(pattern, text):
            phrase = m.group(1).strip()
            if mode == "with" and _DISPLAY_ONLY_WITH.fullmatch(phrase):
                continue
            if (
                mode == "with"
                and re.search(r"\b(?:what|which)\s+record\b", text[: m.start()])
                and re.search(r"\b(?:finish(?:ed)?|end(?:ed)?)\s*$", text[: m.start()])
                and _tail_is_read_scope(text, m.start(1) - 1)
            ):
                # In "what record did X finish with in 2007-08", "with"
                # refers back to the requested record. Only an entirely understood
                # scope tail may follow; a person or unknown clause still blocks.
                continue
            if mode == "with" and re.search(
                r"\b(?:didn'?t|doesn'?t|did\s+not|does\s+not)\b", phrase
            ):
                continue
            stat_bound = _stat_count_phrase(text, m.start(1)) if mode == "with" else None
            if (
                stat_bound
                and m.end(1) <= stat_bound.end()
                and re.search(r"\b(?:with|w/)\s+", text[m.end() :])
            ):
                # Another explicit WITH follows this consumed stat clause.
                # Inspect its name rather than returning the stat as unresolved.
                continue
            if (
                stat_bound
                # Only scope the parser already reads may follow the bound, so
                # nothing ("and 2 days rest", "from Davis") is silently dropped.
                and _tail_is_read_scope(text, stat_bound.end())
                and not detect_player(text[stat_bound.end() :])
                and not _names_conditional_player(text)
            ):
                # "record in games with 120 points": a stat bound, not a teammate.
                # A player named later ("... with 15 threes and LeBron") or in a
                # "when LeBron scores 30" clause still needs the availability
                # reading, which this path cannot combine with the team bound.
                continue
            if (
                mode == "with"
                and re.match(
                    r"(?:the\s+)?(?:most|fewest|least|highest|lowest|best|worst)\b", phrase
                )
                and (
                    re.search(
                        r"\bseasons?\b.*\bwith\s+the\s+(?:most|fewest)\s+(?:wins|losses)\b", text
                    )
                    or (
                        re.search(
                            r"\bseasons?\s+with\s+the\s+(?:most|fewest|least|highest|lowest|best|worst)\b",
                            text,
                        )
                        and _superlative_names_a_stat(phrase, text)
                    )
                )
            ):
                # "season with the most wins / best record" ranks seasons, it
                # names no player.
                continue
            if phrase and _joins_second_player(text, m):
                return text[m.start(1) :].strip()
            if phrase and _phrase_names_multiple_players(phrase):
                return phrase
            if phrase and not (resolve_name or detect_player)(phrase):
                return phrase
    return None


_COMPARISON_TRAILING_CONTEXT = (
    rf"(?:{STOP_WORDS}|since|before|after|when|where|who|what|which|how|why"
    r"|this|current|season|year|regular|career|all"
    # Stat / metric words that follow the second player in a stat comparison
    # ("curry vs dame 3 point shooting") and must not be read as a name typo.
    r"|\d|points?|pts|rebounds?|reb|rebs|assists?|ast|asts|scoring|shooting"
    r"|threes?|3pt|blocks?|steals?|turnovers?|efficiency|better|head"
    # Opponent filters after the pair: "lebron vs curry against winning teams".
    r"|against|vs\.?|versus)"
)
_VS_COMPARISON_PHRASE_RE = re.compile(
    r"(?:vs\.?|versus)\s+([a-z0-9 .&'\-]+?)"
    rf"(?=\s+{_COMPARISON_TRAILING_CONTEXT}\b|$)"
)
_SPLIT_VS_CONTEXT_RE = re.compile(
    r"\b(?:home|away|road|wins?|losses?)\s+(?:vs\.?|versus)\s+"
    r"(?:home|away|road|wins?|losses?)\b"
)
_ON_OFF_VS_CONTEXT_RE = re.compile(
    r"\b(?:on\s+(?:the\s+)?floor|on\s+court|off\s+(?:the\s+)?floor|off\s+court)\b"
)
# Request verbs belong to the summary command, not to the candidate identity.
# Strip only this anchored grammar; retain the complete remaining name so typo
# protection cannot fall back to a recognized surname or nickname.
_SUMMARY_COMMAND_PREFIX_RE = re.compile(
    r"^(?:please\s+)?(?:(?:show|give|tell)(?:\s+me)?\s+|average\s+|break(?:\s+down)?\s+"
    # "what did LeBron average in 2019-20": the question words are not a name.
    r"|(?:what|how\s+much)\s+(?:did|does|do|is|was|has|have)\s+)"
)
_SUMMARY_TYPO_PREFIX_RE = re.compile(r"^([a-z][a-z .&'\-]+?)\s+(?:averages?|average|stats?|stat)\b")
_SUMMARY_TYPO_BLOCKED_NAME_WORDS = frozenset(
    {
        "clutch",
        "game",
        "log",
        "logs",
        "recent",
        "form",
        "playoff",
        "playoffs",
        "postseason",
        "career",
        "season",
        "home",
        "away",
        "road",
        "last",
        "past",
        "on",
        "off",
        "court",
        "floor",
        # Playoff rounds: "LeBron Finals stats" names a round, not a typo.
        "finals",
        "conference",
        "semifinals",
        "semis",
        "round",
        "first-round",
        "second-round",
        "third-round",
    }
)


def detect_unresolved_player_typo_comparison(text: str) -> str | None:
    """Return typoed opponent phrase from player-vs-player comparison wording."""
    cleaned = strip_matchup_noise(text)
    if _SPLIT_VS_CONTEXT_RE.search(cleaned) or _ON_OFF_VS_CONTEXT_RE.search(cleaned):
        return None
    if _PLAYER_AS_OPPONENT_CONTEXT_RE.search(cleaned):
        return None

    m = _VS_COMPARISON_PHRASE_RE.search(cleaned)
    if not m:
        return None

    phrase = _clean_comparison_player_phrase(m.group(1))
    phrase = re.sub(
        rf"\s+{_COMPARISON_TRAILING_CONTEXT}\b.*$",
        "",
        phrase,
    )
    phrase = normalize_text(phrase.strip(" ."))
    if phrase and phrase_has_partial_nickname_player_typo(phrase):
        return phrase
    return None


def detect_unresolved_player_summary_typo(text: str) -> str | None:
    """Return typoed leading player phrase from summary/averages shorthand."""
    cleaned = _SUMMARY_COMMAND_PREFIX_RE.sub("", strip_matchup_noise(text))
    m = _SUMMARY_TYPO_PREFIX_RE.match(cleaned)
    if not m:
        return None

    # Imperative command and possessive grammar are not name tokens. Keep
    # the remaining full phrase for the existing partial-nickname typo check.
    phrase = re.sub(r"'s$", "", m.group(1).strip())
    # "lebron games with stats": only the words before "games" or "with"
    # can be the name; the rest asks for a game list with its numbers, or
    # names a teammate the availability check reads ("lebron with reaves").
    phrase = re.split(r"\s+(?:games|with)\b", phrase, maxsplit=1)[0].strip()
    if len(phrase.split()) > 3:
        return None
    if any(word in _SUMMARY_TYPO_BLOCKED_NAME_WORDS for word in phrase.split()):
        return None
    if phrase_has_partial_nickname_player_typo(phrase):
        return phrase
    return None


def detect_unresolved_player_typo(
    text: str,
    *,
    comparison: bool = False,
    summary: bool = False,
) -> str | None:
    """Return a player fragment that must not silently resolve via nickname-only match."""
    if comparison:
        if fragment := detect_unresolved_player_typo_comparison(text):
            return fragment
    if summary:
        if fragment := detect_unresolved_player_summary_typo(text):
            return fragment
    return None
