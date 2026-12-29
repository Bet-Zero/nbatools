"""Scheduled evidence is checked separately from registered manual activations."""

import csv
import json
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes, with_reused_files
from nbatools.operations import daily_evidence as evidence
from nbatools.operations import production_publication_evidence as production


def test_absent_authority_never_admits_a_scheduled_receipt():
    with pytest.raises(production.PublicationEvidenceError, match="no approved authority"):
        production._verified_daily(None, {}, None, {}, None, None)


def test_existing_monitor_entry_point_remains_standard_library_only():
    run = subprocess.run(
        [sys.executable, "-S", "tools/production_monitor.py", "--synthetic-failure"],
        cwd=Path(__file__).resolve().parents[2],
        env={"PYTHONPATH": "src"},
        capture_output=True,
        timeout=10,
    )
    assert run.returncode == 1 and json.loads(run.stdout)["network_requests_made"] == 0


@pytest.fixture(scope="module")
def transition(restored_data):
    """In-memory structural test using a simulated stat revision, never served."""
    raw = (restored_data / MANIFEST_PATH).read_bytes()
    base = json.loads(raw)
    old = (restored_data / evidence.SLICE / evidence.RECEIPT).read_text()
    prior = json.loads(old)
    approved = evidence.DailyAuthority(
        "a" * 40, restored_data.name, evidence.sha(raw), "e" * 64, "", "f" * 64, "", ""
    )
    after = deepcopy(prior)
    records = {r["name"]: r for r in after["validation"]["datasets"]}
    assert set(records) >= evidence.DAILY_DATASETS
    records["player_game_stats"]["file_sha256"] = "1" * 64
    current = (restored_data / evidence.ROSTER_PROOF).is_file()
    observed = {}
    if current:
        # Model a same-slate correction over the complete product. Both derived
        # proofs must be rebound, even when their statistical totals are unchanged.
        context = json.loads((restored_data / "metadata/context-sources.json").read_bytes())
        files = {
            name: value
            for name, value in context["files"].items()
            if name in evidence.CURRENT_INPUTS
        }
        for path, name in evidence.TURNOVER_FILES.items():
            files[name] = evidence.sha((restored_data / path).read_bytes())
        assert files.keys() == evidence.CURRENT_INPUTS
        after["current_inputs"] = dict(revision="b" * 40, files=files)
        observed = dict(supplements=dict(files), added_game_ids=[], capture_mode="live")
        if "recovery" in after:
            # Reopen the bound proof, including closed cases under the new policy.
            binding = after.pop("recovery")
            proof = json.loads((restored_data / evidence.TURNOVER_PROOF).read_bytes())["recovery"]
            assert evidence.sha(json.dumps(proof, sort_keys=True).encode()) == binding["digest"]
            retained = proof["policy"] in {2, 3}
            cases = {
                g: r for g, r in binding["games"].items() if retained or r["state"] != "confirmed"
            }
            if cases:
                for game, record in cases.items():
                    if retained:
                        record["investigated"] = False
                        if proof["policy"] == 3:
                            # This simulated follow-up uses only already verified bodies.
                            record["investigation_runs"] = {}
                            record.pop("attempt_proofs", None)
                            record["provenance"].pop("reverified_fields", None)
                        record["state"] = (
                            "confirmed"
                            if record["state"] in {"confirmed", "superseded"}
                            else "settled"
                        )
                    else:
                        record["state"] = "reverified"
                    path = f"boxscoretraditionalv3/2027/{game}.json"
                    observed["supplements"][path] = record["traditional"]
                if retained and (
                    splits := sum(c["field"] == "split_credit" for c in proof["changes"])
                ):
                    observed["raw_player_rows"] = records["player_game_stats"]["row_count"] + splits
                proof.update(games=cases, revision=after["current_inputs"]["revision"])
                observed["recovery"] = proof
                after["recovery"] = dict(
                    games=cases, digest=evidence.sha(json.dumps(proof, sort_keys=True).encode())
                )
        if "player_check" in after:
            # Model the mandatory repeat check even with no added games. The
            # previous digest covers the prior slate and cannot simply be copied.
            games = after.get("recovery", {}).get("games", {})
            revised_fields = [
                row
                for case in games.values()
                for row in case["provenance"].get("superseded_fields", [])
            ]
            verification = dict(
                policy=1,
                checked=sorted(games),
                prior_changes=[],
                neutral={},
                totals_sha256=None,
                revisions=revised_fields,
                disputes=[],
            )
            if any(r["basis"] != "paired_team_logs" for r in revised_fields):
                observed["supplements"][evidence.PLAYER_TOTALS] = "6" * 64
                verification["totals_sha256"] = "6" * 64
            if any(r["basis"] == "player_game_and_season_totals" for r in revised_fields):
                observed["supplements"][evidence.PLAYER_GAMES] = "7" * 64
                verification["games_sha256"] = "7" * 64
            observed["player_check"] = verification
            after["player_check"] = evidence.sha(json.dumps(verification, sort_keys=True).encode())
    revised = json.dumps(after, sort_keys=True)
    inputs = {
        row["path"]: row["file_sha256"]
        for row in records.values()
        if row["name"] in evidence.DAILY_DATASETS
    }
    inputs[evidence.RECEIPT] = evidence.sha(revised.encode())
    changed = {
        str(evidence.SLICE / path): inputs[path]
        for path in (evidence.RECEIPT, records["player_game_stats"]["path"])
    }
    if current:
        changed.update({evidence.TURNOVER_PROOF: "4" * 64, evidence.ROSTER_PROOF: "5" * 64})
        inputs = {
            item["path"]: changed.get(item["path"], item["sha256"])
            for item in base["files"]
            if item["path"] in evidence.CURRENT_FILES
        }
    generation = evidence.candidate_name(inputs, approved.base_manifest_sha256, current=current)
    items = deepcopy(base["files"])
    for item in items:
        item.pop("storage_generation", None)
        if item["path"] in changed:
            item["sha256"] = changed[item["path"]]
            if item["path"].endswith("receipt.json"):
                item["size_bytes"] = len(revised.encode())
    manifest = with_reused_files(
        dict(schema_version=1, generation_id=generation, files=items), base
    )
    digest = evidence.sha(manifest_bytes(manifest))
    # Observe the hypothetical revision no earlier than its latest evidence.
    checked = max(
        [datetime.fromisoformat(after["source_as_of"])]
        + [
            datetime.fromisoformat(case["espn_source"]["committed"])
            for case in after.get("recovery", {}).get("games", {}).values()
            if "espn_source" in case
        ]
    ).isoformat()
    sources = {
        key: dict(path=path, revision="b" * 40, blob="c" * 40, sha256="f" * 64)
        for key, path in evidence.SOURCES.items()
    }
    sources["schedule"].update(
        checked_at=checked,
        source_as_of=after["source_as_of"],
        sha256=after["source_schedule_sha256"],
        scheduled_rows=records["schedule"]["row_count"],
        reported_finals=records["games"]["row_count"],
    )
    with (restored_data / evidence.SLICE / records["games"]["path"]).open() as stream:
        dates = Counter(row["game_date"] for row in csv.DictReader(stream))
    day = datetime.fromisoformat(checked).astimezone(ZoneInfo("America/Detroit")).date()
    yesterday = str(day - timedelta(days=1))
    answers = {
        key: evidence.sha(key.encode())
        for key in ("historical", "current_record", "current_blocks", "current_assists")
    }
    probe = dict(
        generation=generation,
        cutoff=after["through"],
        health="ok",
        ready=True,
        freshness="fresh",
        monitor=True,
        missing_due_games=[],
        checked_at=checked,
        answers=answers,
    )
    receipt = dict(
        schema_version=1,
        publication_state=evidence.REHEARSAL,
        target="isolated",
        replay=False,
        workflow_sha=approved.code_sha,
        base_generation=approved.base_generation,
        base_receipt_sha256=approved.base_receipt_sha256,
        base_manifest_sha256=approved.base_manifest_sha256,
        generation_id=generation,
        prepared_manifest_sha256=digest,
        base_manifest=base,
        manifest=manifest,
        base_slice=old,
        slice=revised,
        checked_at=checked,
        observation=dict(
            **observed,
            source_revision="b" * 40,
            source_committed_at=checked,
            sources=sources,
            changed_files=sorted(changed),
            finals_by_date=dict(dates),
            yesterday=yesterday,
            yesterday_games=dates[yesterday],
            latest_complete_slate=after["through"],
            finals=records["games"]["row_count"],
            team_rows=records["team_game_stats"]["row_count"],
            player_rows=records["player_game_stats"]["row_count"],
        ),
        verified_pointer=dict(
            schema_version=1,
            generation_id=generation,
            previous_generation_id=restored_data.name,
            manifest_sha256=digest,
            published_at=checked,
        ),
        backup=dict(
            schema_version=1,
            captured_at=checked,
            archive_bytes=100,
            data_bytes=sum(item["size_bytes"] for item in manifest["files"]),
            generation_id=generation,
            manifest_sha256=digest,
            archive_sha256="f" * 64,
            files=len(items),
            verified=True,
        ),
        candidate_probe=probe,
        served_probe=deepcopy(probe),
        reference_answers=deepcopy(answers),
    )
    return replace(
        approved,
        sources_sha256=evidence.source_fingerprint(receipt["observation"]),
        prepared_manifest_sha256=digest,
        answers_sha256=evidence.answer_fingerprint(answers),
    ), receipt


