"""Corroborate already-staged NBA log revisions without admitting release rows."""

from __future__ import annotations

import argparse
import json
from itertools import pairwise
from pathlib import Path

from tools.cloud_refresh import _read_retained_original, compare_mirror_core
from tools.qualify_period_counts import COUNT_FIELDS, count_events
from tools.readiness_refresh import (
    MIRROR_SEASON,
    PERIOD_EVIDENCE_ENDPOINTS,
    SourceCache,
    _install_immutable,
    _json,
    mirror_delta,
    period_evidence_plan,
)
from tools.season_rollover_core_bridge import FIELDS, Source, _integer, _traditional_teams


def _retained_game_evidence(cache, inventory, game, game_id):
    def retained(endpoint):
        path = f"nba_stats/json/{endpoint}/{MIRROR_SEASON}/{game_id}.json"
        indexed = [item for item in inventory["entries"].get(endpoint, []) if item["path"] == path]
        if len(indexed) != 1:
            raise ValueError(f"The pinned inventory needs one {endpoint} input for this game")
        return _read_retained_original(cache, inventory["revision"], indexed[0]["sha"], path)

    whole, traditional = retained("boxscoretraditionalv3")
    teams = {
        team["teamId"]: team
        for _, team, _, _ in _traditional_teams(Source(traditional["path"], whole), {game_id: game})
    }
    players = {
        (team_id, player["personId"]): player["statistics"]
        for team_id, team in teams.items()
        for player in team["players"]
    }
    if len(teams) != 2 or len({player_id for _, player_id in players}) != len(players):
        raise ValueError("Whole-game evidence needs two sides and unique player identities")

    proof = {"traditional": traditional["sha256"]}
    try:
        pbp, events = retained("playbyplayv3")
        proof["play_by_play"] = events["sha256"]
        for action in json.loads(pbp)["game"]["actions"]:
            if action["actionType"] not in {"Turnover", "Rebound"}:
                continue
            team_id, actor = action["teamId"], action["personId"]
            if type(team_id) is not int or type(actor) is not int:
                raise ValueError("Event count actor does not bind an exact whole-game side")
            team_credit = (actor == 0 and team_id in teams) or (team_id == 0 and actor in teams)
            if not team_credit and (team_id, actor) not in players:
                raise ValueError("Event count actor does not bind an exact whole-game side")
        _, credits, facts = count_events(pbp, whole)
        if not facts.get("period_scores"):
            raise ValueError("Play-by-play did not establish exact period scores")
    except (KeyError, TypeError, ValueError) as exc:
        credits = None
        proof["play_by_play_error"] = str(exc)
    return proof, teams, players, credits


def _observed_core_chain(cache_dir, core_work, inventory):
    comparisons = [
        compare_mirror_core(cache_dir, prior, current) for prior, current in pairwise(core_work)
    ]
    if not comparisons:
        raise ValueError("At least two chronological core observations are required")
    latest = comparisons[-1]["current_sources"]["schedule"]
    revision = inventory["revision"]
    if revision != latest["revision"]:
        raise ValueError("Game evidence must be pinned to the latest core revision")
    return SourceCache(cache_dir), comparisons


def _final_games(cache, source):
    schedule, _ = _read_retained_original(cache, source["revision"], source["blob"], source["path"])
    return {
        game["gameId"]: game
        for day in json.loads(schedule)["leagueSchedule"]["gameDates"]
        for game in day["games"]
        if game["gameStatus"] == 3 and game["gameId"].startswith("00226")
    }


def _revision_fields(comparisons):
    changes, withdrawals = {}, []
    for comparison in comparisons:
        for family, result in comparison["comparison"].items():
            source = "finder" if family == "team" else "player_logs"
            prior, current = (
                comparison[f"{version}_sources"][source]["sha256"]
                for version in ("prior", "current")
            )
            withdrawals.extend(
                {"family": family, **key, "prior_sha256": prior, "current_sha256": current}
                for key in result["removed_keys"]
            )
            for row in result["changed_prior_rows"]:
                ids = (row["GAME_ID"], row["TEAM_ID"], row.get("PLAYER_ID", 0))
                for field, values in row["fields"].items():
                    changes.setdefault((*ids, field), []).append(
                        {**values, "prior_sha256": prior, "current_sha256": current}
                    )
    return changes, withdrawals


