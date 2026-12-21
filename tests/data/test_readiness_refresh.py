"""Incremental transport planning is distinct from statistical acceptance."""

import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
import requests

from tools.cloud_nba_archive import fetch_capture
from tools.readiness_refresh import (
    CURRENT_FILES,
    MIRROR_FILES,
    MIRROR_RANGE_PATH,
    PERIOD_EVIDENCE_ENDPOINTS,
    SourceCache,
    _mirror_metadata,
    direct_delta,
    discover_mirror,
    due_population,
    git_blob,
    identity,
    mirror_delta,
    period_count,
    period_evidence_plan,
    stage_mirror,
    traditional_blobs,
)


def schedule():
    return pd.DataFrame(
        [
            {
                "game_id": "0022600001",
                "game_date": "2026-11-02",
                "game_datetime": "2026-11-03T00:00:00Z",
            },
            {
                "game_id": "0022600002",
                "game_date": "2026-11-03",
                "game_datetime": "2026-11-04T00:00:01Z",
            },
        ]
    )


def games():
    return pd.DataFrame(columns=["game_id", "game_date", "is_final"])


def test_due_population_retains_exact_inclusive_24_hour_policy():
    first = due_population(schedule(), games(), datetime(2026, 11, 4, tzinfo=UTC))
    assert first["due_game_ids"] == ["0022600001"]
    later = due_population(schedule(), games(), datetime(2026, 11, 5, 0, 0, 1, tzinfo=UTC))
    assert later["due_game_ids"] == ["0022600001", "0022600002"]
    assert later["lag_hours"] == 24
    malformed = schedule()
    malformed.loc[0, "game_datetime"] = "2026-11-04T00:00:00Z"
    with pytest.raises(ValueError, match="unknown"):
        due_population(malformed, games(), datetime(2026, 11, 5, tzinfo=UTC))
    with pytest.raises(ValueError, match="timezone"):
        due_population(schedule(), games(), datetime(2026, 11, 5))


def test_incremental_periods_reuse_identity_not_filename_and_keep_unknown_ot(tmp_path):
    cache = SourceCache(tmp_path)
    initial = direct_delta(cache, ["0022600128"], period_counts={"0022600128": 5})
    assert len(initial["jobs"]) == 14
    old = initial["jobs"][0]
    cache.data["direct"][identity(old)] = {"job": {**old, "source_file": "renamed.json"}}
    changed = direct_delta(cache, ["0022600128"], period_counts={"0022600128": 5})
    assert len(changed["jobs"]) == 13
    assert old not in changed["jobs"]
    assert len([j for j in changed["jobs"] if j["parameters"]["StartPeriod"] == 5]) == 2
    unresolved = direct_delta(cache, ["0022600111"])
    assert len(unresolved["jobs"]) == 12
    assert unresolved["period_population_unresolved"] == ["0022600111"]
    assert unresolved["statistical_acceptance"] is False


def test_period_arrays_root_ambiguity_does_not_drop_overtime():
    box = {
        "gameId": "0022600111",
        "period": 5,
        "homeTeam": {"periods": [{"period": n} for n in range(1, 5)]},
        "awayTeam": {"periods": [{"period": n} for n in range(1, 5)]},
    }
    with pytest.raises(ValueError, match="ambiguous"):
        period_count({"boxScoreSummary": box}, "0022600111")
    box["period"] = 4
    assert period_count({"boxScoreSummary": box}, "0022600111") == 4
    with pytest.raises(ValueError, match="identity"):
        period_count({"boxScoreSummary": box}, "0022600128")


def inventory(raw=b'{"retained":true}'):
    path = "nba_stats/json/boxscoresummaryv3/2027/0022600001.json"
    return {
        "revision": "a" * 40,
        "entries": {"summaries": [{"path": path, "sha": git_blob(raw), "size": len(raw)}]},
    }, path