@pytest.mark.needs_data
def test_receipt_and_tampering(transition):
    approval, receipt = transition
    assert (
        evidence.verify_daily_receipt(receipt, approval, rehearsal=True) == receipt["generation_id"]
    )
    with pytest.raises(ValueError, match="target"):
        evidence.verify_daily_receipt(receipt, approval, rehearsal=False)
    if "player_check" in receipt["observation"]:
        missing = deepcopy(receipt)
        del missing["observation"]["player_check"]
        with pytest.raises(ValueError, match="missing player verification"):
            evidence.verify_transition(missing, approval)
        altered = deepcopy(receipt)
        altered["observation"]["player_check"]["checked"].append("0022600999")
        with pytest.raises(ValueError, match="unbound player verification"):
            evidence.verify_transition(altered, approval)
    for path, wrong in (
        ("base_generation", "competing"),
        ("base_receipt_sha256", "a" * 64),
        ("workflow_sha", "b" * 40),
        ("manifest.generation_id", "forged"),
        ("base_slice", "{}"),
        ("verified_pointer.previous_generation_id", "other"),
        ("verified_pointer.pending_rollback", {}),
        ("backup.archive_bytes", -5),
        ("backup.data_bytes", 0),
        ("backup.captured_at", "2027-02-01T00:00:00Z"),
        ("production_writes", 1),
        ("verified_pointer.published_at", None),
        ("verified_pointer.published_at", "1990-01-01T00:00:00Z"),
        ("verified_pointer.published_at", "2026-12-07T00:00:00Z"),
        ("served_probe.ready", 1),
        ("served_probe.monitor", 1),
        ("observation.yesterday_games", False),
        ("observation.yesterday_games", -1),
        ("observation.yesterday_games", 92),
        ("observation.sources.finder.sha256", "b" * 64),
        ("observation.sources.player_logs.blob", "a" * 40),
        ("backup.archive_sha256", "a" * 64),
        ("observation.source_revision", "d" * 40),
        ("observation.sources.finder.path", "raw/other.csv"),
        ("observation.sources.schedule.source_as_of", "2026-11-01T00:00:00Z"),
        ("observation.changed_files", []),
        ("backup.verified", False),
        ("reference_answers.current_record", "2" * 64),
        ("candidate_probe.ready", False),
        ("served_probe.health", "failed"),
        ("served_probe.missing_due_games", ["0022600001"]),
    ):
        changed = deepcopy(receipt)
        *keys, last = path.split(".")
        target = changed
        for part in keys:
            target = target[part]
        target[last] = wrong
        with pytest.raises(ValueError):
            evidence.verify_daily_receipt(changed, approval, rehearsal=True)


