"""Read a bare first or last name in an availability clause as a teammate.

"Lakers record without Davis" and "LeBron stats with Austin" name a player
by one word. Across the league that word is shared ("Davis", "Austin"), so
it stayed unresolved and the question refused. Among the players who played
for the team (or alongside the player) in the requested seasons it is usually
one person; only then is the name read.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

import pandas as pd

from nbatools.commands._franchise import team_value_mask
from nbatools.commands._player_identity import select_player_rows
from nbatools.commands._seasons import int_to_season, resolve_seasons, season_to_int
from nbatools.commands.entity_resolution import (
    _get_player_first_name_index,
    _strip_accents,
    player_ids_for_name,
    player_last_name_candidates,
)

_NOT_A_NAME = re.compile(
    r"^(?:the|a|an|his|her|their|them|him|he|she|they|it|starters?|bench|rest|home|road"
    r"|away|everyone|anyone|someone|nobody|teammates?|stars?|healthy|available)$"
)


# Scope the parser reads on its own: "without Davis this season", "with
# Davis since 2024-25", "with Davis vs Celtics" keep only the name.
_SCOPE_WORD = re.compile(
    r"\s+(?:this|last|since|in|vs\.?|versus|against|at|on|from|during|over|before|after"
    r"|through|until|playoffs?|postseason|regular|career|home|away|road|past|when|while"
    r"|for|with|without|under|between)\b.*$"
)


# Seasons the season reader takes as written: "2019-20", "2017-2019", "19-20"
# (consecutive years, so "11-02" is not one) and a lone year. "2024 25",
# "2019 2020" and month/day forms are not, so they still block a clause.
_WRITTEN_SEASON = (
    r"(?:\d{4}-\d{4}|\d{4}-\d{2}|"
    + "|".join(f"{y:02d}-{(y + 1) % 100:02d}" for y in range(100))
    + r"|\d{4}(?![\s/-]*\d))\b"
)


def name_before_scope(fragment: str | None) -> str:
    """The name in an availability fragment, without the scope after it."""
    return _SCOPE_WORD.sub("", (fragment or "").strip().lower())


def teammate_reference_ids(fragment: str) -> set[str]:
    """Find indexed identities for one complete first or last name."""
    word = fragment.strip().lower()
    if not re.fullmatch(r"[a-z][a-z.'\-]+", word) or _NOT_A_NAME.match(word):
        return set()
    key = _strip_accents(word)
    candidates = set(player_last_name_candidates(key)) | set(
        _get_player_first_name_index().get(key, [])
    )
    return {player_id for name in candidates for player_id in player_ids_for_name(name)}


def resolve_teammate(
    fragment: str | None,
    *,
    team: str | None,
    player: str | None,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    season_type: str,
    include_previous: bool = True,
) -> str | None:
    """Resolve a single first or last name using the subject's teammates.

    If nobody in the requested season matches, check the two preceding seasons
    from newest to oldest. This identifies a former teammate. The requested games
    still determine whether and where he played.
    """
    if not (team or player):
        return None
    ids = teammate_reference_ids(name_before_scope(fragment))
    if not ids:
        return None

    side = _same_side_rows(team, player, season, start_season, end_season, season_type)
    if side is None:
        return None
    matched = side[side["player_id"].astype(str).isin(ids)]
    if include_previous and matched.empty and not (start_season or end_season):
        for prior_side in _recent_teammate_sides(team, player, season, season_type):
            matched = prior_side[prior_side["player_id"].astype(str).isin(ids)]
            if not matched.empty:
                break
    if matched["player_id"].nunique() != 1:
        return None
    return str(matched["player_name"].mode().iloc[0])


def shares_side(
    name: str,
    *,
    player: str,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    season_type: str,
) -> bool:
    """Whether exact-game evidence associates ``name`` with ``player`` on a side."""
    side = _same_side_rows(None, player, season, start_season, end_season, season_type)
    if side is None:
        return False
    if not select_player_rows(side, name).empty:
        return True
    if not (start_season or end_season):
        if any(
            not select_player_rows(prior, name).empty
            for prior in _recent_teammate_sides(None, player, season, season_type)
        ):
            return True
    # Listed nonparticipants have no appearance row. Exact-game association
    # reads the condition; execution still qualifies every candidate's state.
    from nbatools.commands._parse_helpers import default_season_for_context
    from nbatools.commands._participation_observations import (
        load_observations,
        resolve_observed_name,
    )
    from nbatools.commands.data_utils import load_player_games_for_seasons

    seasons = (
        resolve_seasons(season, start_season, end_season)
        if season or (start_season and end_season)
        else [default_season_for_context(season_type)]
    )
    try:
        if not resolve_observed_name(name, seasons, season_type).is_confident:
            return False
        listed = select_player_rows(load_observations(seasons, season_type), name)
        own = select_player_rows(load_player_games_for_seasons(seasons, season_type), player)
        keys = ["game_id", "team_id", "game_date"]
        listed, own = listed[keys].copy(), own[keys].copy()
        for rows in [listed, own]:
            for col in keys[:2]:
                rows[col] = pd.to_numeric(rows[col], errors="raise")
            rows.game_date = pd.to_datetime(rows.game_date).dt.normalize()
        return not listed.merge(own, on=keys).empty
    except (ValueError, FileNotFoundError, KeyError):
        return False


def _same_side_rows(team, player, season, start_season, end_season, season_type):
    """Rows of the team's players, or of the player's teammates, in the seasons."""
    from nbatools.commands._parse_helpers import default_season_for_context
    from nbatools.commands.data_utils import load_player_games_for_seasons

    try:
        if start_season and end_season and not season:
            seasons = resolve_seasons(None, start_season, end_season)
        else:
            seasons = [season or default_season_for_context(season_type)]
        games = load_player_games_for_seasons(seasons, season_type)
    except (ValueError, FileNotFoundError):
        return None
    if games.empty or "player_id" not in games.columns:
        return None

    if team:
        side = games[team_value_mask(games, team)]
    else:
        own = select_player_rows(games, player)
        if own.empty or "team_id" not in own.columns:
            return None
        pairs = set(zip(own["game_id"].astype(str), own["team_id"].astype(str)))
        keys = zip(games["game_id"].astype(str), games["team_id"].astype(str))
        side = games[[k in pairs for k in keys]]
        side = side[~side["player_id"].astype(str).isin(set(own["player_id"].astype(str)))]

    return side


def _recent_teammate_sides(team, player, season, season_type):
    from nbatools.commands._parse_helpers import default_season_for_context

    year = season_to_int(season or default_season_for_context(season_type))
    for previous in (year - 1, year - 2):
        rows = _same_side_rows(team, player, int_to_season(previous), None, None, season_type)
        if rows is not None:
            yield rows


_PAIR = re.compile(
    r"\b(with|without|w/o)\s+(.+?)(?=\s+(?:record|games?|this|that|last|in|for|since|vs\.?"
    r"|versus|against|at|on|from|during|when|while|with|without|w/o)\b|[?!,;:]|$)"
)

_PAIR_PARTICIPATION = re.compile(
    r"\s+(?:(?:are|were|is|was)\s+)?(?:both\s+)?"
    r"(?P<state>out|missing|not\s+playing|did\s+not\s+play|dnp|playing|played)$"
)


def _pair_matches(text: str):
    """An AND before a fully read stat bound ends the name list, not a name."""
    from nbatools.commands._parse_helpers import extract_threshold_conditions

    bounds = extract_threshold_conditions(text)
    for match in _PAIR.finditer(text):
        end = match.end()
        for bound in bounds:
            if bound["start"] <= match.start(2):
                continue
            join = re.search(r"\s+and\s*$", text[match.start(2) : bound["start"]])
            if join:
                end = min(end, match.start(2) + join.start())
        yield _PAIR.match(text, match.start(), end) if end < match.end() else match


def _pair_participation_suffix(text: str, match: re.Match) -> re.Match | None:
    """Keep a missing-from qualifier on the actors unless it is temporal scope."""
    suffix = _PAIR_PARTICIPATION.search(match.group(2).strip())
    if suffix and suffix.group("state") == "missing":
        tail = text[match.end() :]
        if re.match(r"\s+from\b", tail):
            from nbatools.commands._matchup_utils import _MONTH, _SEASON

            if not re.match(
                rf"\s+from\s+(?:\d{{4}}-\d{{2}}-\d{{2}}|{_SEASON}|{_MONTH})(?![\w-])", tail
            ):
                return None
    return suffix


class AvailabilityClause(NamedTuple):
    mode: str
    players: str
    start: int
    end: int
    reported_reason: str | None = None
    appearance_absence: bool = False

    def mask_clause(self, text: str) -> str:
        """Preserve offsets while excluding the condition already consumed."""
        return text[: self.start] + " " * (self.end - self.start) + text[self.end :]


class AvailabilityConjunction(NamedTuple):
    """Separately owned scalar clauses, retaining polarity and source spans."""

    clauses: tuple[AvailabilityClause, AvailabilityClause]

    def mask_clause(self, text: str) -> str:
        for clause in self.clauses:
            text = clause.mask_clause(text)
        return text

    def name(self, mode: str) -> str:
        return next(clause.players for clause in self.clauses if clause.mode == mode)


def requested_mixed_availability(text: str) -> AvailabilityConjunction | None:
    """Read two scalar whole-game clauses before resolving either identity.

    A shared name list remains owned by the existing pair reader. A mixed
    conjunction needs its own polarity marker on each side, such as WITHOUT
    A AND WITH B, or WITH A OUT AND B PLAYING. OR and extra actors stay unread.
    """
    from nbatools.commands._date_utils import (
        _explicit_date_range_pattern,
        strip_explicit_calendar_date_clauses,
    )
    from nbatools.commands._matchup_utils import detect_team_in_text
    from nbatools.commands._parse_helpers import _original_participation_window, detect_stat

    if re.search(r"\bor\b", text):
        return None
    state = (
        r"(?:(?:is|was|are|were)\s+)?(?:out|not\s+playing|did\s+not\s+play|dnp"
        r"|sitting|sits?|sat|rests?|rested|resting|playing|plays?|played)"
    )
    state_end = re.compile(rf"\s+({state})$")
    window = _original_participation_window(text)
    window_stop = rf"|\s+{re.escape(window.group(0))}" if window else ""
    calendar_range = re.search(_explicit_date_range_pattern(), text)
    calendar_stop = (
        rf"|\s+{re.escape(calendar_range.group(0))}"
        if calendar_range and calendar_range.group("between")
        else ""
    )
    stop = (
        r"(?=\s+(?:and|while|when|but|record|games?|this|last|in|for|since|vs\.?"
        r"|versus|against|at|on|from|during|over|before|after|through|until|home|away)\b"
        + window_stop
        + calendar_stop
        # A season written straight after a name: "without Klay 2019-20".
        + rf"|\s+{_WRITTEN_SEASON}"
        + r"|[?!,;:]|$)"
    )
    patterns = [
        rf"\b(with|without|w/o|w/)\s+([\w .'\-]+?){stop}",
        r"\b(when|while|and|but)\s+((?:(?!\b(?:and|or|but|with|without|when|while)\b)"
        rf"[\w .'\-])+?\s+{state}){stop}",
    ]
    clauses, explicit_states = [], []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            if any(match.start() < c.end and match.end() > c.start for c in clauses):
                continue
            if re.search(r"\b(?:not|unless)\s*$", text[: match.start()]):
                return None
            fragment = match.group(2).strip()
            suffix = state_end.search(fragment)
            mode = "without" if match.group(1) in {"without", "w/o"} else "with"
            reason = "reported_rest" if suffix and re.search(r"\brest", suffix[1]) else None
            appearance_absence = bool(suffix and re.search(r"\bnot\s+play(?:ing)?$", suffix[1]))
            if suffix:
                mode = (
                    "without"
                    if mode == "without"
                    or not re.fullmatch(
                        r"(?:(?:is|was|are|were)\s+)?(?:playing|plays?|played)", suffix[1]
                    )
                    else "with"
                )
                fragment = fragment[: suffix.start()].strip()
            if not fragment or re.search(r"\d|\b(?:and|or|with|without|both)\b", fragment):
                return None
            clauses.append(
                AvailabilityClause(
                    mode, fragment, match.start(), match.end(), reason, appearance_absence
                )
            )
            explicit_states.append(bool(suffix))
    if len(clauses) != 2 or {c.mode for c in clauses} != {"with", "without"}:
        return None
    conjunction = AvailabilityConjunction(tuple(clauses))
    remainder = conjunction.mask_clause(text)
    if window:
        # Reuse the existing temporal span, without consuming it as an actor
        # name or treating arbitrary WITHIN/AMONG/OF tails as understood scope.
        remainder = (
            remainder[: window.start()]
            + " " * (window.end() - window.start())
            + remainder[window.end() :]
        )
    # A comma inside a calendar date belongs to the date reader. Mask only
    # its recognized scope so a separate, unowned actor still blocks the pair.
    remainder = strip_explicit_calendar_date_clauses(remainder)
    for tail in re.split(r"\b(?:and|while|when|but)\b|[,;]", remainder)[1:]:
        # A season is scope too: "... without Klay 2019-20 playoffs".
        tail = re.sub(rf"^\s*{_WRITTEN_SEASON}", "", tail)
        tail = tail.strip()
        # Date/opponent/schedule scope belongs to the existing scope readers;
        # a bare additional name remains here even when it is not indexed.
        if not tail or not _SCOPE_WORD.sub("", " " + tail).strip() or detect_stat(tail) is not None:
            continue
        if re.search(r"\brecord\b", tail) and detect_team_in_text(tail):
            continue  # A leading condition may precede its explicit team subject.
        return None  # An unowned name/clause is still requested, even if unindexed.
    pair = requested_availability_pair(text)
    if pair:
        # WITH A AND B OUT / WITHOUT A AND B PLAYING have shared negative
        # scope. Only independent state suffixes on both actors can override
        # that list; WITHOUT itself is the list's introducer, not a suffix.
        if not all(explicit_states):
            return None
        remainder = conjunction.mask_clause(text)[pair.start : pair.end]
        if re.sub(r"\band\b|[\s,;]", "", remainder):
            return None
    return conjunction


def requested_scalar_absence(text: str) -> AvailabilityClause | None:
    """One explicit WITH-name-nonparticipation clause, before name resolution.

    WITH introduces the condition; OUT/NOT PLAYING/DNP/SITTING supplies its
    polarity. Preserve the whole span so presence readers cannot reinterpret it.
    Medical causes, unspecified missingness and additional people stay unread.
    """
    name = r"((?:(?!\b(?:and|or|with|without|when|while)\b)[\w .'\-])+?)"
    pattern = (
        rf"\b(?:with|w/)\s+{name}\s+(?:(?:is|was|are|were)\s+)?"
        r"(?:out|not\s+playing|did\s+not\s+play|dnp|sitting)\b"
    )
    rest_pattern = rf"\b(?:when|while|and)\s+{name}\s+(?:rests?|rested|(?:is|was)\s+resting)\b"
    sits_pattern = (
        rf"\b(?:when|while)\s+{name}\s+(?:sits?|sat)(?:\s+out)?\b"
        r"(?!\s+(?:atop|at|in the (?:paint|lane)|on|near|behind|ahead)\b)"
    )
    matches = [(m, None) for m in re.finditer(pattern, text)]
    matches += [(m, None) for m in re.finditer(sits_pattern, text)]
    matches += [(m, "reported_rest") for m in re.finditer(rest_pattern, text)]
    if len(matches) != 1:
        return None
    match, reason = matches[0]
    fragment = match.group(1).strip()
    if re.search(r"\d|\b(?:not|unless)\s*$", fragment) or re.search(
        r"\b(?:not|unless)\s*$", text[: match.start()]
    ):
        return None
    return AvailabilityClause("without", fragment, match.start(), match.end(), reason)


def exact_condition_name(fragment: str, resolved: str) -> bool:
    """A resolved identity must consume the name, not ignore unrelated words."""
    from nbatools.commands._matchup_utils import _is_exact_player_reference_phrase

    return _only_the_name(fragment, resolved) or _is_exact_player_reference_phrase(
        fragment, resolved
    )


def requested_availability_pair(text: str) -> AvailabilityClause | None:
    """Preserve a raw name-list condition BEFORE any scalar name resolution.

    This reads scope only. Returned names are unresolved and must never be
    passed to an execution consumer until availability_pair qualifies them.
    Numeric/stat clauses and understood setting tails are not name lists.
    """
    from nbatools.commands._matchup_utils import _tail_is_read_scope
    from nbatools.commands._parse_helpers import detect_stat

    for match in _pair_matches(text):
        fragment = match.group(2).strip()
        suffix = _pair_participation_suffix(text, match)
        absent = match.group(1) != "with"
        if suffix:
            absent = absent or suffix.group("state") not in ("playing", "played")
            fragment = fragment[: suffix.start()]
        parts = [part.strip(" .") for part in fragment.split(" and ")]
        if len(parts) >= 2 and all(
            part
            and not re.search(r"\d", part)
            and detect_stat(part) is None
            and not _tail_is_read_scope(" " + part, 0)
            for part in parts
        ):
            return AvailabilityClause(
                "without" if absent else "with", fragment, match.start(), match.end()
            )
    return None


def played_matchup_pair(text: str) -> AvailabilityClause | None:
    """Read exactly two whole-game played predicates, preserving their full span.

    An explicit matchup consumer qualifies each player's own/opposing side and
    complete game-day coverage at execution. Name recognition alone proves none
    of those facts. Other availability modes keep their existing reader.
    """
    from nbatools.commands._matchup_utils import (
        _is_exact_player_reference_phrase,
        _tail_is_read_scope,
        detect_player,
    )

    name = r"[\w .'’\-]+?"
    played = r"(?:plays?|played|playing)"
    patterns = [
        # Separate predicates: "with Tatum playing while Reaves plays".
        rf"\b(?:with|when|while)\s+({name})\s+{played}"
        rf"\s*(?:,\s*(?:and\s+)?|\s+(?:and|while)\s+)(?:with\s+)?"
        rf"({name})\s+{played}\b",
        # Shared predicate, including the established bare "with A and B".
        rf"\bwith\s+({name})\s*(?:\s+and\s+|,\s*(?:and\s+)?)({name})"
        rf"(?:\s+(?:both\s+)?{played})?(?=\s+(?:in|within|among|of|during|for|vs\.?|versus|against|at|on|this|last|since)\b|[?.!]|$)",
        rf"\b(?:when|while)\s+({name})\s+and\s+({name})\s+(?:both\s+)?{played}\b",
    ]
    matches = [match for pattern in patterns for match in re.finditer(pattern, text)]
    qualified = []
    for match in matches:
        if re.search(r"\b(?:not|unless)\s*$", text[: match.start()]):
            continue
        if re.search(r"\b(?:with|without|w/o|when|while)\b", text[: match.start()]):
            # A second with/when fragment is a separate condition, not noise
            # before this pair. Never promote a suffix of a longer request.
            continue
        if not _tail_is_read_scope(text, match.end()):
            continue
        names = []
        for part in match.groups():
            part = part.strip(" .")
            resolved = detect_player(part)
            if not resolved or not (
                _is_exact_player_reference_phrase(part, resolved) or _only_the_name(part, resolved)
            ):
                break
            names.append(resolved)
        if len(names) == 2 and names[0] != names[1]:
            qualified.append(
                AvailabilityClause("with", " and ".join(names), match.start(), match.end())
            )
    # Overlapping readings must agree on the complete consumed predicate.
    return qualified[0] if len(set(qualified)) == 1 else None


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9']+", plain.lower().replace("-", " ").replace(".", ""))


def _only_the_name(part: str, name: str) -> bool:
    """Whether the part is the name and nothing else: "davis and reaves out" is not."""
    return set(_words(part)) <= set(_words(name))


def availability_pair(
    text: str,
    *,
    team: str | None,
    player: str | None,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    season_type: str,
    season_list: list[str] | None = None,
) -> AvailabilityClause | None:
    """A qualified two-teammate condition and its complete source span."""
    from nbatools.commands._matchup_utils import (
        _joins_second_player,
        _stat_count_phrase,
        _tail_is_read_scope,
        detect_player,
        detect_unresolved_availability_player,
    )
    from nbatools.commands._participation_observations import resolve_observed_name

    if team is None and player is None:
        return None
    # Stat-bound clauses can precede the named pair. They are not teammate
    # predicates; inspect each complete with/without fragment instead of taking
    # the first "with" in the question.
    matches = list(_pair_matches(text))
    pairs = [m for m in matches if " and " in m.group(2)]
    if len(pairs) != 1:
        return None
    m = pairs[0]
    if re.search(r"\b(?:not|unless)\s*$", text[: m.start()]):
        return None
    fragment = m.group(2)
    mode = "with" if m.group(1) == "with" else "without"
    suffix = _pair_participation_suffix(text, m)
    if suffix:
        state = suffix.group("state")
        suffix_mode = "with" if state in ("playing", "played") else "without"
        if mode == "without" and state == "played":
            return None
        # "without A and B playing" keeps WITHOUT's negative polarity;
        # PLAYING completes the participation clause, not a second condition.
        if mode != "without":
            mode = suffix_mode
        fragment = fragment[: suffix.start()]
    parts = [part.strip(" .") for part in fragment.split(" and ")]
    if len(parts) != 2:
        return None
    if _joins_second_player(text, m):
        return None
    # Refining a name list before a bound must not hide any unread tail.
    bound_join = re.match(r"\s+and\s+", text[m.end() :])
    if bound_join:
        bound = _stat_count_phrase(text, m.end() + bound_join.end())
        if not bound or not _tail_is_read_scope(text, bound.end()):
            return None
    if any(
        other is not m
        and (
            detect_player(other.group(2))
            or detect_unresolved_availability_player(
                other.group(), mode="with" if other.group(1) == "with" else "without"
            )
        )
        for other in matches
    ):
        # A separate named presence/absence clause cannot be erased by the pair.
        return None
    side = None
    names = []
    for part in parts:
        from nbatools.commands._parse_helpers import default_season_for_context

        if actor_state := _PAIR_PARTICIPATION.search(part):
            actor_mode = "with" if actor_state["state"] in {"playing", "played"} else "without"
            if actor_mode != mode:
                return None
            part = part[: actor_state.start()].strip()

        seasons = season_list or (
            resolve_seasons(season, start_season, end_season)
            if season or (start_season and end_season)
            else [default_season_for_context(season_type)]
        )
        observed = resolve_observed_name(part, seasons, season_type)
        if observed.confidence != "none":
            if not observed.is_confident:
                return None
            # Exact listed identity is enough to read a condition, not to
            # prove play/absence/tenure. The consumer still qualifies both
            # predicates on every original candidate game and actual side.
            names.append(observed.resolved)
            continue
        teammate = resolve_teammate(
            part,
            team=team,
            player=player,
            season=season,
            start_season=start_season,
            end_season=end_season,
            season_type=season_type,
        )
        if teammate and _only_the_name(part, teammate):
            names.append(teammate)
            continue
        name = detect_player(part)
        if side is None:
            side = _same_side_rows(team, player, season, start_season, end_season, season_type)
        if side is None:
            return None
        if not name or not _only_the_name(part, name) or select_player_rows(side, name).empty:
            return None
        names.append(name)
    if names[0] == names[1]:
        return None
    return AvailabilityClause(mode, " and ".join(names), m.start(), m.end())