def test_mirror_discovery_pins_tree_reuses_blobs_and_excludes_other_leaves(tmp_path, monkeypatch):
    responses = {}
    requests_seen = []
    raw = b"an archive original"

    def tree(entries):
        sha = f"{len(responses):040x}"
        responses[f"git/trees/{sha}"] = {"sha": sha, "truncated": False, "tree": entries}
        return {"sha": sha, "type": "tree"}

    def blob(path):
        return {
            "path": path,
            "sha": git_blob(raw),
            "size": len(raw),
            "type": "blob",
            "mode": "100644",
        }

    endpoints = {name: [file, "playoffs.json"] for name, file in MIRROR_FILES.items()}
    for name, files in CURRENT_FILES.items():
        if name not in endpoints:
            endpoints[name] = [*files, "playoffs.json"]
    endpoints["commonteamroster"] = ["1610612737.json"]
    endpoints["boxscoretraditionalv3"] = ["0022600001.json", "0042600001.json"]
    endpoints["boxscoresummaryv3"] = ["0022600001.json"]
    endpoints["playbyplayv3"] = ["0022600001.json"]
    endpoints["gamerotation"] = ["0022600001.json"]
    source = []
    for endpoint, files in endpoints.items():
        leaves = tree([blob(file) for file in files])
        branch = (
            leaves
            if endpoint in {"scheduleleaguev2", "playerindex"}
            else tree([{"path": "2027", **leaves}])
        )
        source.append({"path": endpoint, **branch})
    archives = tree([{"path": "json", **tree(source)}])
    root = tree([{"path": "nba_stats", **archives}])
    revision = "b" * 40
    commit = {
        "sha": revision,
        "commit": {"tree": root, "committer": {"date": "2026-11-29T13:13:14Z"}},
    }
    responses["commits?per_page=1"] = [commit]
    responses[f"git/commits/{revision}"] = {"sha": revision, **commit["commit"]}

    def metadata(resource):
        requests_seen.append(resource)
        return responses[resource]

    monkeypatch.setattr("tools.readiness_refresh._mirror_metadata", metadata)

    latest = discover_mirror()
    assert len(requests_seen) == 19
    requests_seen.clear()
    core = discover_mirror(revision, core_only=True)
    assert requests_seen[0] == f"git/commits/{revision}"
    assert len(requests_seen) == 9
    core_endpoints = ("scheduleleaguev2", "leaguegamefinder", "playergamelogs")
    assert core == {**latest, "entries": {key: latest["entries"][key] for key in core_endpoints}}
    with pytest.raises(ValueError, match="cannot include supplemental"):
        discover_mirror(revision, core_only=True, include_summaries=True)
    assert len(requests_seen) == 9

    current = discover_mirror(revision, current=True)
    assert set(current["entries"]) == set(CURRENT_FILES)
    assert traditional_blobs(revision) == {"0022600001": git_blob(raw)}
    jobs = mirror_delta(SourceCache(tmp_path / "current"), current, ["0022600001"])["jobs"]
    assert {row["path"] for row in jobs if "teamgamelogs" in row["path"]} == {
        "nba_stats/json/teamgamelogs/2027/regular-season_base_totals.json",
        "nba_stats/json/teamgamelogs/2027/regular-season_advanced_totals.json",
    }
    assert any(row["path"] == "nba_stats/json/playerindex/2027.json" for row in jobs)
    assert all("playoffs" not in row["path"] for row in jobs)
    assert {row["path"].split("/")[2] for row in jobs} == set(CURRENT_FILES)
    with pytest.raises(ValueError, match="cannot include other"):
        discover_mirror(revision, current=True, core_only=True)

    pinned = discover_mirror(revision, include_summaries=True)
    assert latest == {**pinned, "entries": {k: pinned["entries"][k] for k in latest["entries"]}}
    assert pinned["entries"]["playergamelogs"] == [
        {
            "path": "nba_stats/json/playergamelogs/2027/regular-season_base_totals.json",
            "sha": git_blob(raw),
            "size": len(raw),
        }
    ]
    assert [row["path"] for row in pinned["entries"]["boxscoretraditionalv3"]] == [
        "nba_stats/json/boxscoretraditionalv3/2027/0022600001.json"
    ]
    assert pinned["entries"]["boxscoresummaryv3"][0]["path"].endswith("0022600001.json")
    period_inventory = discover_mirror(revision, include_period_evidence=True)
    assert set(period_inventory["entries"]) - set(pinned["entries"]) == {
        "playbyplayv3",
        "gamerotation",
    }
    assert pinned["production_writes"] == 0
    cache = SourceCache(tmp_path)
    path = pinned["entries"]["playergamelogs"][0]["path"]
    cache.import_mirror(raw, path=path, blob=git_blob(raw), revision="c" * 40, provenance={})
    assert discover_mirror(revision, cache=cache)["new_cached_revision_bindings"] == 1
    cache = SourceCache(tmp_path)
    record = cache.mirror_record(path=path, blob=git_blob(raw), revision=revision)
    assert record["provenance"]["basis"] == "github_git_tree"
    assert cache.read(record) == raw
    assert discover_mirror(revision, cache=cache)["new_cached_revision_bindings"] == 0
    responses[f"git/trees/{root['sha']}"]["truncated"] = True
    with pytest.raises(ValueError, match="completeness"):
        discover_mirror(revision, core_only=True)


def test_period_plan_requires_exact_bound_game_and_reuses_prior_original(tmp_path):
    cache = SourceCache(tmp_path)
    gid = "0022600001"
    revision = "a" * 40
    raw = b"retained exact body"
    blob = git_blob(raw)
    templates = {
        endpoint: [
            {"path": f"nba_stats/json/{endpoint}/2027/{game}.json", "sha": blob, "size": len(raw)}
            for game in (gid, "0022600002")
        ]
        for endpoint in PERIOD_EVIDENCE_ENDPOINTS
    }
    manifest = {"revision": revision, "entries": templates}
    exemplar = templates["boxscoretraditionalv3"][0]
    cache.import_mirror(raw, path=exemplar["path"], blob=blob, revision=revision, provenance={})
    plan = period_evidence_plan(cache, manifest, [gid])
    assert plan["game_ids"] == [gid] and plan["canonical_period_rows_accepted"] == 0
    jobs = plan["mirror"]["jobs"]
    assert len(jobs) == 3 and all(row["path"].endswith(f"/{gid}.json") for row in jobs)
    with pytest.raises(ValueError, match="lacks an exact"):
        period_evidence_plan(cache, manifest, ["0022600003"])
    with pytest.raises(ValueError, match="unique"):
        period_evidence_plan(cache, manifest, [gid, gid])