@pytest.mark.needs_data
def test_rehashing_a_historical_replacement_or_repointing_a_borrow_fails(transition):
    approval, receipt = transition
    protected = {
        "metadata/player-game-index.json",
        "metadata/roster-sources/historical-v1.json",
        "metadata/historical_clocks.json",
        "raw/historical_clocks.csv",
    }
    paths = [row["path"] for row in receipt["manifest"]["files"]]
    protected.intersection_update(paths)
    for prefix in (
        "raw/games/",
        "processed/verified_player_games/",
        "raw/historical_clock_sources/",
    ):
        if sample := next((path for path in paths if path.startswith(prefix)), None):
            protected.add(sample)
    assert any(path.startswith("raw/games/") for path in protected)
    for mutate in (
        {"storage_generation": "unknown-source"},
        {"sha256": "a" * 64, "storage_generation": None},
    ):
        for path in sorted(protected):
            altered = deepcopy(receipt)
            historical = next(row for row in altered["manifest"]["files"] if row["path"] == path)
            historical.update(mutate)
            if historical["storage_generation"] is None:
                historical.pop("storage_generation")
                changed = altered["observation"]["changed_files"]
                changed.append(path)
                changed.sort()
            digest = evidence.sha(manifest_bytes(altered["manifest"]))
            altered["prepared_manifest_sha256"] = digest
            with pytest.raises(ValueError, match="reuse origin|out-of-scope"):
                evidence.verify_transition(
                    altered, replace(approval, prepared_manifest_sha256=digest)
                )


