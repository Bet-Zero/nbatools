"""Read the team-owned conditions in a "how many games did X miss" question."""

from __future__ import annotations


def read_missed_team_conditions(text: str) -> tuple[str, list[dict]]:
    """Reuse shared ownership/span readers for team-owned absence predicates."""
    from nbatools.commands._parse_helpers import extract_opponent_points_allowed_conditions
    from nbatools.commands._player_game_context import (
        _without_team_clauses,
        team_subject_stat_conditions,
    )

    owned = [item for item in team_subject_stat_conditions(text) if item["team"] == "TEAM"]
    opposing = extract_opponent_points_allowed_conditions(text)
    conditions = [
        {key: item.get(key) for key in ("stat", "min_value", "max_value")}
        for item in [*owned, *opposing]
    ]
    return _without_team_clauses(text, [*owned, *opposing]), conditions