def test_job_token_is_scoped_to_project_metadata_only(monkeypatch, tmp_path):
    calls = []

    def send(adapter, request, *args, **kwargs):
        calls.append((request.url, request.headers.get("Authorization")))
        response = requests.Response()
        response.status_code = 200
        response.raw = io.BytesIO(b"[{}]")
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setenv("GITHUB_TOKEN", "test-only")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Bet-Zero/nbatools")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    _mirror_metadata("commits?per_page=1")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    revision = "a" * 40
    for resource in ("commits?per_page=1", f"git/trees/{revision}", f"git/commits/{revision}"):
        assert _mirror_metadata(resource) == [{}]
    with pytest.raises(ValueError, match="metadata resource"):
        _mirror_metadata("../other")
    fetch_capture("box.json", tmp_path / "box.json", revision, direct_200=True)
    monkeypatch.setenv("GITHUB_REPOSITORY", "other/fork")
    _mirror_metadata("commits?per_page=1")
    assert len(calls) == 6
    assert all(
        url.startswith("https://api.github.com/repos/sportsdataverse/hoopR-nba-stats-raw/")
        and auth == "Bearer test-only"
        for url, auth in calls[1:4]
    )
    assert calls[4][0].startswith("https://raw.githubusercontent.com/")
    assert all(calls[i][1] is None for i in (0, 4, 5))


def test_mirror_metadata_rejects_redirect_without_reading_the_body(monkeypatch):
    def unexpected_read(*args, **kwargs):
        pytest.fail("Redirect body must not be read")

    def send(adapter, request, *args, **kwargs):
        response = requests.Response()
        response.status_code = 302
        response.url = request.url
        response.headers["Location"] = "/redirected"
        response.raw = io.BytesIO(b"untrusted redirect body")
        response.iter_content = unexpected_read
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    with pytest.raises(ValueError, match="direct HTTP 200"):
        _mirror_metadata("commits?per_page=1")


def test_archive_blob_reuse_survives_changed_revision_and_detects_corruption(tmp_path):
    cache = SourceCache(tmp_path)
    raw = b'{"retained":true}'
    index, path = inventory(raw)
    assert len(mirror_delta(cache, index, ["0022600001"])["jobs"]) == 1
    cache.import_mirror(raw, path=path, blob=git_blob(raw), revision="a" * 40, provenance={})
    index["revision"] = "b" * 40
    assert mirror_delta(cache, index, ["0022600001"])["jobs"] == []
    cache = SourceCache(tmp_path)
    (cache.objects / hashlib.sha256(raw).hexdigest()).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="changed"):
        SourceCache(tmp_path)


def test_mirror_plan_coalesces_duplicate_rows_and_rejects_conflicting_blobs(tmp_path):
    cache = SourceCache(tmp_path)
    index, _ = inventory()
    entry = index["entries"]["summaries"][0]
    index["entries"]["duplicate"] = [entry]
    plan = mirror_delta(cache, index, ["0022600001", "0022600001"])
    assert plan["planned_requests"] == 1
    assert plan["planned_response_bytes"] == entry["size"]
    assert plan["reused_originals"] == 0
    assert mirror_delta(cache, index, ["0022600001"], core_only=True)["planned_requests"] == 0
    index["entries"]["duplicate"] = [{**entry, "sha": "b" * 40}]
    with pytest.raises(ValueError, match="Conflicting entries"):
        mirror_delta(cache, index, ["0022600001"])


def test_current_roster_archive_leaves_share_the_bounded_intake(tmp_path, monkeypatch):
    cache = SourceCache(tmp_path / "cache")
    raw = b'{"resultSets":[]}'
    revision = "a" * 40
    blob = git_blob(raw)
    path = "nba_stats/json/commonteamroster/2027/1610612737.json"
    paths = [
        path,
        path.replace("2027", "2026"),
        path.replace("1610612737", "not-a-team"),
    ]
    index = {
        "revision": revision,
        "entries": {"rosters": [{"path": value, "sha": blob, "size": len(raw)} for value in paths]},
    }
    assert mirror_delta(cache, index, [])["jobs"] == [
        {"path": path, "blob": blob, "bytes": len(raw), "revision": revision}
    ]
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "roster.json").write_bytes(raw)
    source = {
        "file": "roster.json",
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "path": path,
        "sha": blob,
    }
    manifest = tmp_path / "sources.json"
    manifest.write_text(json.dumps({"revision": revision, "files": [source]}))
    plan = mirror_delta(cache, index, [])
    assert cache.import_mirror_manifest(manifest, sources)["reused_originals"] == 1
    cache = SourceCache(cache.root)
    assert cache.read(cache.mirror_record(path=path, blob=blob, revision=revision)) == raw
    assert mirror_delta(cache, index, [])["jobs"] == []

    def fail_fetch(*args):
        pytest.fail("Retained roster should not be fetched again")

    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", fail_fetch)
    assert stage_mirror(cache, plan)["completed"] == 0