def scheduled_release(approval, receipt):
    hosted = dict(
        receipt, target="r2", publication_state=evidence.SWITCH, production_writes=4, replay=False
    )
    tag = "data-publication-23"
    hosted["workflow_run_id"] = "23"
    hosted["hosted_observed_at"] = receipt["checked_at"]
    body = json.dumps(hosted).encode()
    bot = {"login": "github-actions[bot]"}
    asset = dict(
        name="receipt.json",
        state="uploaded",
        size=len(body),
        uploader=bot,
        digest=f"sha256:{evidence.sha(body)}",
    )
    release = dict(
        tag_name=tag,
        published_at=receipt["checked_at"],
        target_commitish=approval.code_sha,
        draft=False,
        prerelease=False,
        author=bot,
        assets=[asset],
    )

    class Client:
        def __init__(self):
            self.run = dict(
                id=23,
                repository={"full_name": production.REPOSITORY},
                path=evidence.WORKFLOW_PATH,
                event="schedule",
                head_branch="main",
                head_sha=approval.code_sha,
                run_attempt=1,
                status="completed",
                conclusion="success",
                created_at=receipt["checked_at"],
                updated_at=receipt["checked_at"],
            )

        def receipt(self, name):
            assert name == tag
            return body

        def api(self, path, **kwargs):
            if "releases" in path:
                return [release]
            if "actions" in path:
                return self.run
            return dict(ref=f"refs/tags/{tag}", object=dict(type="commit", sha=approval.code_sha))

    return Client(), asset, hosted


@pytest.mark.needs_data
def test_github_schedule_requires_external_revision_and_success(transition):
    approval, receipt = transition
    client, asset, hosted = scheduled_release(approval, receipt)

    def verify():
        return production.resolve_verified_publication(client, daily=approval)

    assert verify().generation_id == hosted["generation_id"]
    with pytest.raises(production.PublicationEvidenceError, match="no approved authority"):
        production.resolve_verified_publication(client)
    original = asset["digest"]
    asset["digest"] = "sha256:" + "0" * 64
    with pytest.raises(production.PublicationEvidenceError, match="digest"):
        verify()
    asset["digest"] = original
    for contradictory in (
        dict(replay=True),
        dict(simulated=True),
        dict(production_writes=0),
        dict(production_writes=True),
    ):
        with pytest.raises(ValueError, match="target|capture mode|simulated"):
            evidence.verify_daily_receipt(dict(hosted, **contradictory), approval, rehearsal=False)
    for key, invalid in (
        ("updated_at", "1990-01-01T00:00:00Z"),
        ("event", "workflow_dispatch"),
        ("head_sha", "f" * 40),
        ("run_attempt", 2),
        ("conclusion", "failure"),
    ):
        client, _, _ = scheduled_release(approval, receipt)
        client.run[key] = invalid
        with pytest.raises(production.PublicationEvidenceError):
            verify()