def plan_period_refresh(cache_dir, core_work, inventory):
    """Select new finals and carried corrections as one pinned period evidence cohort."""
    cache, comparisons = _observed_core_chain(cache_dir, core_work, inventory)
    changes, withdrawals = _revision_fields(comparisons)
    prior = _final_games(cache, comparisons[-1]["prior_sources"]["schedule"])
    current = _final_games(cache, comparisons[-1]["current_sources"]["schedule"])
    added = current.keys() - prior.keys()
    revised = {game_id for game_id, *_ in changes} | {row["GAME_ID"] for row in withdrawals}
    missing = {}
    available_cohort = (added | revised) & current.keys()
    for endpoint in PERIOD_EVIDENCE_ENDPOINTS:
        expected = {f"nba_stats/json/{endpoint}/{MIRROR_SEASON}/{gid}.json" for gid in current}
        matches = [
            row["path"] for row in inventory["entries"].get(endpoint, []) if row["path"] in expected
        ]
        if len(matches) != len(set(matches)):
            raise ValueError(f"Duplicate {endpoint} evidence paths in pinned inventory")
        absent = {Path(path).stem for path in expected.difference(matches)}
        missing[endpoint] = sorted(absent)
        available_cohort -= absent
    result = (
        period_evidence_plan(cache, inventory, sorted(available_cohort))
        if available_cohort
        else {
            "mirror": mirror_delta(cache, {**inventory, "entries": {}}, []),
            "game_ids": [],
            "production_writes": 0,
            "canonical_period_rows_accepted": 0,
        }
    )
    return {
        **result,
        "reported_finals": len(current),
        "newly_reported_games": sorted(added),
        "revised_games": sorted(revised),
        "cohort_games_unavailable": sorted((added | revised) - available_cohort),
        "missing_indexed_sources": missing,
    }


def reconcile_core_revisions(cache_dir, core_work, inventory):
    """Carry forward every changed field and corroborate its latest observed value."""
    cache, comparisons = _observed_core_chain(cache_dir, core_work, inventory)
    finals = _final_games(cache, comparisons[-1]["current_sources"]["schedule"])
    changes, withdrawals = _revision_fields(comparisons)

    source_fields = {field: name for name, field in FIELDS.items()}
    games = {}
    for (game_id, team_id, player_id, field), observations in sorted(changes.items()):
        if game_id not in games:
            if game_id not in finals:
                games[game_id] = ({"source_error": "Missing official final"}, {}, {}, None)
            else:
                try:
                    games[game_id] = _retained_game_evidence(
                        cache, inventory, finals[game_id], game_id
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    games[game_id] = ({"source_error": str(exc)}, {}, {}, None)
        proof, teams, players, credits = games[game_id]
        stats = (
            players.get((team_id, player_id), {})
            if player_id
            else teams.get(team_id, {}).get("statistics", {})
        )
        source_field = source_fields.get(field)
        traditional = stats.get(source_field) if source_field else None
        try:
            traditional = None if traditional is None else _integer(traditional)
        except (TypeError, ValueError):
            traditional = None
        action_ids, event_value = [], None
        if player_id and stats and credits is not None and field.lower() in COUNT_FIELDS:
            event_value = 0
            for action in credits:
                if (
                    action["team_id"] == team_id
                    and action["player_id"] == player_id
                    and field.lower() in action["counts"]
                ):
                    action_ids.append(action["action_id"])
                    event_value += action["counts"][field.lower()]
        current = observations[-1]["current"]
        corroborated = (
            current is not None
            and current == traditional
            and (event_value == current if player_id else field != "TOV")
        )
        proof.setdefault("fields", []).append(
            {
                "team_id": team_id,
                "player_id": player_id or None,
                "field": field,
                "log_revisions": observations,
                "traditional_value": traditional,
                "player_event_value": event_value,
                "credited_action_ids": action_ids,
                "status": "corroborated" if corroborated else "unresolved",
            }
        )

    result = {game_id: record[0] for game_id, record in games.items()}
    return {
        "mirror_revision": inventory["revision"],
        "latest_core_sources": comparisons[-1]["current_sources"],
        "revised_games": result,
        "withdrawn_keys": withdrawals,
        "reconciliation_required": bool(withdrawals)
        or any(row["status"] == "unresolved" for game in result.values() for row in game["fields"]),
        "canonical_period_rows_accepted": 0,
        "production_writes": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--core-work", type=Path, action="append", required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--plan-periods", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inventory = json.loads(args.inventory.read_bytes())
    operation = plan_period_refresh if args.plan_periods else reconcile_core_revisions
    result = operation(args.cache, args.core_work, inventory)
    raw = _json(result) + b"\n"
    _install_immutable(args.output, raw)
    if args.output.is_symlink() or not args.output.is_file() or args.output.read_bytes() != raw:
        raise ValueError("Core reconciliation output already contains different retained bytes")


if __name__ == "__main__":
    main()