def test_mirror_retains_verified_revisions_without_copying_or_selecting_other_blobs(tmp_path):
    raw = b'{"retained":true}'
    changed = b'{"retained":false}'
    _, path = inventory(raw)
    blob, changed_blob = git_blob(raw), git_blob(changed)
    old_revision, new_revision, correction_revision = "a" * 40, "b" * 40, "c" * 40
    older_proof = {"capture": "original"}
    cache = SourceCache(tmp_path / "cache")
    cache.import_mirror(raw, path=path, blob=blob, revision=old_revision, provenance=older_proof)
    # This ledger starts with the original one-record schema for a path/blob.
    assert "revision_provenance" not in cache.data["mirror"][f"{path}:{blob}"]
    cache = SourceCache(cache.root)
    assert (
        cache.mirror_record(path=path, blob=blob, revision=old_revision)["provenance"]
        == older_proof
    )
    assert cache.mirror_record(path=path, blob=blob, revision=new_revision) is None

    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "original.json").write_bytes(raw)
    new_proof = {
        "file": "original.json",
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "path": path,
        "sha": blob,
    }
    manifest = tmp_path / "sources.json"
    manifest.write_text(json.dumps({"revision": new_revision, "files": [new_proof]}))
    assert cache.import_mirror_manifest(manifest, sources)["reused_originals"] == 1
    cache.import_mirror(
        changed,
        path=path,
        blob=changed_blob,
        revision=correction_revision,
        provenance={"capture": "correction"},
    )
    ledger_after = cache.path.read_bytes()
    # Replaying an older receipt cannot replace any existing capture provenance.
    cache.import_mirror(
        raw, path=path, blob=blob, revision=old_revision, provenance={"capture": "old replay"}
    )
    assert cache.path.read_bytes() == ledger_after
    cache = SourceCache(cache.root)
    for revision, proof in ((old_revision, older_proof), (new_revision, new_proof)):
        result = cache.mirror_record(path=path, blob=blob, revision=revision)
        assert result["revision"] == revision and result["provenance"] == proof
        assert cache.read(result) == raw
    assert (
        cache.read(cache.mirror_record(path=path, blob=changed_blob, revision=correction_revision))
        == changed
    )
    assert cache.mirror_record(path=path, blob=blob, revision=correction_revision) is None
    assert cache.mirror_record(path=path, blob=changed_blob, revision=new_revision) is None
    assert len(list(cache.objects.iterdir())) == 2


def test_interrupted_retained_body_write_can_reimport_same_capture(tmp_path, monkeypatch):
    raw = b'{"retained":true}'
    _, path = inventory(raw)
    cache = SourceCache(tmp_path)
    final = cache.objects / hashlib.sha256(raw).hexdigest()
    real_open = Path.open

    def interrupt_body_write(file, mode="r", *args, **kwargs):
        if mode in {"xb", "wb"} and (
            file == final or file.parent.name.startswith(".retained-source-")
        ):
            with real_open(file, mode, *args, **kwargs) as output:
                output.write(raw[:1])
            raise OSError("injected interruption during source write")
        return real_open(file, mode, *args, **kwargs)

    capture = dict(path=path, blob=git_blob(raw), revision="a" * 40, provenance={})
    with monkeypatch.context() as failure:
        failure.setattr(Path, "open", interrupt_body_write)
        with pytest.raises(OSError, match="injected interruption"):
            cache.import_mirror(raw, **capture)

    assert not final.exists() and not cache.path.exists()
    cache = SourceCache(tmp_path)
    cache.import_mirror(raw, **capture)
    restored = SourceCache(tmp_path)
    assert restored.read(restored.data["mirror"][path + ":" + git_blob(raw)]) == raw


def test_staging_fails_fast_preserves_original_and_never_retries(tmp_path, monkeypatch):
    cache = SourceCache(tmp_path)
    index, _ = inventory()
    plan = mirror_delta(cache, index, ["0022600001"])
    calls = []

    def bad_fetch(path, destination, revision, **options):
        calls.append(path)
        destination.write_bytes(b"bad")
        raise ValueError("diagnosed source failure")

    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", bad_fetch)
    with pytest.raises(ValueError, match="diagnosed"):
        stage_mirror(cache, plan)
    assert len(calls) == 1
    assert next(tmp_path.glob("*.original")).read_bytes() == b"bad"
    with pytest.raises(ValueError, match="diagnosis"):
        stage_mirror(SourceCache(tmp_path), plan)
    assert len(calls) == 1
    assert json.loads((tmp_path / "ledger.json").read_bytes())["production_writes"] == 0