def test_monitor_rejects_local_receipts_and_missing_or_unpinned_authority(tmp_path):
    path = tmp_path / "authority.json"
    pins = evidence.DailyAuthority("a" * 40, "prior", *(["b" * 64] * 6))
    raw = json.dumps(asdict(pins)).encode()
    path.write_bytes(raw)
    digest = evidence.sha(raw)
    assert production.load_daily_authority(path, digest) == pins
    for source, pin in ((path, None), (None, digest), (path, "c" * 64)):
        with pytest.raises(production.PublicationEvidenceError, match="authority"):
            production.load_daily_authority(source, pin)
    for invalid in (
        {"target": "isolated", "production_writes": 0},
        {**asdict(pins), "replay": True},
        {**asdict(pins), "sources_sha256": None},
        {**asdict(pins), "base_generation": ".."},
    ):
        raw = json.dumps(invalid).encode()
        path.write_bytes(raw)
        with pytest.raises(production.PublicationEvidenceError, match="authority"):
            production.load_daily_authority(path, evidence.sha(raw))


def monitor_responses(base_url, generation, samples, checked):
    """HTTP replies shared by the monitoring CLI and the scheduled publication drill."""
    from tools import daily_probe

    seen = []
    cutoff = samples["current_record"]["cutoff"]
    stamps = {"/freshness": checked.isoformat(), "/readiness": checked.isoformat()}
    scope = dict(
        season=evidence.SEASON,
        season_type=evidence.KIND,
        generation_id="verified-slice",
        validation_state="passed",
        current_through=cutoff,
    )
    active = dict(
        **scope, expected_current_through=cutoff, missing_due_game_ids=[], trusted=True, errors=[]
    )
    badge = dict(
        **scope, status="fresh", raw_complete=True, processed_complete=True, validation_errors=[]
    )
    exception = dict(applied=False)

    def fetch(url, method, body, timeout):
        route = url.removeprefix(base_url)
        seen.append(route)
        status = dict(active_generation=generation, max_active_lag_hours=24)
        if route == "/health":
            value = dict(status="ok")
        elif route == "/readiness":
            value = dict(
                **status,
                checked_at=stamps[route],
                ready=True,
                status="ready",
                immutable_generation=True,
                blockers=[],
                slices=[active],
                season=evidence.SEASON,
                season_state="active_season",
                exception=exception,
            )
        elif route == "/freshness":
            value = dict(
                **status,
                status="fresh",
                checked_at=stamps[route],
                current_through=cutoff,
                missing_due_game_ids=[],
                seasons=[badge],
            )
        else:
            key = next(name for name, query in daily_probe.QUERIES.items() if query == body)
            sample = samples[key]
            identity = "team_id" if "team_ids" in body else "player_id"
            row = {
                identity: body[identity + "s"][0],
                "game_ids": sample["game_ids"],
                "value": sample["value"],
            }
            matched = dict(sample, totals=dict(tov=sample.get("turnovers")))
            value = dict(
                ok=True,
                result=dict(
                    generation=generation,
                    complete=True,
                    rows=[row],
                    matched=matched,
                    cutoff=sample["cutoff"],
                ),
            )
        return 200, {"content-type": "application/json"}, json.dumps(value).encode()

    return fetch, seen, stamps, active, badge, exception


