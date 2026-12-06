"""Replay the retained whole-game minute sources against immutable December 4 v2."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from hashlib import sha1, sha256
from pathlib import Path
from zipfile import ZipFile

CANDIDATE = "qualified-current-core-2026-v2-20261205"
MANIFEST_SHA = "e7197ef1ff629a101af686b2d70618d1cf8f70c7a41de89823e01c1d739b4957"
ARCHIVE_SHA = "68689ef269922083069cd49ab6485febf3261245789426fdc7f85daf7be3e594"
SCHEDULE_SHA = "4b4e18ae50a9268cf31edecf49960abd7133e68a2649c6496165d57d52b4bdea"
INCUMBENT_SCHEDULE_SHA = "3e6d25160c7f9df60dc9eb88039ada420962129ec3ee7be601426c1887932aae"
PERIOD_ARCHIVE_SHA = "3f00e20684617dc33777fe151b61cf5d9dc91da46661c53572c608caf6102aa5"
TEAM_PERIOD_SHA = "b2102bd2eb15fc428bdc605c35505da992ef377b82acd15ccb7dfea5ff3204b0"
WRONG_OT_LABEL = "0022600111"
INCUMBENT_REV = "a5d304f3a8e7e2c432d7cd756809dd3a3a432d19"
INCUMBENT_BLOB = "9c65278fa12f502a372eac04b76597a7cf4d79b9"
INCUMBENT_SHA = "75f5f17008c02feb20024a57fac7df409e99b07ff05f4aae962c67df40dcf3ef"
ALTERNATE_TEAM_SHA = "124e7d7394ef198a3d753ed8940034b69571e239c08eb0735a14212b2289bcd9"
ALTERNATE_PLAYER_SHA = "3ac37f74f24c8461ec1515a768da2aa5b73ae14d9468dfe3991b7dbd9de761e8"
SUFFIX = "2026-27_regular_season.csv"
ALTERNATE = "https://basketball-data.billmill.org/nba/raw/stats/2027"
ABS_SECONDS = Decimal("0.01")


def sha(raw):
    return sha256(raw).hexdigest()


def bounded_members(archive, names):
    assert len(archive.namelist()) == len(set(archive.namelist()))
    result = {}
    for name in names:
        item = archive.getinfo(name)
        assert 0 < item.file_size <= 8_000_000
        result[name] = archive.read(item)
    return result


def read_candidates(base, manifest):
    files = {v["path"]: v for v in manifest["files"]}
    rows = {}
    sources = {}
    for name in ("team_game_stats", "player_game_stats", "games", "schedule"):
        relative = f"raw/{name}/{SUFFIX}"
        path = f"qualified_slices/2026-27_regular_season/{relative}"
        raw = (base / "data" / relative).read_bytes()
        member = files[path]
        assert (len(raw), sha(raw)) == (member["size_bytes"], member["sha256"])
        rows[name] = list(csv.DictReader(raw.decode().splitlines()))
        sources[name] = {"path": path, "size_bytes": len(raw), "sha256": sha(raw)}
    return rows, sources


def json_table(raw, field):
    doc = json.loads(raw, parse_float=Decimal)
    params = doc["parameters"]
    assert params["LeagueID"] == "00" and params["SeasonYear"] == "2026-27"
    assert params["PerMode"] == "Totals" and params["MeasureType"] == "Base"
    (table,) = (t for t in doc["resultSets"] if t["name"] == field)
    assert len(table["headers"]) == len(set(table["headers"]))
    return [
        dict(zip(table["headers"], row, strict=True))
        for row in table["rowSet"]
        if str(row[table["headers"].index("GAME_ID")]).startswith("00226")
    ]


def player_sums(rows, player_ids):
    sums = defaultdict(Decimal)
    counts = Counter()
    keys = set()
    zero_minutes = set()
    for row in rows:
        game = (row["GAME_ID"], int(row["TEAM_ID"]))
        key = (*game, int(row["PLAYER_ID"]))
        assert key not in keys
        keys.add(key)
        seconds = Decimal(row["MIN"]) * 60
        assert seconds.is_finite() and seconds >= 0
        sums[game] += seconds
        if seconds:
            counts[game] += 1
        else:
            zero_minutes.add(key)
    assert keys == player_ids
    return sums, counts, zero_minutes


def schedule_authority(raw, held_finals, expected_sha):
    assert sha(raw) == expected_sha
    doc = json.loads(raw)
    clock = datetime.fromisoformat(doc["meta"]["time"])
    league = doc["leagueSchedule"]
    assert league["seasonYear"] == "2026-27" and league["leagueId"] == "00"
    games = {}
    for day in league["gameDates"]:
        for row in day["games"]:
            gid = row["gameId"]
            if not gid.startswith("00226") or row["gameStatus"] != 3:
                continue
            assert gid not in games and row["postponedStatus"] == "N"
            assert datetime.fromisoformat(row["gameDateTimeUTC"]) < clock
            known = held_finals[gid]
            teams = {}
            for side in ("home", "away"):
                source = row[f"{side}Team"]
                teams[int(source["teamId"])] = {
                    "abbreviation": source["teamTricode"],
                    "points": source["score"],
                }
                assert (source["teamId"], source["score"]) == (
                    int(known[f"source_{side}_team_id"]),
                    int(known[f"{side}_score"]),
                )
            assert known["source_game_status_text"].strip() == row["gameStatusText"].strip()
            assert known["game_date"] == row["gameDateEst"][:10]
            assert datetime.fromisoformat(known["game_datetime"]) == datetime.fromisoformat(
                row["gameDateTimeUTC"]
            )
            status = row["gameStatusText"].strip()
            assert status in ("Final", "Final/OT", "Final/OT2")
            overtime = {"Final": 0, "Final/OT": 1, "Final/OT2": 2}[status]
            games[gid] = (teams, overtime)
    assert set(games) == set(held_finals)
    return games


def corroborate_official_label_exception(path, game, other_schedule):
    assert sha(path.read_bytes()) == PERIOD_ARCHIVE_SHA
    member = f"data/raw/team_game_period_stats/{SUFFIX}"
    with ZipFile(path) as bundle:
        raw = bounded_members(bundle, (member,))[member]
    assert sha(raw) == TEAM_PERIOD_SHA
    sides, schedule_overtime = game
    assert schedule_overtime == other_schedule[1] == 1
    assert sides == other_schedule[0]
    quarters = defaultdict(dict)
    for row in csv.DictReader(raw.decode().splitlines()):
        if row["game_id"].zfill(10) == WRONG_OT_LABEL and row["period_family"] == "quarter":
            assert Decimal(row["minutes"]) == 60
            team, quarter = int(row["team_id"]), int(row["period_value"])
            assert quarter not in quarters[team]
            quarters[team][quarter] = int(row["pts"])
    assert set(quarters) == set(sides)
    for team, values in quarters.items():
        assert set(values) == {1, 2, 3, 4} and sum(values.values()) == sides[team]["points"]
    assert len({v["points"] for v in sides.values()}) == 2
    return {
        "game_id": WRONG_OT_LABEL,
        "common_schedule_label": "Final/OT",
        "clock_overtime_periods": 0,
        "duration_basis": "All minute sources agree; exact Q4 totals are not tied",
        "qualified_quarter_points_by_team": quarters,
        "held_period_archive_sha256": PERIOD_ARCHIVE_SHA,
        "held_team_period_csv_sha256": TEAM_PERIOD_SHA,
    }


def make_receipt(base, archive_file, prior_period_archive):
    manifest_raw = (base / "shared-manifest.json").read_bytes()
    manifest = json.loads(manifest_raw)
    assert sha(manifest_raw) == MANIFEST_SHA and manifest["generation_id"] == CANDIDATE
    rows, core = read_candidates(base, manifest)
    team_rows = {(r["game_id"].zfill(10), int(r["team_id"])): r for r in rows["team_game_stats"]}
    assert len(team_rows) == len(rows["team_game_stats"]) == 654
    pids = {
        (r["game_id"].zfill(10), int(r["team_id"]), int(r["player_id"]))
        for r in rows["player_game_stats"]
    }
    assert len(pids) == len(rows["player_game_stats"]) == 7220
    finals = {r["game_id"].zfill(10): r for r in rows["schedule"] if r["status"] == "Final"}
    assert len(finals) == 327
    assert set(finals) == {r["game_id"].zfill(10) for r in rows["games"]}
    assert {r["schedule_source_sha256"] for r in finals.values()} == {SCHEDULE_SHA}
    assert sha(archive_file.read_bytes()) == ARCHIVE_SHA
    team_member = "alternate/alternate-team-base.json.gz"
    player_member = "alternate/alternate-player-base.json.gz"
    schedule_member = "alternate/alternate-renewed.json.gz"
    incumbent_member = f"cache/objects/{INCUMBENT_SHA}"
    incumbent_schedule = f"cache/objects/{INCUMBENT_SCHEDULE_SHA}"
    with ZipFile(archive_file) as a:
        held = bounded_members(
            a, (team_member, player_member, schedule_member, incumbent_member, incumbent_schedule)
        )
    assert sha(held[team_member]) == ALTERNATE_TEAM_SHA
    assert sha(held[player_member]) == ALTERNATE_PLAYER_SHA
    primary = held[incumbent_member]
    assert sha(primary) == INCUMBENT_SHA
    assert sha1(f"blob {len(primary)}\0".encode() + primary).hexdigest() == INCUMBENT_BLOB
    alt_team = gzip.decompress(held[team_member])
    alt_player = gzip.decompress(held[player_member])
    groups = json_table(alt_team, "TeamGameLogs")
    assert len(groups) == len({(r["GAME_ID"], r["TEAM_ID"]) for r in groups}) == 654
    team_logs = {(r["GAME_ID"], int(r["TEAM_ID"])): r for r in groups}
    assert set(team_logs) == set(team_rows)
    exact_schedule = schedule_authority(
        gzip.decompress(held[schedule_member]), finals, SCHEDULE_SHA
    )
    incumbent_schedule_rows = schedule_authority(
        held[incumbent_schedule], finals, INCUMBENT_SCHEDULE_SHA
    )
    assert exact_schedule == incumbent_schedule_rows
    ot_label_exception = corroborate_official_label_exception(
        prior_period_archive,
        exact_schedule[WRONG_OT_LABEL],
        incumbent_schedule_rows[WRONG_OT_LABEL],
    )
    one, counts, one_zero = player_sums(json_table(primary, "PlayerGameLogs"), pids)
    two, _, two_zero = player_sums(json_table(alt_player, "PlayerGameLogs"), pids)
    assert set(one) == set(two) == set(team_rows)
    base_player_sums = defaultdict(Decimal)
    base_zero = set()
    for row in rows["player_game_stats"]:
        key = (row["game_id"].zfill(10), int(row["team_id"]))
        seconds = Decimal(row["minutes"]) * 60
        base_player_sums[key] += seconds
        if not seconds:
            base_zero.add((*key, int(row["player_id"])))
    assert one_zero == two_zero == base_zero == {("0022600309", 1610612740, 201599)}

    side_checks, replacements = [], []
    delta = Counter()
    expected_replacement_games = set()
    for key, base_team in sorted(team_rows.items()):
        game, team = key
        sides, schedule_overtime = exact_schedule[game]
        overtime = 0 if game == WRONG_OT_LABEL else schedule_overtime
        game_source = sides[team]
        assert set(sides) == {team, int(base_team["opponent_team_id"])}
        assert team_logs[key]["PTS"] == game_source["points"] == int(base_team["pts"])
        assert (
            team_logs[key]["TEAM_ABBREVIATION"]
            == (base_team["team_abbr"])
            == game_source["abbreviation"]
        )
        old = int(base_team["minutes"])
        actual = 240 + 25 * overtime
        clock = Decimal(team_logs[key]["MIN"])
        assert clock == 48 + 5 * overtime and actual == clock * 5
        assert all(
            abs(seconds - actual * 60) <= ABS_SECONDS
            for seconds in (
                one[key],
                two[key],
                base_player_sums[key],
            )
        )
        side_checks.append(
            {
                "game_id": game,
                "team_id": team,
                "team_abbr": base_team["team_abbr"],
                "game_date": base_team["game_date"],
                "points": int(base_team["pts"]),
                "incumbent_player_seconds_sum": str(one[key]),
                "alternate_player_seconds_sum": str(two[key]),
                "held_player_seconds_sum": str(base_player_sums[key]),
                "positive_player_count": counts[key],
                "native_game_elapsed_minutes": int(clock),
                "schedule_label_overtime_periods": schedule_overtime,
                "corroborated_overtime_periods": overtime,
                "base_team_minutes": old,
                "qualified_team_minutes": actual,
            }
        )
        if old != actual:
            replacements.append(
                {
                    "game_id": game,
                    "team_id": team,
                    "old_minutes": old,
                    "new_minutes": actual,
                }
            )
            expected_replacement_games.add(game)
            delta[actual - old] += 1

    assert len(replacements) == 356 and len(expected_replacement_games) == 257
    assert delta == {-3: 7, -2: 33, -1: 154, 1: 132, 2: 28, 3: 2}
    assert [r for r in replacements if r["game_id"] in ("0022601202", "0022601203")] == []
    bodies = {
        "incumbent_player_game_logs": {
            "member": incumbent_member,
            "sha256": INCUMBENT_SHA,
            "git_blob_sha": INCUMBENT_BLOB,
            "revision": INCUMBENT_REV,
            "source_url": "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/"
            f"{INCUMBENT_REV}/nba_stats/json/playergamelogs/2027/regular-season_base_totals.json",
        },
        "alternate_team_game_logs": {
            "member": team_member,
            "gzip_sha256": ALTERNATE_TEAM_SHA,
            "decoded_sha256": sha(alt_team),
            "source_url": f"{ALTERNATE}/team_game_logs_base.json.gz",
        },
        "alternate_player_game_logs": {
            "member": player_member,
            "gzip_sha256": ALTERNATE_PLAYER_SHA,
            "decoded_sha256": sha(alt_player),
            "source_url": f"{ALTERNATE}/player_game_logs_base.json.gz",
        },
    }
    return {
        "schema_version": 1,
        "base_generation": CANDIDATE,
        "base_shared_manifest_sha256": MANIFEST_SHA,
        "through": "2026-12-04",
        "final_games": 327,
        "all_sides": 654,
        "replacement_sides": len(replacements),
        "games_with_replacements": len(expected_replacement_games),
        "source_archive_sha256": ARCHIVE_SHA,
        "official_schedule_sha256": SCHEDULE_SHA,
        "source_bodies": bodies,
        "immutable_base_data_files": core,
        "meanings": {
            "team_minutes": "Sum of five on-court slots across elapsed game time",
            "native_clock_minutes": "Game elapsed time shared across the two team sides",
            "player_clock_abs_tolerance_seconds": str(ABS_SECONDS),
            "overtime_counts": "Official schedule Final/OT and Final/OT2 corroborate elapsed time",
            "other_fields": "Only team minutes differ in this reconciliation",
        },
        "isolated_schedule_status_disagreement": ot_label_exception,
        "counts": {
            "duration_counts_games": {"48": 313, "53": 13, "58": 1},
            "player_log_keys": len(pids),
            "zero_minute_player_keys": sorted(base_zero),
            "signed_new_minus_old_minute_counts": dict(sorted(delta.items())),
            "only_whole_game_team_minutes_replaced": True,
        },
        "side_checks": side_checks,
        "replacements": replacements,
        "production_writes": 0,
    }


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("base", type=Path)
    cmd.add_argument("archive", type=Path)
    cmd.add_argument("prior_period_archive", type=Path)
    args = cmd.parse_args()
    print(
        json.dumps(
            make_receipt(args.base, args.archive, args.prior_period_archive),
            indent=2,
            sort_keys=True,
        )
    )