def test_staging_budget_and_pinned_blob_are_checked_before_acceptance(tmp_path, monkeypatch):
    cache = SourceCache(tmp_path)
    raw = b'{"retained":true}'
    index, _ = inventory(raw)
    plan = mirror_delta(cache, index, ["0022600001"])
    with pytest.raises(ValueError, match="finite"):
        stage_mirror(cache, plan, max_bytes=1)
    calls = []

    def fetch(path, destination, revision, *, direct_200, max_body_bytes):
        assert direct_200 and max_body_bytes == len(raw)
        calls.append(path)
        destination.write_bytes(raw)
        return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}

    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", fetch)
    assert stage_mirror(cache, plan)["completed"] == 1
    assert not list(tmp_path.glob("*.original"))
    assert stage_mirror(SourceCache(tmp_path), plan)["completed"] == 0
    assert len(calls) == 1


@pytest.mark.parametrize("malformed_size", [True, 1.5, "17"])
def test_staging_invalid_sizes_never_start_an_attempt(tmp_path, monkeypatch, malformed_size):
    cache = SourceCache(tmp_path)
    index, _ = inventory()
    plan = mirror_delta(cache, index, ["0022600001"])
    plan["jobs"][0]["bytes"] = malformed_size

    def unexpected_fetch(*args, **kwargs):
        pytest.fail("Invalid plan started a request")

    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", unexpected_fetch)
    with pytest.raises(ValueError, match="Invalid pinned archive job"):
        stage_mirror(cache, plan)
    index["entries"]["summaries"][0]["size"] = malformed_size
    with pytest.raises(ValueError, match="Invalid bounded archive inventory"):
        mirror_delta(cache, index, ["0022600001"])
    assert not cache.path.exists() and not cache.unresolved_transport_blocks()


def test_large_player_log_uses_two_bounded_reads_and_reopens_exactly(tmp_path, monkeypatch):
    raw = b"first---last"
    revision = "a" * 40
    blob = git_blob(raw)
    cache = SourceCache(tmp_path)
    inventory = {
        "revision": revision,
        "entries": {"playerlog": {"path": MIRROR_RANGE_PATH, "sha": blob, "size": len(raw)}},
    }
    calls = []

    def fetch(path, destination, revision, *, max_body_bytes, byte_range):
        start, end, total = byte_range
        assert path == MIRROR_RANGE_PATH and total == len(raw)
        piece = raw[start : end + 1]
        assert len(piece) == max_body_bytes <= 8
        calls.append(byte_range)
        destination.write_bytes(piece)
        return {"sha256": hashlib.sha256(piece).hexdigest(), "bytes": len(piece)}

    monkeypatch.setattr("tools.readiness_refresh.MAX_CAPTURE_BYTES", 8)
    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", fetch)
    plan = mirror_delta(cache, inventory, [])
    assert plan["planned_requests"] == 2 and plan["planned_response_bytes"] == len(raw)
    with pytest.raises(ValueError, match="finite run bounds"):
        stage_mirror(cache, plan, max_requests=1)
    assert stage_mirror(cache, plan, max_seconds=50)["state"] == "elapsed_limit"
    assert not calls and not cache.path.exists()
    assert stage_mirror(cache, plan)["completed"] == 1
    assert calls == [(0, 7, 12), (8, 11, 12)]
    assert [path.stat().st_size for path in sorted(cache.objects.iterdir())] in ([8, 4], [4, 8])
    reopened = SourceCache(cache.root)
    record = reopened.mirror_record(path=MIRROR_RANGE_PATH, blob=blob, revision=revision)
    assert reopened.read(record) == raw
    assert mirror_delta(reopened, inventory, [])["planned_requests"] == 0
    assert stage_mirror(reopened, plan)["completed"] == 0
    (cache.objects / record["parts"][1]["sha256"]).write_bytes(b"bad!")
    with pytest.raises(ValueError, match="Retained original changed"):
        SourceCache(cache.root)


def test_large_player_log_quarantines_first_part_after_second_request_fails(tmp_path, monkeypatch):
    raw = b"first---last"
    cache = SourceCache(tmp_path)
    archive = {
        "revision": "a" * 40,
        "entries": {
            "playerlog": {"path": MIRROR_RANGE_PATH, "sha": git_blob(raw), "size": len(raw)}
        },
    }
    calls = []

    def fetch(path, destination, revision, *, max_body_bytes, byte_range):
        start, end, _ = byte_range
        calls.append(start)
        if start:
            raise ValueError("Archive returned a different content range")
        destination.write_bytes(raw[start : end + 1])
        return {}

    monkeypatch.setattr("tools.readiness_refresh.MAX_CAPTURE_BYTES", 8)
    monkeypatch.setattr("tools.readiness_refresh.fetch_capture", fetch)
    plan = mirror_delta(cache, archive, [])
    with pytest.raises(ValueError, match="different content range"):
        stage_mirror(cache, plan)
    assert calls == [0, 8]
    assert next(tmp_path.glob("*.original.0")).read_bytes() == raw[:8]
    assert not list(cache.objects.iterdir())
    with pytest.raises(ValueError, match="explicit cloud diagnosis"):
        stage_mirror(SourceCache(cache.root), plan)
    assert calls == [0, 8]