@pytest.mark.needs_data
def test_monitor_cli_binds_scheduled_receipt_and_actual_answers(
    tmp_path, transition, restored_data, monkeypatch, capsys
):
    from tools import daily_probe, production_monitor

    approval, original = transition
    samples = daily_probe.reference_samples(restored_data)
    hashes = daily_probe.answer_hashes(samples)
    receipt = deepcopy(original)
    for key in ("candidate_probe", "served_probe"):
        receipt[key]["answers"] = hashes
    receipt["reference_answers"] = hashes
    approval = replace(approval, answers_sha256=evidence.answer_fingerprint(hashes))
    client, _, hosted = scheduled_release(approval, receipt)
    generation = hosted["generation_id"]
    monkeypatch.setattr(production_monitor, "GitHubPublicationEvidence", lambda token: client)
    path = tmp_path / "authority.json"
    raw = json.dumps(asdict(approval)).encode()
    path.write_bytes(raw)
    base = ["monitor", "--base-url", "https://isolated.invalid", "--expected-verified-publication"]
    args = [*base, "--daily-authority", str(path), "--daily-authority-sha256", evidence.sha(raw)]
    cutoff = samples["current_record"]["cutoff"]
    checked = datetime.fromisoformat(receipt["checked_at"])
    monkeypatch.setattr(daily_probe, "_now", lambda: checked)
    fetch, seen, stamps, active, badge, exception = monitor_responses(
        "https://isolated.invalid", generation, samples, checked
    )

    def run(argv, code):
        monkeypatch.setattr(sys, "argv", argv)
        assert production_monitor.main() == code
        return json.loads(capsys.readouterr().out)

    monkeypatch.setattr(daily_probe, "fetch_http", fetch)
    for invalid in (base, args[:-2], [*args[:-1], "f" * 64]):
        result = run(invalid, 1)
        assert result["notification_required"] and not result["cases"] and not seen
    assert run(args, 0)["policy"]["normal_requests_per_run"] == len(seen) == 7
    snapshot = {}
    assert daily_probe.scheduled_monitor(
        "https://isolated.invalid", generation, approval.answers_sha256, observation=snapshot
    )["ok"]
    assert snapshot == dict(
        generation=generation,
        cutoff=cutoff,
        health="ok",
        ready=True,
        freshness="fresh",
        monitor=True,
        missing_due_games=[],
        answers=hashes,
        served_at=checked.isoformat(),
    )
    for path_name in stamps:
        for invalid in (
            None,
            checked.replace(tzinfo=None).isoformat(),
            (checked - timedelta(days=7)).isoformat(),
        ):
            stamps[path_name] = invalid
            assert run(args, 1)["notification_required"]
        stamps[path_name] = checked.isoformat()
    for item, name, invalid in (
        (badge, "status", "stale"),
        (badge, "generation_id", "other"),
        (active, "trusted", False),
        (active, "errors", ["invalid"]),
        (active, "expected_current_through", "2027-01-08"),
        (active, "season_type", "Playoffs"),
        (exception, "applied", True),
    ):
        with monkeypatch.context() as check:
            check.setitem(item, name, invalid)
            assert run(args, 1)["notification_required"]
    samples["current_assists"]["total"] += 1
    result = run(args, 1)
    assert result["notification_required"] and result["failures"] == ["scheduled_answer_or_cutoff"]


@pytest.mark.needs_data
def test_rehashing_both_probes_and_the_reference_does_not_replace_independent_answers(transition):
    authority, receipt = transition
    altered = deepcopy(receipt)
    for answer in (
        altered["reference_answers"],
        altered["served_probe"]["answers"],
        altered["candidate_probe"]["answers"],
    ):
        answer["historical"] = "e" * 64
    with pytest.raises(ValueError, match="answer evidence"):
        evidence.verify_daily_receipt(altered, authority, rehearsal=True)
    with pytest.raises(ValueError, match="authority"):
        evidence.verify_daily_receipt(
            receipt, replace(authority, prepared_manifest_sha256="f" * 64), rehearsal=True
        )
