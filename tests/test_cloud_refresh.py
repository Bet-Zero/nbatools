"""Freshness failure containment, separate from real NBA source acceptance."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
import pytest

from tools.cloud_refresh import (
    CORE_BOX_SCORE_COLUMNS,
    RetainedSchedule,
    _read_retained_schedule,
    acquire_mirror_core,
    compare_mirror_core,
    main,
    mirror_supplement_plan,
    plan,
    prepare,
)
from tools.readiness_refresh import SourceCache, git_blob


def test_plan_is_offline_and_contains_canonical_stages():
    result = plan("2025-26")
    stages = result["stages"]
    assert (
        stages.index("pull_games")
        < stages.index("validate_raw")
        < stages.index("build_game_features")
        < stages.index("update_manifest")
    )
    assert result["automatic_refresh"] is False and result["production_publication"] is False
    with pytest.raises(ValueError):
        plan("2025-27")


@pytest.mark.parametrize("age_hours,wrong_side", [(24, False), (26, False), (24, True)])
def test_mirror_core_checks_exact_sides_and_schedule_age(
    tmp_path, monkeypatch, age_hours, wrong_side
):
    from nbatools.commands.pipeline.official_schedule import normalize_official_schedule

    archive_path = (
        Path(__file__).resolve().parents[1]
        / "working/nba-tools-completion-program/source-evidence/w9-current-281-20261129"
        / "current-core-286-originals.zip"
    )
    cache = SourceCache(tmp_path / "cache")
    revision = "a" * 40
    paths = {
        "scheduleleaguev2": "scheduleleaguev2/2027.json",
        "leaguegamefinder": "leaguegamefinder/2027/regular-season.json",
        "playergamelogs": "playergamelogs/2027/regular-season_base_totals.json",
    }
    entries = {}
    with ZipFile(archive_path) as archive:
        for family, suffix in paths.items():
            path = "nba_stats/json/" + suffix
            raw = archive.read(family + ".json")
            blob = git_blob(raw)
            cache.import_mirror(raw, path=path, blob=blob, revision=revision, provenance={})
            entries[family] = [{"path": path, "sha": blob, "size": len(raw)}]
        source_time = datetime.fromisoformat(
            json.loads(archive.read("scheduleleaguev2.json"))["meta"]["time"]
        )

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz):
            return (source_time + timedelta(hours=age_hours)).astimezone(tz)

    def retained_inventory(selected_revision, *, cache, core_only):
        assert selected_revision == revision and core_only
        return {"revision": revision, "entries": entries}

    monkeypatch.setattr("tools.cloud_refresh.datetime", FrozenClock)
    monkeypatch.setattr("tools.cloud_refresh.discover_mirror", retained_inventory)
    if wrong_side:

        def other_confirmed_matchup(raw, season):
            schedule = normalize_official_schedule(raw, season)
            game = schedule.game_id.eq(22600001)
            prior = schedule.loc[game, "source_away_team_id"].item()
            schedule.loc[game, "source_away_team_id"] = 1610612747
            for field in ("team_a_id", "team_b_id"):
                schedule.loc[game & schedule[field].eq(prior), field] = 1610612747
            return schedule

        monkeypatch.setattr(
            "tools.cloud_refresh.normalize_official_schedule", other_confirmed_matchup
        )

    def forbidden_fetch(*args, **kwargs):
        pytest.fail("Unchanged pin requested another source body")

    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", forbidden_fetch)
    work = tmp_path / "run"
    observed = acquire_mirror_core(cache.root, work, revision=revision, core_only=True)
    assert observed["state"] == "core_observed"
    assert observed["acquisition"]["completed"] == 0
    assert observed["schedule_age_seconds"] == age_hours * 3600
    assert observed["schedule_within_freshness_target"] is (age_hours == 24)
    assert ("0022600001" in observed["missing_team_or_player_sides"]) is wrong_side
    assert observed["production_writes"] == 0
    assert observed == json.loads((work / "core-observation.json").read_bytes())
    assert (work / "schedule.csv").is_file() and (work / "games.csv").is_file()


@pytest.mark.parametrize("source_offset_seconds", [-3600, 0, 1])
def test_retained_schedule_source_time_must_follow_reported_final_tipoffs(
    tmp_path, source_offset_seconds
):
    archive_path = (
        Path(__file__).resolve().parents[1]
        / "working/nba-tools-completion-program/source-evidence/w9-current-281-20261129"
        / "current-core-286-originals.zip"
    )
    with ZipFile(archive_path) as archive:
        document = json.loads(archive.read("scheduleleaguev2.json"))
    finals = [
        game
        for date in document["leagueSchedule"]["gameDates"]
        for game in date["games"]
        if game["gameId"].startswith("00226") and game["gameStatus"] == 3
    ]
    for field in ("gameDateTimeUTC", "gameDateTimeEst"):
        earlier = datetime.fromisoformat(finals[0][field])
        finals[0][field] = earlier.replace(microsecond=250_000).isoformat()
    latest_tipoff = max(datetime.fromisoformat(game["gameDateTimeUTC"]) for game in finals)
    source_time = latest_tipoff + timedelta(seconds=source_offset_seconds)
    document["meta"]["time"] = source_time.isoformat()
    raw = json.dumps(document).encode()
    cache = SourceCache(tmp_path / "cache")
    revision = "a" * 40
    blob = git_blob(raw)
    cache.import_mirror(
        raw,
        path="nba_stats/json/scheduleleaguev2/2027.json",
        blob=blob,
        revision=revision,
        provenance={},
    )
    selected = RetainedSchedule(cache.root, revision, blob)
    checked_at = latest_tipoff + timedelta(hours=6)
    if source_offset_seconds > 0:
        retained, receipt = _read_retained_schedule(selected, "2026-27", checked_at=checked_at)
        assert retained == raw and receipt["source_as_of"] == source_time.isoformat()
    else:
        with pytest.raises(ValueError, match="source time does not follow"):
            _read_retained_schedule(selected, "2026-27", checked_at=checked_at)


def test_interrupted_mirror_core_stops_before_discovery(tmp_path, monkeypatch):
    cache = SourceCache(tmp_path / "cache")
    cache.data["attempts"]["interrupted-body"] = {"state": "started"}
    cache.save()

    def unexpected_discovery(*args, **kwargs):
        pytest.fail("Unresolved interrupted transfer must stop before new network requests")

    monkeypatch.setattr("tools.cloud_refresh.discover_mirror", unexpected_discovery)
    work = tmp_path / "run"
    observed = acquire_mirror_core(cache.root, work)
    assert observed["state"] == "failed" and observed["error_type"] == "ValueError"
    assert observed["production_writes"] == 0
    assert observed == json.loads((work / "core-observation.json").read_bytes())
    assert {path.name for path in work.iterdir()} == {"core-observation.json"}


@pytest.mark.parametrize("requested_core_only", [False, True])
def test_mirror_core_cli_preserves_broad_default_and_supports_core_only(
    monkeypatch, requested_core_only
):
    def acquire(cache, work, *, revision, core_only):
        assert (cache, work, revision) == (Path("cache"), Path("run"), "a" * 40)
        assert core_only is requested_core_only
        return {"state": "core_observed"}

    argv = [
        "cloud_refresh",
        "mirror-core",
        "--cache",
        "cache",
        "--work",
        "run",
        "--revision",
        "a" * 40,
    ]
    if requested_core_only:
        argv.append("--core-only")
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr("tools.cloud_refresh.acquire_mirror_core", acquire)
    main()


def test_core_comparison_preserves_late_changes_missing_keys_and_original_order(
    tmp_path, monkeypatch
):
    cache = SourceCache(tmp_path / "cache")
    revisions = {}
    for label, revision, clock in (
        ("old", "a" * 40, "2026-11-28T11:00:00+00:00"),
        ("new", "b" * 40, "2026-11-28T12:00:00+00:00"),
    ):
        work = tmp_path / label
        work.mkdir()
        inventory = json.dumps({"revision": revision, "revision_committed_at": clock}).encode()
        (work / "inventory.json").write_bytes(inventory)
        observation = {
            "state": "core_observed",
            "mirror_revision": revision,
            "inventory_sha256": sha256(inventory).hexdigest(),
            "games_due": {"checked_at": clock, "missing_due_game_ids": []},
            "sources": {"schedule": {"checked_at": clock, "source_as_of": clock}},
            "missing_team_or_player_sides": [],
        }
        (work / "core-observation.json").write_text(json.dumps(observation))
        stats = dict.fromkeys(CORE_BOX_SCORE_COLUMNS, 1)
        teams = pd.DataFrame([{**stats, "GAME_ID": "0022600001", "TEAM_ID": 1}])
        players = teams.assign(PLAYER_ID=10)
        if label == "old":
            players = pd.concat([players, teams.assign(PLAYER_ID=11)], ignore_index=True)
        else:
            teams.loc[0, "TOV"] = 0
            players.loc[0, "STL"] = float("nan")
            players = pd.concat([players, teams.assign(PLAYER_ID=12)], ignore_index=True)
        revisions[revision] = (observation, None, None, teams, players)
    monkeypatch.setattr(
        "tools.cloud_refresh._inspect_mirror_core",
        lambda cache, inventory, **kwargs: revisions[inventory["revision"]],
    )
    before, after = (tmp_path / label for label in ("old", "new"))
    receipt = compare_mirror_core(cache.root, before, after)
    assert receipt["reconciliation_required"] and receipt["production_writes"] == 0
    assert receipt["comparison"]["team"]["changed_prior_rows"][0]["fields"] == {
        "TOV": {"prior": 1, "current": 0}
    }
    assert receipt["comparison"]["player"] == {
        "retained_keys": 1,
        "added_keys": 1,
        "removed_keys": [{"GAME_ID": "0022600001", "TEAM_ID": 1, "PLAYER_ID": 11}],
        "changed_prior_rows": [
            {
                "GAME_ID": "0022600001",
                "TEAM_ID": 1,
                "PLAYER_ID": 10,
                "fields": {"STL": {"prior": 1, "current": None}},
            }
        ],
    }
    assert not compare_mirror_core(cache.root, after, after)["reconciliation_required"]
    with pytest.raises(ValueError, match="out of order"):
        compare_mirror_core(cache.root, after, before)
    path = after / "core-observation.json"
    invalid = json.loads(path.read_bytes())
    invalid["sources"] = {"schedule": {}}
    path.write_text(json.dumps(invalid))
    with pytest.raises(ValueError, match="complete retained source replay"):
        compare_mirror_core(cache.root, before, after)


def test_core_comparison_cli_keeps_existing_output_bytes(tmp_path, monkeypatch):
    output = tmp_path / "comparison.json"
    monkeypatch.setattr("tools.cloud_refresh.compare_mirror_core", lambda *args: {"sample": True})
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_refresh",
            "mirror-core-compare",
            "--cache",
            "source-cache",
            "--previous-work",
            "old",
            "--current-work",
            "new",
            "--output",
            str(output),
        ],
    )
    main()
    original = output.read_bytes()
    main()
    assert output.read_bytes() == original
    monkeypatch.setattr("tools.cloud_refresh.compare_mirror_core", lambda *args: {"changed": True})
    with pytest.raises(ValueError, match="different retained bytes"):
        main()
    assert output.read_bytes() == original


def test_supplement_plan_keeps_new_keys_changed_roles_and_unindexed_games_visible(
    tmp_path, monkeypatch
):
    cache = SourceCache(tmp_path / "cache")
    core = tmp_path / "core"
    core.mkdir()
    revision = "a" * 40
    inputs = {
        "schedule": "nba_stats/json/scheduleleaguev2/2027.json",
        "finder": "nba_stats/json/leaguegamefinder/2027/regular-season.json",
        "player_logs": "nba_stats/json/playergamelogs/2027/regular-season_base_totals.json",
    }
    pins = {}
    for name, path in inputs.items():
        raw = b"{}"
        blob = git_blob(raw)
        cache.import_mirror(raw, path=path, blob=blob, revision=revision, provenance={})
        pins[name] = {
            "blob": blob,
            "path": path,
            "revision": revision,
            "sha256": sha256(raw).hexdigest(),
        }
    due = [f"00226{i:05d}" for i in range(1, 5)]
    rows = [
        (gid, team, player)
        for gid in due
        for team in (1610612737, 1610612738)
        for player in range(team * 10, team * 10 + 5)
    ]
    players = pd.DataFrame(rows, columns=["GAME_ID", "TEAM_ID", "PLAYER_ID"])
    old_roles = players.rename(columns=str.lower).copy()
    old_roles = old_roles.drop(index=10)  # One current player key in game two was not retained.
    roles = tmp_path / "roles.csv"
    old_roles.assign(
        starter_flag=1, role_source_trusted=1, season="2026-27", season_type="Regular Season"
    ).to_csv(roles, index=False)
    core_receipt = core / "core-observation.json"
    observed = {
        "state": "core_observed",
        "mirror_revision": revision,
        "sources": pins,
        "games_due": {
            "checked_at": "2026-11-28T12:00:00+00:00",
            "due_game_ids": due,
            "missing_due_game_ids": [],
        },
        "missing_team_or_player_sides": [],
    }
    monkeypatch.setattr(
        "tools.cloud_refresh._inspect_mirror_core",
        lambda *args, **kwargs: (observed, None, None, None, players),
    )
    paths = [f"nba_stats/json/boxscoretraditionalv3/2027/{gid}.json" for gid in due]
    entries = {
        name: []
        for name in (
            "commonteamroster",
            "leaguedashplayerstats",
            "leaguedashteamstats",
            "leaguestandingsv3",
        )
    }
    entries["boxscoretraditionalv3"] = [
        {"path": path, "sha": digest * 40, "size": 31}
        for path, digest in zip(paths[:3], ["c", "c", "d"], strict=True)
    ]
    for pin in pins.values():
        endpoint = pin["path"].split("/")[2]
        entries[endpoint] = [{"path": pin["path"], "sha": pin["blob"], "size": 2}]
    inventory = core / "inventory.json"
    inventory.write_text(json.dumps({"revision": revision, "entries": entries}))
    observed["inventory_sha256"] = sha256(inventory.read_bytes()).hexdigest()
    core_receipt.write_text(json.dumps(observed))
    prior = tmp_path / "prior.json"
    prior.write_text(
        json.dumps(
            {
                "revision": "b" * 40,
                "entries": {
                    "boxscoretraditionalv3": [
                        {**item, "sha": "c" * 40} for item in entries["boxscoretraditionalv3"]
                    ]
                },
            }
        )
    )
    evidence = tmp_path / "role-evidence.json"
    evidence.write_text(
        json.dumps(
            {
                "qualification": "verified_player_starter_roles",
                "season": "2026-27",
                "season_type": "Regular Season",
                "mirror_revision": "b" * 40,
                "mirror_inventory_sha256": sha256(prior.read_bytes()).hexdigest(),
                "starter_roles_sha256": sha256(roles.read_bytes()).hexdigest(),
                "verified_game_ids": due[:3],
            }
        )
    )
    receipt = mirror_supplement_plan(cache.root, core, prior, roles, evidence)
    assert receipt["role_rows_reusable_pending_validation"] == [due[0]]
    assert [job["path"] for job in receipt["mirror"]["jobs"]] == paths[1:3]
    assert receipt["role_inputs_missing_from_mirror"] == [due[3]]
    assert receipt["production_writes"] == 0

    def forbidden_discovery(*args, **kwargs):
        pytest.fail("Offline supplement planning must not perform source discovery")

    monkeypatch.setattr("tools.cloud_refresh.discover_mirror", forbidden_discovery)
    broad_inventory = inventory.read_bytes()
    core_entries = {
        pin["path"].split("/")[2]: entries[pin["path"].split("/")[2]] for pin in pins.values()
    }
    inventory.write_text(json.dumps({"revision": revision, "entries": core_entries}))
    core_receipt.write_text(
        json.dumps(observed | {"inventory_sha256": sha256(inventory.read_bytes()).hexdigest()})
    )
    with pytest.raises(ValueError, match="mirror-core without --core-only"):
        mirror_supplement_plan(cache.root, core, prior, roles, evidence)
    inventory.write_bytes(broad_inventory)

    core_receipt.write_text(
        json.dumps(observed | {"games_due": observed["games_due"] | {"due_game_ids": due[:-1]}})
    )
    with pytest.raises(ValueError, match="exact retained source replay"):
        mirror_supplement_plan(cache.root, core, prior, roles, evidence)
    core_receipt.write_text(json.dumps(observed))
    with inventory.open("a") as output:
        output.write("\n")
    with pytest.raises(ValueError, match="complete pinned core"):
        mirror_supplement_plan(cache.root, core, prior, roles, evidence)
    roles.write_text(roles.read_text() + "\n")
    with pytest.raises(ValueError, match="differ from verified evidence"):
        mirror_supplement_plan(cache.root, core, prior, roles, evidence)


@pytest.mark.parametrize("failure", ["timeout", "failed", "skipped", "partial"])
def test_failed_refresh_preserves_backup_and_never_prepares_candidate(
    tmp_path, monkeypatch, failure
):
    from tests.test_cloud_backup import make_backup

    output, receipt, _ = make_backup(tmp_path)
    archive = output / "generation.zip"
    original = archive.read_bytes()
    work = tmp_path / "refresh"

    def pipeline(args, *, cwd, env, **kwargs):
        assert cwd == work
        assert env["DATA_SOURCE"] == "local"
        assert not any(k.startswith("R2_") or k == "NBATOOLS_DATA_GENERATION" for k in env)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, 1)
        stages = [{"name": name, "status": "success"} for name in plan("2025-26")["stages"]]
        if failure == "partial":
            stages = stages[:-1]
        else:
            stages[0]["status"] = failure
        (cwd / "pipeline-result.json").write_text(json.dumps({"stages": stages}))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("tools.cloud_refresh.subprocess.run", pipeline)
    result = prepare(archive, output / "backup-receipt.json", work, season="2025-26")
    assert result["state"] == "failed" and result["candidate"] is None
    assert archive.read_bytes() == original
    assert not (work / "candidate").exists()
    assert json.loads((work / "refresh-attempt.json").read_text())["production_writes"] == 0


def test_corrupt_backup_writes_failure_receipt_before_any_acquisition(tmp_path):
    from tests.test_cloud_backup import make_backup

    output, _, _ = make_backup(tmp_path)
    archive = output / "generation.zip"
    archive.write_bytes(archive.read_bytes() + b"bad")
    result = prepare(archive, output / "backup-receipt.json", tmp_path / "attempt")
    assert result["state"] == "failed" and result["candidate"] is None
    assert result["error_type"] == "ValueError"
    assert (tmp_path / "attempt/refresh-attempt.json").exists()
    assert not (tmp_path / "attempt/pipeline-result.json").exists()


@pytest.mark.parametrize("data_changes", [False, True])
def test_preparation_only_emits_a_bound_shared_plan_for_data_changes(
    tmp_path, monkeypatch, data_changes
):
    from nbatools.generation_manifest import MANIFEST_PATH, parse_generation_files
    from tests.test_cloud_backup import make_backup

    backup, base, _ = make_backup(tmp_path)
    work = tmp_path / "refresh"
    new_path = "raw/next_sample.csv"
    new_body = b"value\n43\n"
    stages = plan("2025-26")["stages"]

    def pipeline(args, *, cwd, **kwargs):
        assert cwd == work
        data = work / "data"
        (data / "metadata/last_refresh.json").write_text('{"success": true}')
        if data_changes:
            (data / new_path).write_bytes(new_body)
            receipt = data / "metadata/dataset_manifests/test_regular_season.json"
            document = json.loads(receipt.read_bytes())
            document["datasets"].append(
                {
                    **document["datasets"][0],
                    "name": "next_sample",
                    "path": "data/" + new_path,
                    "file_sha256": sha256(new_body).hexdigest(),
                }
            )
            receipt.write_text(json.dumps(document))
        (cwd / "pipeline-result.json").write_text(
            json.dumps(
                {
                    "stages": [{"name": name, "status": "success"} for name in stages],
                    "current_through": "2026-04-12",
                }
            )
        )
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("tools.cloud_refresh.subprocess.run", pipeline)
    result = prepare(
        backup / "generation.zip", backup / "backup-receipt.json", work, season="2025-26"
    )
    assert result["base_manifest_sha256"] == base["manifest_sha256"]
    assert result["current_through"] == "2026-04-12" and result["production_writes"] == 0
    if not data_changes:
        assert result["state"] == "unchanged_no_writes" and result["candidate"] is None
        assert result["changed_data_files"] == []
        assert not any(work.glob("candidate*"))
        assert not (work / "reuse-manifest.json").exists()
        return

    assert result["state"] == "prepared_no_writes"
    assert result["changed_data_files"] == [new_path]
    with (work / "candidate" / MANIFEST_PATH).open() as handle:
        standalone = json.load(handle)
    assert standalone["schema_version"] == 1
    raw = (work / "reuse-manifest.json").read_bytes()
    reuse = result["object_reuse"]
    assert reuse["reuse_manifest_sha256"] == sha256(raw).hexdigest()
    assert (
        reuse["standalone_manifest_sha256"]
        == sha256((work / "candidate" / MANIFEST_PATH).read_bytes()).hexdigest()
    )
    entries = parse_generation_files(json.loads(raw), result["candidate"])
    assert entries["raw/sample.csv"].storage_generation == "backup-test"
    assert entries[new_path].storage_generation is None
    own = [item for item in entries.values() if item.storage_generation is None]
    assert reuse["planned_candidate_puts"] == len(own) + 1
    assert reuse["planned_candidate_write_bytes"] == sum(item.size_bytes for item in own) + len(raw)


@pytest.mark.parametrize("empty_pin", [None, "revision", "blob"])
def test_cli_distinguishes_omitted_schedule_from_empty_pins(tmp_path, empty_pin):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "attempt"
    command = [
        sys.executable,
        "-m",
        "tools.cloud_refresh",
        "run",
        str(tmp_path / "generation.zip"),
        str(tmp_path / "backup-receipt.json"),
        "--work",
        str(work),
        "--season",
        "2026-27",
    ]
    if empty_pin is not None:
        command.extend(
            (
                "--schedule-cache",
                str(tmp_path / "source-cache"),
                "--schedule-revision",
                "" if empty_pin == "revision" else "a" * 40,
                "--schedule-blob",
                "" if empty_pin == "blob" else "b" * 40,
            )
        )
    # The missing backup receipt prevents source access even if the CLI falls back.
    result = subprocess.run(
        command,
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root / "src")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report == json.loads((work / "refresh-attempt.json").read_text())
    assert report["candidate"] is None
    assert report["failure"] == (
        "Restore or preparation failed; no validated candidate prepared"
        if empty_pin is None
        else "Retained schedule verification failed before acquisition"
    )
    assert not (work / "pipeline-result.json").exists()


@pytest.mark.parametrize("core_inputs", [False, True])
def test_manual_refresh_uses_exact_retained_official_schedule_revision(
    tmp_path, monkeypatch, core_inputs
):
    from nbatools.commands.pipeline import (
        orchestrator,
        pull_game_period_stats,
        pull_games,
        pull_player_game_starter_roles,
        pull_player_game_stats,
        pull_player_season_advanced,
        pull_rosters,
        pull_schedule,
        pull_standings_snapshots,
        pull_team_game_stats,
        pull_team_season_advanced,
    )
    from tests.test_cloud_backup import make_backup

    evidence = (
        Path(__file__).resolve().parents[1] / "working/nba-tools-completion-program/source-evidence"
    )
    current = evidence / "core-live-current-20261107/current-originals.zip"
    earlier = evidence / ("rollover-2026-27/count-credit-20261104/freshness-timing-originals.zip")
    previous_receipt = json.loads(
        earlier.with_name("freshness-timing-acquisition.json").read_bytes()
    )
    assert sha256(current.read_bytes()).hexdigest() == (
        "411435a52ba299441e06cc0af50bfd4e31da7e853d0dc2cd03fe197e13a695dd"
    )
    assert sha256(earlier.read_bytes()).hexdigest() == previous_receipt["archive_sha256"]
    with ZipFile(current) as archive:
        raw = archive.read("schedule-current.json")
        receipt = json.loads(archive.read("schedule-current-receipt.json"))
        core = [
            archive.read("leaguegamefinder-current.json"),
            archive.read("playergamelogs-current.json"),
        ]
    with ZipFile(earlier) as archive:
        older_raw = archive.read("fresh-schedule.json")
    assert sha256(raw).hexdigest() == receipt["source"]["sha256"]
    assert git_blob(raw) == receipt["git_blob_sha"]
    older_pin = next(
        item for item in previous_receipt["files"] if item["file"] == "fresh-schedule.json"
    )
    assert git_blob(older_raw) == older_pin["git_blob"]

    cache = SourceCache(tmp_path / "sources")
    archive_path = "nba_stats/json/scheduleleaguev2/2027.json"
    cache.import_mirror(
        raw,
        path=archive_path,
        blob=receipt["git_blob_sha"],
        revision="a" * 40,
        provenance={"classification": "controlled first binding for the same original"},
    )
    cache.import_mirror(
        raw,
        path=archive_path,
        blob=receipt["git_blob_sha"],
        revision=receipt["revision"],
        provenance=receipt["source"],
    )
    cache.import_mirror(
        older_raw,
        path=archive_path,
        blob=older_pin["git_blob"],
        revision=previous_receipt["revision"],
        provenance=older_pin,
    )
    blobs = []
    if core_inputs:
        for source, path in zip(
            core,
            (
                "nba_stats/json/leaguegamefinder/2027/regular-season.json",
                "nba_stats/json/playergamelogs/2027/regular-season_base_totals.json",
            ),
            strict=True,
        ):
            blob = git_blob(source)
            cache.import_mirror(
                source, path=path, blob=blob, revision=receipt["revision"], provenance={}
            )
            blobs.append(blob)
    selected_source = RetainedSchedule(
        cache.root, receipt["revision"], receipt["git_blob_sha"], *blobs
    )
    ledger_before = cache.path.read_bytes()

    backup, _, _ = make_backup(tmp_path)
    archive, backup_receipt = backup / "generation.zip", backup / "backup-receipt.json"
    fetched = []

    def forbidden_fetch(*args, **kwargs):
        fetched.append((args, kwargs))
        raise AssertionError("Retained schedule must use no schedule transport")

    monkeypatch.setattr(pull_schedule, "fetch_schedule", forbidden_fetch)
    for module in (
        pull_rosters,
        pull_player_game_starter_roles,
        pull_game_period_stats,
        pull_standings_snapshots,
        pull_team_season_advanced,
        pull_player_season_advanced,
    ):
        monkeypatch.setattr(module, "run", lambda *args: None)
    for module, fetch in (
        (pull_games, "fetch_games"),
        (pull_team_game_stats, "fetch_team_game_logs"),
        (pull_player_game_stats, "fetch_player_game_logs"),
    ):
        if core_inputs:
            monkeypatch.setattr(module, fetch, forbidden_fetch)
        else:
            monkeypatch.setattr(module, "run", lambda *args: None)
    monkeypatch.setattr(
        orchestrator,
        "_validate_stage",
        lambda *args: orchestrator.StageResult(
            name="validate_raw",
            status=orchestrator.StageStatus.FAILED,
            error="Held isolated schedule has no complete current stats",
            duration_ms=1,
        ),
    )
    process_calls = []

    def run_pipeline(args, *, cwd, env, **kwargs):
        process_calls.append(args)
        assert env["DATA_SOURCE"] == "local" and len(args) == (10 if core_inputs else 6)
        with monkeypatch.context() as child:
            child.chdir(cwd)
            child.setattr(sys, "argv", ["-c", *args[3:]])
            if cwd.name == "altered":
                offset, label = (6, "team Finder") if core_inputs else (4, "schedule")
                Path(args[offset]).write_bytes(b"changed after verification")
                with pytest.raises(ValueError, match=f"Retained {label} body changed"):
                    exec(args[2], {})
                return subprocess.CompletedProcess(args, 1)
            exec(args[2], {})
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("tools.cloud_refresh.subprocess.run", run_pipeline)
    bad = prepare(
        archive,
        backup_receipt,
        tmp_path / "mixed",
        season="2026-27",
        schedule=RetainedSchedule(cache.root, receipt["revision"], older_pin["git_blob"]),
    )
    assert bad["failure"] == "Retained schedule verification failed before acquisition"
    assert not (tmp_path / "mixed/data").exists() and not process_calls
    if core_inputs:
        swapped_core = prepare(
            archive,
            backup_receipt,
            tmp_path / "swapped-core",
            season="2026-27",
            schedule=RetainedSchedule(
                cache.root, receipt["revision"], receipt["git_blob_sha"], *reversed(blobs)
            ),
        )
        assert swapped_core["failure"] == "Retained core verification failed before acquisition"
        assert not (tmp_path / "swapped-core/data").exists() and not process_calls

    work = tmp_path / "selected"
    good = prepare(
        archive,
        backup_receipt,
        work,
        season="2026-27",
        schedule=selected_source,
    )
    selected = good["retained_schedule"]
    assert selected["revision"] == receipt["revision"]
    assert selected["blob"] == receipt["git_blob_sha"]
    assert selected["scheduled_rows"] == 1206 and selected["reported_finals"] == 123
    assert selected["source_as_of"] == "2026-11-06T08:00:09.090000+00:00"
    assert (work / "retained-schedule-original.json").read_bytes() == raw
    schedule_csv = work / "data/raw/schedule/2026-27_regular_season.csv"
    assert len(schedule_csv.read_text().splitlines()) == 1207
    assert selected["sha256"].encode() in schedule_csv.read_bytes()
    if core_inputs:
        assert list(good["retained_core"]) == ["finder", "player_logs"]
        for dataset, count in (
            ("games", 123),
            ("team_game_stats", 246),
            ("player_game_stats", 2781),
        ):
            output = work / "data/raw" / dataset / "2026-27_regular_season.csv"
            assert len(output.read_text().splitlines()) == count + 1
    assert good["candidate"] is None and good["state"] == "failed"
    altered = prepare(
        archive,
        backup_receipt,
        tmp_path / "altered",
        season="2026-27",
        schedule=selected_source,
    )
    assert altered["state"] == "failed" and altered["candidate"] is None
    assert not (tmp_path / "altered/pipeline-result.json").exists()
    assert len(process_calls) == 2 and not fetched
    assert cache.path.read_bytes() == ledger_before