def portable_schedule(ids=("0022600001",), *, period=4):
    return {
        "leagueSchedule": {
            "seasonYear": "2026-27",
            "leagueId": "00",
            "gameDates": [
                {
                    "games": [
                        {
                            "gameId": gid,
                            "gameStatus": 3,
                            "gameDateEst": "2026-10-20T00:00:00Z",
                            "gameDateTimeUTC": "2026-10-21T00:00:00Z",
                        }
                        for gid in ids
                    ]
                }
            ],
        }
    }


def test_portable_due_policy_matches_canonical_including_future_games():
    from tools.readiness_refresh_laptop import schedule_due

    document = portable_schedule(("0022600001", "0022600002"))
    document["leagueSchedule"]["gameDates"][0]["games"][1].update(
        gameDateEst="2026-11-03T00:00:00Z", gameDateTimeUTC="2026-11-04T00:00:01Z"
    )
    now = datetime(2026, 11, 5, 0, 0, 1, tzinfo=UTC)
    canonical = pd.DataFrame(
        [
            {
                "game_id": g["gameId"],
                "game_date": g["gameDateEst"][:10],
                "game_datetime": g["gameDateTimeUTC"],
            }
            for g in document["leagueSchedule"]["gameDates"][0]["games"]
        ]
    )
    assert schedule_due(document, now) == due_population(canonical, games(), now)["due_game_ids"]
    document["leagueSchedule"]["gameDates"][0]["games"][0]["gameDateEst"] = "2026-10-21"
    with pytest.raises(ValueError, match="disagree"):
        schedule_due(document, now)


def runtime_seed(document):
    import base64

    raw = json.dumps(document).encode()
    return {
        "successes": {},
        "schedule": {"blob": git_blob(raw), "body_base64": base64.b64encode(raw).decode()},
        "summaries": {"0022600001": {"blob": "b" * 40, "periods": 4}},
        "base_generation": "preserved-base",
        "base_manifest_sha256": "c" * 64,
    }


def test_reusable_launcher_first_capture_reentry_and_evolving_due_population(tmp_path, monkeypatch):
    from tests.data.test_collect_rollover_readiness_laptop import fake_client
    from tools import readiness_refresh_laptop as runtime

    document = portable_schedule()
    seed = runtime_seed(document)
    summaries = {"0022600001.json": {"sha": "b" * 40}}

    def discover(self):
        return "a" * 40, {"sha": seed["schedule"]["blob"]}, summaries

    def body(self, revision, path, entry):
        if "scheduleleague" in path:
            return document
        return {
            "boxScoreSummary": {
                "gameId": "0022600002",
                "period": 5,
                "homeTeam": {"periods": [{"period": n} for n in range(1, 6)]},
                "awayTeam": {"periods": [{"period": n} for n in range(1, 6)]},
            }
        }

    monkeypatch.setattr(runtime.ArchiveSession, "discover", discover)
    monkeypatch.setattr(runtime.ArchiveSession, "body", body)
    calls, _ = fake_client(monkeypatch, [b'{"original":true}'] * 26)
    first = runtime.execute(tmp_path / "persistent", seed)
    assert first["state"] == "transport_complete"
    assert len(calls) == 12
    assert len(runtime.retained_successes(tmp_path / "persistent", seed)) == 12
    second = runtime.execute(tmp_path / "persistent", seed)
    assert second["state"] == "no_missing_direct_requests"
    assert len(calls) == 12
    document["leagueSchedule"]["gameDates"][0]["games"].append(
        portable_schedule(("0022600002",))["leagueSchedule"]["gameDates"][0]["games"][0]
    )
    summaries["0022600002.json"] = {"sha": "d" * 40}
    third = runtime.execute(tmp_path / "persistent", seed)
    assert third["state"] == "transport_complete"
    assert len(calls) == 26
    assert third["selected_game_ids"] == ["0022600002"]
    assert len([j for j in third["jobs"] if j["parameters"]["StartPeriod"] == 5]) == 2
    import zipfile

    with zipfile.ZipFile(tmp_path / "persistent/current-run.zip") as z:
        assert len([n for n in z.namelist() if n.endswith("collection.zip")]) == 1
        receipt = json.loads(z.read(next(n for n in z.namelist() if n.endswith("receipt.json"))))
        assert receipt["production_writes"] == 0 and receipt["statistical_acceptance"] is False


