"""Declare team-record participation meaning without changing other routes."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

import pandas as pd

from nbatools.commands.entity_resolution import ResolutionResult, resolve_player

ROSTERED = re.compile(r"\bwhile (?:rostered|on (?:the|this) team)\b", re.I)
ANYWHERE = re.compile(r"\b(?:anywhere in (?:the )?game|on either team|for either team)\b", re.I)
OPPOSING = re.compile(
    r"\b(?:when (?:the )?opponent(?=\s+[\w .'’\-]+?\s+(?:plays?|played|playing)\b)"
    r"|(?:with|without) (?:the )?opponent)\b",
    re.I,
)
_PARTICIPATION_INTRO = re.compile(r"\b(without|w/o|with|w/)\s+", re.I)
_EXCLUSION = re.compile(
    r"\b(?:not|except|excluding|exclude|unless|never|neither|nor|other\s+than)\b", re.I
)
AppearanceScope = Literal["team", "opponent", "game"]
ParticipationScope = Literal["team", "opponent", "game", "rostered", "legacy"]
TEAM_ACTOR_AMBIGUITY = "team_participation"


@dataclass(frozen=True)
class ParticipationPredicate:
    names: tuple[str, ...]
    played: bool

    @classmethod
    def from_reference(cls, reference: str, *, played: bool) -> "ParticipationPredicate":
        return cls(tuple(re.split(r"\s+and\s+", reference, flags=re.I)), played)


def participation_predicates(
    with_player: str | None, without_player: str | None
) -> tuple[ParticipationPredicate, ...]:
    return tuple(
        ParticipationPredicate.from_reference(name, played=played)
        for name, played in ((with_player, True), (without_player, False))
        if name
    )


@dataclass(frozen=True)
class TeamRecordParticipation:
    """Bind the team, season, actor conditions and the requested record sample."""

    team: str
    season: str | None
    season_type: str
    scope: ParticipationScope
    predicates: tuple[ParticipationPredicate, ...]
    last_n: int | None
    last_n_scope: str | None
    wins_only: bool
    losses_only: bool

    @classmethod
    def from_record(cls, kwargs: Mapping[str, Any]) -> "TeamRecordParticipation":
        scope = participation_scope_for(kwargs)
        if scope not in {"team", "opponent", "game", "rostered", "legacy"}:
            raise ValueError("Unknown participation scope")
        return cls(
            team=kwargs["team"],
            season=kwargs.get("season"),
            season_type=kwargs.get("season_type", "Regular Season"),
            scope=scope,
            predicates=participation_predicates(
                kwargs.get("with_player"), kwargs.get("without_player")
            ),
            last_n=kwargs.get("last_n"),
            last_n_scope=kwargs.get("last_n_scope", "qualifying"),
            wins_only=kwargs.get("wins_only", False),
            losses_only=kwargs.get("losses_only", False),
        )

    @property
    def appearance_scope(self) -> AppearanceScope | None:
        if self.scope in {"team", "opponent", "game"}:
            return cast(AppearanceScope, self.scope)
        return None


def _scalar_role_clause(query, kwargs, scope):
    """Bind a global role only to one completely consumed actor/polarity span.

    Different actor roles need separate predicates; one global scope cannot
    represent them. Numeric team-stat clauses remain the existing parser's.
    """
    from nbatools.commands._matchup_utils import (
        _is_exact_player_reference_phrase,
        _stat_count_phrase,
        _tail_is_read_scope,
    )

    predicates = participation_predicates(kwargs.get("with_player"), kwargs.get("without_player"))
    if len(predicates) != 1 or len(predicates[0].names) != 1:
        return False
    (name,) = predicates[0].names
    if re.search(r"\band\b|[,;&]", name, re.I):
        return False
    mode = "with" if predicates[0].played else "without"
    text = query.lower()
    if scope == "opponent":
        if ANYWHERE.search(text) or ROSTERED.search(text):
            return False
        pattern = (
            r"\b(?P<intro>when|with|without)\s+(?:the\s+)?opponent\s+"
            r"(?P<name>[\w .'’\-]+?)(?:\s+(?P<state>plays?|played|playing))?"
            r"(?=\s+(?:in|on|at|vs\.?|versus|against|this|last|from|since|for|and|with|without|when|while)\b|[?!.]|$)"
        )
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            return False
        clause = matches[0]
        if clause["intro"] == "when" and clause["state"] is None:
            return False
        declared = "without" if clause["intro"] == "without" else "with"
        fragment = clause["name"]
        start, end = clause.span()
    else:
        markers = list(ANYWHERE.finditer(text))
        if len(markers) != 1 or OPPOSING.search(text) or ROSTERED.search(text):
            return False
        marker = markers[0]
        introductions = list(re.finditer(r"\b(with|without)\s+", text[: marker.start()]))
        if not introductions:
            return False
        intro = introductions[-1]
        declared = intro[1]
        fragment = text[intro.end() : marker.start()].strip()
        fragment = re.sub(r"\s+(?:plays?|played|playing)$", "", fragment)
        start, end = intro.start(), marker.end()
    if (
        declared != mode
        or not _is_exact_player_reference_phrase(fragment, name)
        or not _tail_is_read_scope(text, end)
    ):
        return False
    # A second actor, including the SAME name with a separate polarity or role,
    # cannot disappear behind a scalar role declaration. Only fully consumed
    # primary numeric-stat clauses may remain alongside ordinary scope.
    remaining = text[:start] + " " * (end - start) + text[end:]
    if _EXCLUSION.search(remaining):
        return False  # Negation/exclusion of the role is not a parsed operator.
    for marker in re.finditer(r"\b(with|without|when|while|if)\s+", remaining):
        if marker[1] not in {"with", "when"}:
            return False
        pos = marker.end()
        verb = re.match(r"(?:scoring|allowing|making|having)\s+", remaining[pos:])
        if verb:
            pos += verb.end()
        count = _stat_count_phrase(remaining, pos)
        if count is None or not _tail_is_read_scope(remaining, count.end()):
            return False
    return True


def participation_scope_for(kwargs):
    """Retain the accepted explicit-matchup pair; scalar defaults are TEAM."""
    if kwargs.get("participation_scope"):
        return kwargs["participation_scope"]
    if (
        kwargs.get("opponent")
        and kwargs.get("with_player")
        and not kwargs.get("without_player")
        and len(re.split(r"\s+and\s+", kwargs["with_player"], flags=re.I)) == 2
    ):
        return "legacy"
    return "team"


def clean_scope_words(query):
    if not re.search(r"\brecord\b", query, re.I):
        return query
    return ANYWHERE.sub("", ROSTERED.sub("", query))


def contextual_team_actor(reference, kwargs, scope) -> ResolutionResult | None:
    """Resolve a whole single-token reference only in the selected TEAM scope."""
    if (
        scope != "team"
        or not isinstance(reference, str)
        or not reference.replace("'", "").replace("-", "").isalpha()
        or not isinstance(kwargs.get("team"), str)
        or not isinstance(kwargs.get("season"), str)
        or kwargs.get("start_season")
        or kwargs.get("end_season")
    ):
        return None
    return resolve_team_actor(
        reference, kwargs["team"], kwargs["season"], kwargs.get("season_type", "Regular Season")
    )


def resolve_team_actor(
    reference: str, team: str, season: str, kind: str
) -> ResolutionResult | None:
    """Resolve a one-word name from the team's box scores for that season.

    Every one of the team's games must have a complete box score, so no
    namesake can hide in a missing one. A listed player counts even with no
    minutes. With no namesake listed, the previous season can name a player
    who has since left.
    """
    if kind != "Regular Season" or not re.fullmatch(r"(?:19|20)\d{2}-\d{2}", season):
        return None

    from nbatools.commands import _box_score_participation as box
    from nbatools.commands._franchise import team_value_mask
    from nbatools.commands._seasons import int_to_season, season_to_int
    from nbatools.commands._teammate_resolution import resolve_teammate, teammate_reference_ids
    from nbatools.commands.data_utils import load_team_games_for_seasons
    from nbatools.commands.entity_resolution import (
        canonical_player_names_by_id,
        player_ids_for_name,
    )

    candidate_ids = {int(player_id) for player_id in teammate_reference_ids(reference)}
    if not candidate_ids:
        return None
    try:
        games = load_team_games_for_seasons([season], kind)
    except FileNotFoundError:
        return None
    selected = games.loc[team_value_mask(games, team)]
    if selected.empty or selected.team_id.nunique() != 1 or not selected.game_id.is_unique:
        return None
    team_id = int(selected.team_id.iloc[0])
    game_ids = set(pd.to_numeric(selected.game_id).astype("int64"))
    if not {(game_id, team_id) for game_id in game_ids} <= box._complete_boxes([season], kind):
        return None
    rows = box._player_rows([season], kind)
    listed = rows.loc[rows.team_id.eq(team_id) & rows.game_id.isin(game_ids), "player_id"]
    current_ids = candidate_ids & set(listed.astype(int))
    canonical = canonical_player_names_by_id()
    if len(current_ids) > 1:
        names = sorted(canonical[str(player_id)] for player_id in current_ids)
        return ResolutionResult(candidates=names, confidence="ambiguous")
    if current_ids:
        name = canonical.get(str(next(iter(current_ids))))
    else:
        name = resolve_teammate(
            reference,
            team=team,
            player=None,
            season=int_to_season(season_to_int(season) - 1),
            start_season=None,
            end_season=None,
            season_type=kind,
            include_previous=False,
        )
    if name and len(player_ids_for_name(name)) == 1:
        return ResolutionResult(resolved=name, candidates=[name], confidence="confident")
    return None


def _bind_condition(parsed, mode, name):
    kwargs = parsed["route_kwargs"]
    kwargs[mode + "_player"] = name
    kwargs.pop("unsupported_filters", None)
    kwargs.pop("unresolved_availability_player", None)
    parsed["notes"] = [
        n for n in (parsed.get("notes") or []) if not n.startswith("unsupported_boundary:")
    ]


def _bind_contextual_condition(query, parsed, scope):
    from nbatools.commands._constants import normalize_text
    from nbatools.commands._matchup_utils import _tail_is_read_scope

    kwargs = parsed["route_kwargs"]
    reference = kwargs.get("unresolved_availability_player")
    if not reference or kwargs.get("with_player") or kwargs.get("without_player"):
        return
    text = normalize_text(query)
    intros = list(_PARTICIPATION_INTRO.finditer(text))
    if len(intros) != 1 or _EXCLUSION.search(text):
        return
    (intro,) = intros
    actor = re.compile(rf"{re.escape(reference)}(?![\w.'\-])").match(text, intro.end())
    if actor is None or not _tail_is_read_scope(text, actor.end()):
        return
    resolution = contextual_team_actor(reference, kwargs, scope)
    if resolution is None:
        return
    if resolution.is_ambiguous:
        kwargs.pop("unsupported_filters")
        kwargs["participation_scope"] = scope
        parsed["entity_ambiguity"] = dict(
            type="player",
            input=reference,
            candidates=resolution.candidates,
            source=TEAM_ACTOR_AMBIGUITY,
        )
        parsed["notes"] = [
            note
            for note in (parsed.get("notes") or [])
            if not note.startswith("unsupported_boundary:")
        ]
        return
    name = resolution.resolved
    if not name:
        return
    ambiguity = parsed.get("entity_ambiguity")
    if ambiguity and (ambiguity.get("type") != "player" or name not in ambiguity["candidates"]):
        return
    mode = "without" if intro[1] in {"without", "w/o"} else "with"
    _bind_condition(parsed, mode, name)
    if ambiguity:
        parsed["entity_ambiguity"] = None


def apply_team_participation_scope(query, parsed):
    if parsed.get("route") != "team_record":
        return parsed
    kwargs = parsed["route_kwargs"]
    blocked = set(kwargs.get("unsupported_filters") or [])
    if kwargs.get("without_player_reason") or blocked.intersection(
        {"availability_status", "on_court_presence", "teammate_stat_condition"}
    ):
        kwargs["participation_scope"] = "legacy"
        return parsed
    scope = (
        "rostered"
        if ROSTERED.search(query)
        else "game"
        if ANYWHERE.search(query)
        else "opponent"
        if OPPOSING.search(query)
        else participation_scope_for(kwargs)
    )
    conflicting_roles = (
        sum(bool(pattern.search(query)) for pattern in (ROSTERED, ANYWHERE, OPPOSING)) > 1
    )
    if (
        conflicting_roles
        or scope in {"opponent", "game"}
        and not _scalar_role_clause(query, kwargs, scope)
    ):
        # Preserve the entire request and prior blockers; never retarget its
        # retained actor or reduce a mixed-role request to one condition.
        kwargs["unsupported_filters"] = sorted(blocked | {"mixed_participation_roles"})
        return parsed
    if scope != "legacy" and re.search(r"\bunless\b", query, re.I):
        kwargs["unsupported_filters"] = sorted(blocked | {"unread_participation_clause"})
        kwargs["participation_scope"] = scope
        return parsed
    mixed = parsed.get("mixed_availability")
    played_condition = mixed and any(clause.appearance_absence for clause in mixed.clauses)
    # Colloquial OUT/DNP/sits retains the accepted rostered interpretation.
    if (
        not re.search(r"\b(?:without|w/o)\b", query, re.I)
        and not played_condition
        and kwargs.get("without_player")
        and scope == "team"
    ):
        scope = "legacy"
    allowed = {
        "unresolved_player_availability",
        "multi_player_availability",
        "with_player",
        "without_player",
        "unresolved_with_player",
        "unresolved_without_player",
    }
    simple_clause = len(re.findall(r"\b(?:with|without)\b", clean_scope_words(query), re.I)) == 1
    unread_timing = re.search(
        r"\b(?:quarter|half|minutes|during|first|last|consecutive|before|after)\b",
        clean_scope_words(query),
        re.I,
    )
    if blocked and blocked <= allowed and simple_clause and not unread_timing and scope != "legacy":
        # Resolve whole names globally, not through a presumed team roster.
        # Every name must resolve; never clear a boundary after a partial read.
        from nbatools.commands._teammate_resolution import _only_the_name, name_before_scope

        match = re.search(r"\b(without|with)\s+(.+)", clean_scope_words(query), re.I)
        if match:
            fragment = name_before_scope(match[2].lower())
            parts = re.split(r"\s+and\s+", fragment)
            resolutions = [resolve_player(name) for name in parts]
            resolved = [r.resolved for r in resolutions]
            if 1 <= len(parts) <= 2 and all(
                name
                and result.source in {"full_name", "full_name_alias"}
                and _only_the_name(part, name)
                for part, name, result in zip(parts, resolved, resolutions)
            ):
                _bind_condition(parsed, match[1].lower(), " and ".join(resolved))
    if kwargs.get("unsupported_filters") == ["unresolved_player_availability"]:
        _bind_contextual_condition(query, parsed, scope)
    if kwargs.get("with_player") or kwargs.get("without_player"):
        kwargs["participation_scope"] = scope
    return parsed
