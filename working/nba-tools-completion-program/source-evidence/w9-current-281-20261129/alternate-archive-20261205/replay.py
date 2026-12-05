"""Reconcile the bounded Bill Mill source captures without admitting production data."""

import argparse
import gzip
import json
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from nbatools.commands.pipeline.official_schedule import (
    normalize_official_schedule,
    official_final_rows,
)
from nbatools.readiness import MAX_ACTIVE_LAG_HOURS
from tools.cloud_refresh import CORE_BOX_SCORE_COLUMNS, _retained_core_frames
from tools.qualify_period_counts import count_events
from tools.readiness_refresh import SEASON, due_population, git_blob
from tools.season_rollover_core_bridge import FIELDS, Source, _traditional_teams


def encoded(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


def read_snapshot(root, name, sources):
    raw = (root / name).read_bytes()
    decoded = gzip.decompress(raw) if name.endswith(".gz") else raw
    sources[name] = {
        "bytes": len(raw),
        "sha256": sha256(raw).hexdigest(),
        "decoded_sha256": sha256(decoded).hexdigest(),
    }
    return decoded


def schedule_comparison(incumbent, alternate, checked, teams, players):
    columns = [
        "game_date",
        "game_datetime",
        "source_home_team_id",
        "source_away_team_id",
        "site_type",
        "status",
        "home_score",
        "away_score",
    ]
    index = "game_id"
    left = normalize_official_schedule(incumbent, SEASON).set_index(index)
    right = normalize_official_schedule(alternate, SEASON).set_index(index)
    shared = left.index.intersection(right.index)
    changed = left.loc[shared, columns].compare(right.loc[shared, columns])
    report = {
        "incumbent_only": [f"{gid:010d}" for gid in left.index.difference(right.index)],
        "alternate_only": [f"{gid:010d}" for gid in right.index.difference(left.index)],
        "shared_schedule_differences": {
            f"{gid:010d}": {
                key: {
                    "incumbent": left.at[gid, key].item()
                    if hasattr(left.at[gid, key], "item")
                    else left.at[gid, key],
                    "alternate": right.at[gid, key].item()
                    if hasattr(right.at[gid, key], "item")
                    else right.at[gid, key],
                }
                for key in columns
                if left.at[gid, key] != right.at[gid, key]
            }
            for gid in changed.index
        },
    }
    for label, frame, raw in (("incumbent", left, incumbent), ("alternate", right, alternate)):
        source_time = datetime.fromisoformat(json.loads(raw)["meta"]["time"])
        if source_time.tzinfo is None or source_time > checked:
            raise ValueError("Schedule timestamp is missing a timezone or follows capture")
        final = official_final_rows(frame.reset_index())
        pop = due_population(
            frame.reset_index(), final[[index, "game_date"]].assign(is_final=1), checked
        )
        scores = {
            (f"{row.game_id:010d}", team): (row.game_date, score)
            for row in final.itertuples(index=False)
            for team, score in (
                (row.source_home_team_id, row.home_score),
                (row.source_away_team_id, row.away_score),
            )
        }
        due = set(pop["due_game_ids"])
        found = {
            (row.GAME_ID, row.TEAM_ID): (str(row.GAME_DATE)[:10], row.PTS)
            for row in teams.itertuples(index=False)
            if row.GAME_ID in due
        }
        expected = {key: value for key, value in scores.items() if key[0] in due}
        player_sides = set(
            map(tuple, players.loc[players.GAME_ID.isin(due), ["GAME_ID", "TEAM_ID"]].to_numpy())
        )
        age = (checked - source_time).total_seconds()
        report[label] = {
            "checked_at": checked.isoformat(),
            "nba_source_as_of": source_time.isoformat(),
            "age_seconds": age,
            "expires_at": (source_time + timedelta(hours=MAX_ACTIVE_LAG_HOURS)).isoformat(),
            "age_only_within_24h": age <= MAX_ACTIVE_LAG_HOURS * 3600,
            "scheduled_rows": len(frame),
            "finals": len(final),
            "due_games": len(due),
            "missing_due_finals": pop["missing_due_game_ids"],
            "incumbent_due_team_score_or_side_mismatches": [
                key
                for key in sorted(set(expected) | set(found))
                if expected.get(key) != found.get(key)
            ],
            "incumbent_due_player_side_mismatches": sorted(player_sides ^ expected.keys()),
            "finals_with_tipoff_at_or_after_nba_source_time": [
                {"game_id": f"{row.game_id:010d}", "scheduled_tipoff": row.game_datetime}
                for row in final.itertuples(index=False)
                if datetime.fromisoformat(row.game_datetime) >= source_time
            ],
        }
    return report


def whole_game_logs(raw, family, measure):
    body = json.loads(raw)
    params = body["parameters"]
    leaf, measure_key = params["Period"], params["MeasureType"]
    if (params["SeasonYear"], params["LeagueID"], params["PerMode"], leaf, measure_key) != (
        SEASON,
        "00",
        "Totals",
        None,
        measure,
    ):
        raise ValueError("Unexpected NBA game-log request scope")
    (table,) = body["resultSets"]
    if table["name"] != f"{family.title()}GameLogs":
        raise ValueError("Unexpected NBA game-log response family")
    rows = [dict(zip(table["headers"], row, strict=True)) for row in table["rowSet"]]
    regular = [row for row in rows if row["GAME_ID"].startswith("00226")]
    keys = {(row["GAME_ID"], row["TEAM_ID"], row.get("PLAYER_ID")): row for row in regular}
    if len(keys) != len(regular):
        raise ValueError("Duplicate regular-season game-log key")
    rates = ("AST_PCT", "REB_PCT", "TM_TOV_PCT", "TOV_PCT", "USG_PCT")
    return keys, {
        "nba_endpoint": body["resource"],
        "period_parameter": leaf,
        "season_type_parameter": params["SeasonType"],
        "raw_rows": len(rows),
        "regular_rows": len(regular),
        "regular_games": len({gid for gid, _, _ in keys}),
        "literal_rate_fields": [field for field in rates if field in table["headers"]],
    }


def compare_whole_logs(older, alternate, due, *, separate_basis_fields=()):
    old = {(r["GAME_ID"], r["TEAM_ID"], r.get("PLAYER_ID")): r for r in older.to_dict("records")}
    new = {key: row for key, row in alternate.items() if key[0] in due}
    shared = old.keys() & new.keys()
    fields = {}
    exact_differences = []
    for field in CORE_BOX_SCORE_COLUMNS:
        if shared and field in new[next(iter(shared))] and field in old[next(iter(shared))]:
            difference = [key for key in sorted(shared) if old[key][field] != new[key][field]]
            fields[field] = len(difference)
            if field not in separate_basis_fields:
                exact_differences.extend(
                    dict(
                        game_id=key[0],
                        team_id=key[1],
                        player_id=key[2],
                        field=field,
                        incumbent=old[key][field],
                        alternate=new[key][field],
                    )
                    for key in difference
                )
    return {
        "shared_keys": len(shared),
        "incumbent_only_due_keys": sorted(key for key in old.keys() - new.keys() if key[0] in due),
        "alternate_only_due_keys": sorted(new.keys() - old.keys()),
        "differing_cells": fields,
        "field_differences_except_separate_statistical_bases": exact_differences,
    }


def turnover_split(event_doc, teams, stats):
    actions = [
        action for action in event_doc["game"]["actions"] if action["actionType"] == "Turnover"
    ]
    result = {tid: {"player_action_ids": [], "team_only_action_ids": []} for tid in teams}
    for action in actions:
        tid, pid = action["teamId"], action["personId"]
        if tid in teams and pid == 0:
            target, bucket = tid, "team_only_action_ids"
        elif tid == 0 and pid in teams:
            target, bucket = pid, "team_only_action_ids"
        elif tid in teams and (tid, pid) in stats:
            target, bucket = tid, "player_action_ids"
        else:
            raise ValueError("Turnover event actor fails exact game-side identity")
        result[target][bucket].append(action["actionId"])
    return result


def game_evidence(wrapper, entry, revision, logs):
    game_id = entry["gameId"]
    box, event = wrapper["boxscore"], wrapper["playbyplay"]
    issues = []
    tipoff = datetime.fromisoformat(entry["gameDateTimeUTC"])
    times = {
        key: datetime.fromisoformat(wrapper[key]["meta"]["time"])
        for key in ("playbyplay", "boxscore")
    }
    for key, value in times.items():
        if value.tzinfo is None or value <= tipoff:
            issues.append(f"{key}_source_time_at_or_before_scheduled_tipoff")
    original_box = encoded(box)
    teams = {
        team["teamId"]: team
        for _, team, _, _ in _traditional_teams(Source(game_id, original_box), {game_id: entry})
    }
    stat_rows = {(tid, None): team["statistics"] for tid, team in teams.items()}
    for tid, team in teams.items():
        stat_rows.update({(tid, row["personId"]): row["statistics"] for row in team["players"]})
    proof = {
        "scheduled_tipoff": tipoff.isoformat(),
        "nba_source_as_of": {key: time.isoformat() for key, time in times.items()},
        "source_time_issues": issues,
        "traditional_final_identity_score_and_clocks_pass": True,
        "native_traditional_periods": sorted(wrapper["period_boxscores"]),
        "native_advanced_periods": [],
    }
    try:
        _, credits, result = count_events(encoded(event), original_box)
        if not result.get("period_scores"):
            raise ValueError(result.get("strict_error", "Missing strictly validated scores"))
        proof["event_period_scores"] = result["period_scores"]
    except ValueError as exc:
        credits = None
        proof["event_validation_failure"] = str(exc)
    splits = turnover_split(event, teams, stat_rows)
    fields = []
    names = {value: key for key, value in FIELDS.items()}
    for row in revision.get("fields", []):
        tid, pid, field = (row[name] for name in ("team_id", "player_id", "field"))
        old, new = row["log_revisions"][0]["prior"], row["log_revisions"][-1]["current"]
        alt_box = stat_rows[(tid, pid)][names[field]]
        alt_log = logs["player" if pid else "team"][(game_id, tid, pid)][field]
        credited = (
            None
            if credits is None or not pid
            else [
                (action["action_id"], action["counts"][field.lower()])
                for action in credits
                if (action["team_id"], action["player_id"]) == (tid, pid)
                and field.lower() in action["counts"]
            ]
        )
        event_count = None if credited is None else sum(value for _, value in credited)
        corroborated = (
            not issues
            and credits is not None
            and alt_box == alt_log == new
            and (event_count == new if pid else field != "TOV")
        )
        row_evidence = {
            "team_id": tid,
            "player_id": pid,
            "field": field,
            "incumbent_prior": old,
            "incumbent_current": new,
            "alternate_base_log": alt_log,
            "alternate_traditional": alt_box,
            "alternate_player_event_count": event_count,
            "credited_action_ids": None if credited is None else [aid for aid, _ in credited],
        }
        if not pid and field == "TOV":
            split = splits[tid]
            player_attributed = len(split["player_action_ids"])
            inclusive = player_attributed + len(split["team_only_action_ids"])
            current_player_sum = sum(
                stat["turnovers"]
                for (team, player), stat in stat_rows.items()
                if team == tid and player is not None
            )
            row_evidence["alternate_event_turnover_split"] = split
            row_evidence["alternate_traditional_sum_player_turnovers"] = current_player_sum
            same_basis = (
                alt_box == current_player_sum == player_attributed == new and alt_log == inclusive
            )
            corroborated = not issues and credits is not None and same_basis
            if corroborated:
                row_evidence["basis"] = (
                    "player-attributed; alternate TeamGameLogs is team-inclusive"
                )
        row_evidence["status"] = "corroborated" if corroborated else "unresolved"
        fields.append(row_evidence)
    proof["revision_fields"] = fields
    return proof


def inspect(root, revision, capture_names):
    sources = {}
    incumbent = {
        name: read_snapshot(root, f"incumbent-{name}.json", sources)
        for name in ("schedule", "finder", "players")
    }
    for name, source in (
        ("schedule", "schedule"),
        ("finder", "finder"),
        ("players", "player_logs"),
    ):
        expect = revision["latest_core_sources"][source]
        if (
            sha256(incumbent[name]).hexdigest() != expect["sha256"]
            or git_blob(incumbent[name]) != expect["blob"]
        ):
            raise ValueError("Incumbent original differs from the sealed revision receipt")
    teams, players = _retained_core_frames(SEASON, incumbent["finder"], incumbent["players"])
    captured = json.loads((root / "captures.json").read_bytes())
    schedules = {}
    for name in capture_names:
        raw = read_snapshot(root, name, sources)
        checked = datetime.fromisoformat(captured[name]["checked_at"])
        schedules[name] = schedule_comparison(incumbent["schedule"], raw, checked, teams, players)
    base, log_summaries = {}, {}
    for family in ("team", "player"):
        for measure in ("Base", "Advanced"):
            name = f"{family}_game_logs_{measure.lower()}.json.gz"
            raw = read_snapshot(root, name, sources)
            keys, log_summaries[name] = whole_game_logs(raw, family, measure)
            if measure == "Base":
                base[family] = keys
    first = capture_names[0]
    alternate = gzip.decompress((root / first).read_bytes())
    schedule = normalize_official_schedule(alternate, SEASON)
    final = official_final_rows(schedule)
    due = set(
        due_population(
            schedule,
            final[["game_id", "game_date"]].assign(is_final=1),
            datetime.fromisoformat(captured[first]["checked_at"]),
        )["due_game_ids"]
    )
    game_rows = {
        row["gameId"]: row
        for date in json.loads(alternate)["leagueSchedule"]["gameDates"]
        for row in date["games"]
        if row["gameStatus"] == 3
    }
    games = {}
    for path in sorted(root.glob("0*.json.gz")):
        decoded = read_snapshot(root, path.name, sources)
        gid = path.name.removesuffix(".json.gz")
        games[gid] = game_evidence(
            json.loads(decoded), game_rows[gid], revision["revised_games"].get(gid, {}), base
        )
    states = [field["status"] for game in games.values() for field in game["revision_fields"]]
    if len(states) != sum(len(game["fields"]) for game in revision["revised_games"].values()):
        raise ValueError("Revision cohort is incomplete")
    return {
        "originals": sources,
        "capture_metadata": captured,
        "schedule_comparisons": schedules,
        "whole_game_log_scopes": log_summaries,
        "whole_game_log_comparison": {
            "team": compare_whole_logs(
                teams, base["team"], due, separate_basis_fields=("MIN", "TOV")
            ),
            "player": compare_whole_logs(players, base["player"], due),
        },
        "game_wrappers": games,
        "revised_fields_corroborated": states.count("corroborated"),
        "revised_fields_unresolved": states.count("unresolved"),
        "canonical_period_rows_accepted": 0,
        "production_writes": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("prior_receipt", type=Path)
    parser.add_argument("schedule_files", nargs="+")
    args = parser.parse_args()
    receipt = json.loads(args.prior_receipt.read_bytes())
    result = inspect(args.originals, receipt, args.schedule_files)
    print(json.dumps(result, indent=2, sort_keys=True))