def test_reusable_bundle_is_standalone_and_seeds_every_prior_success(tmp_path):
    import zipfile

    from tools.readiness_refresh import build_reusable_bundle

    cache = SourceCache(tmp_path / "cache")
    raw = json.dumps(portable_schedule()).encode()
    target = tmp_path / "owner.zip"
    binding = build_reusable_bundle(
        cache,
        target,
        schedule_raw=raw,
        schedule_blob=git_blob(raw),
        summaries={},
        base_generation="base",
        base_manifest_sha256="f" * 64,
    )
    assert binding["seed_successes"] == 0
    with zipfile.ZipFile(target) as z:
        source = z.read("run_capture.py").decode()
        namespace = {"__name__": "not_main", "__file__": str(tmp_path / "run_capture.py")}
        exec(compile(source, "run_capture.py", "exec"), namespace)
        assert namespace["SEED"]["base_generation"] == "base"
        assert namespace["MAX_GAMES"] == 40 and namespace["MAX_DIRECT"] == 500
        assert "from tools." not in source[source.index("SEED = json.loads") :].split(
            "MIRROR =", 1
        )[0].replace(
            "from tools.collect_rollover_readiness_laptop import collect, validate_request", ""
        )
        assert "readiness-refresh/current-run.zip" in z.read("Run Capture.command").decode()


def test_missing_archive_summary_discovers_ot_in_same_invocation_without_retry(
    tmp_path, monkeypatch
):
    from tests.data.test_collect_rollover_readiness_laptop import fake_client
    from tools import readiness_refresh_laptop as runtime

    document = portable_schedule()
    seed = runtime_seed(document)
    monkeypatch.setattr(
        runtime.ArchiveSession,
        "discover",
        lambda self: ("a" * 40, {"sha": seed["schedule"]["blob"]}, {}),
    )
    monkeypatch.setattr(runtime.ArchiveSession, "body", lambda *args: document)
    summary = {
        "boxScoreSummary": {
            "gameId": "0022600001",
            "period": 5,
            "homeTeam": {"periods": [{"period": n} for n in range(1, 6)]},
            "awayTeam": {"periods": [{"period": n} for n in range(1, 6)]},
        }
    }
    calls, _ = fake_client(
        monkeypatch, [json.dumps(summary).encode()] + [b'{"original":true}'] * 14
    )
    first = runtime.execute(tmp_path / "persistent", seed)
    assert first["state"] == "transport_complete"
    assert len(calls) == 15
    assert first["period_population_unresolved"] == []
    assert len(first["jobs"]) == 15
    second = runtime.execute(tmp_path / "persistent", seed)
    assert second["state"] == "no_missing_direct_requests"
    assert len(calls) == 15


def test_reusable_failure_exports_original_and_reentry_makes_zero_requests(tmp_path, monkeypatch):
    import zipfile

    from tests.data.test_collect_rollover_readiness_laptop import fake_client
    from tools import readiness_refresh_laptop as runtime

    document = portable_schedule()
    seed = runtime_seed(document)
    discovers = []

    def discover(self):
        discovers.append(True)
        return "a" * 40, {"sha": seed["schedule"]["blob"]}, {"0022600001.json": {"sha": "b" * 40}}

    monkeypatch.setattr(runtime.ArchiveSession, "discover", discover)
    monkeypatch.setattr(runtime.ArchiveSession, "body", lambda *args: document)
    calls, _ = fake_client(monkeypatch, [b'{"original":true}'] * 2, "403")
    first = runtime.execute(tmp_path / "persistent", seed)
    assert first["state"] == "failed_preserve_output_do_not_retry"
    assert len(calls) == 2
    second = runtime.execute(tmp_path / "persistent", seed)
    assert second["state"] == "failed_preserve_output_do_not_retry"
    assert len(calls) == 2 and len(discovers) == 1
    with zipfile.ZipFile(tmp_path / "persistent/current-run.zip") as z:
        assert any(name.endswith("acquisition.json") for name in z.namelist())
        assert any(name.endswith("_q1.json") for name in z.namelist())


def test_all_three_retained_captures_seed_exact_1121_successes_offline(tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    evidence = root / "data/reference/sources/rollover-2026-27"
    archives = [
        (
            "q1-laptop-capture",
            "ab6618b4b0da9ddd3f262547832718544d74de7cf24d67f4b7901cb9081ef88d",
            2,
        ),
        (
            "partial-capture-20261103",
            "03ee634189d3f245badbd0baadc60ddaeac4b9efd978c5d2bd62d02aa7d4ceb3",
            602,
        ),
        (
            "recovery-capture-20261104",
            "7eb2f30f0afa7806fd2e7a7bca98c1a42c1b3d480134c226f577f99f1415bf17",
            517,
        ),
    ]
    cache = SourceCache(tmp_path / "cache")
    for directory, digest, count in archives:
        assert (
            cache.import_collection(evidence / directory / "collection.zip", digest)[
                "successful_sources"
            ]
            == count
        )
    assert len(cache.data["direct"]) == 1121
    assert len(cache.data["direct_attempts"]) == 1  # Historical timeout remains recorded.
    assert cache.unresolved_direct_attempts() == {}  # Its reviewed recovery already succeeded.
    restored = SourceCache(tmp_path / "cache")
    assert len(restored.data["direct"]) == 1121
    for directory, digest, _ in archives:
        restored.import_collection(evidence / directory / "collection.zip", digest)
    assert len(restored.data["direct"]) == 1121


def test_failed_archive_discovery_is_not_implicitly_retried(tmp_path, monkeypatch):
    from tools import readiness_refresh_laptop as runtime

    seed = runtime_seed(portable_schedule())
    calls = []

    def fail(self):
        calls.append(True)
        raise ValueError("Controlled diagnosed metadata failure")

    monkeypatch.setattr(runtime.ArchiveSession, "discover", fail)
    first = runtime.execute(tmp_path / "persistent", seed)
    second = runtime.execute(tmp_path / "persistent", seed)
    assert first["state"] == second["state"] == "failed_preserve_output_do_not_retry"
    assert len(calls) == 1


def test_portable_current_schedule_matches_exact_canonical_107_game_population():
    import zipfile
    from pathlib import Path

    from nbatools.pipeline.official_schedule import normalize_official_schedule
    from tools.readiness_refresh_laptop import schedule_due

    archive = (
        Path(__file__).resolve().parents[2] / "data/reference/sources/rollover-2026-27/"
        "recovery-capture-20261104/supplementary-sources.zip"
    )
    with zipfile.ZipFile(archive) as z:
        raw = z.read("schedule-current.json")
    now = datetime(2026, 11, 4, 3, 56, 53, tzinfo=UTC)
    expected = due_population(normalize_official_schedule(raw, "2026-27"), games(), now)
    assert schedule_due(json.loads(raw), now) == expected["due_game_ids"]
    assert len(expected["due_game_ids"]) == 107


def test_failed_cloud_attempt_is_embedded_and_blocks_portable_transport(tmp_path, monkeypatch):
    import zipfile

    from tests.data.test_readiness_refresh_import import digest, run_files
    from tools.readiness_refresh import build_reusable_bundle, identity

    _, calls, output, report = run_files(tmp_path, monkeypatch, failure=True)
    cache = SourceCache(tmp_path / "cache")
    raw_zip = (output / "collection.zip").read_bytes()
    cache.import_collection(output / "collection.zip", digest(raw_zip))
    schedule_raw = json.dumps(portable_schedule()).encode()
    target = tmp_path / "owner.zip"
    build_reusable_bundle(
        cache,
        target,
        schedule_raw=schedule_raw,
        schedule_blob=git_blob(schedule_raw),
        summaries={},
        base_generation="base",
        base_manifest_sha256="f" * 64,
    )
    with zipfile.ZipFile(target) as z:
        namespace = {"__name__": "not_main", "__file__": str(tmp_path / "run_capture.py")}
        exec(compile(z.read("run_capture.py"), "run_capture.py", "exec"), namespace)
    seed = namespace["SEED"]
    key = identity(report["attempts"][-1]["job"])
    assert key in seed["blocked_attempts"]
    discoveries = []
    monkeypatch.setattr(
        namespace["ArchiveSession"], "discover", lambda self: discoveries.append(True)
    )
    result = namespace["execute"](tmp_path / "portable", seed)
    assert result["state"] == "failed_preserve_output_do_not_retry"
    assert discoveries == [] and len(calls) == 2


def test_optional_unset_round_has_one_transport_identity_and_migrates_cache(tmp_path):
    import hashlib

    from tools.readiness_refresh import readiness_dependencies
    from tools.readiness_refresh_laptop import token

    _, snapshots = readiness_dependencies("11/02/2026")
    omitted = snapshots[0]
    explicit = {**omitted, "parameters": {**omitted["parameters"], "ISTRound": None}}
    assert identity(omitted) == identity(explicit) == token(omitted) == token(explicit)
    filtered = {**omitted, "parameters": {**omitted["parameters"], "ISTRound": "Final"}}
    with pytest.raises(ValueError, match="tournament-round"):
        identity(filtered)
    with pytest.raises(ValueError, match="tournament-round"):
        token(filtered)
    cache = SourceCache(tmp_path / "cache")
    body = b'{"retained":true}'
    record = {
        **cache._body(body),
        "job": explicit,
        "captured_at": "2026-11-04T00:00:00Z",
        "original_zip_sha256": "a" * 64,
    }
    old_key = hashlib.sha256(
        json.dumps(
            [explicit["endpoint"], explicit["parameters"]], sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
    assert old_key != identity(explicit)
    cache.data["direct"][old_key] = record
    cache.save()
    restored = SourceCache(tmp_path / "cache")
    assert list(restored.data["direct"]) == [identity(omitted)]
    assert restored.data["direct"][identity(omitted)]["job"] == explicit
    assert restored.read(restored.data["direct"][identity(omitted)]) == body
    # Equivalent keys with different bodies remain an explicit source conflict.
    restored.data["direct"][old_key] = {**record, **restored._body(b'{"different":true}')}
    restored.save()
    with pytest.raises(ValueError, match="conflicting retained originals"):
        SourceCache(tmp_path / "cache")
