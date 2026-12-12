"""Scheduled evidence is checked separately from registered manual activations."""

import csv
import json
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes, with_reused_files
from nbatools.operations import daily_evidence as evidence
from nbatools.operations import production_publication_evidence as production


def test_absent_authority_never_admits_a_scheduled_receipt():
    with pytest.raises(production.PublicationEvidenceError, match="no approved authority"):
        production._verified_daily(None, {}, None, {}, None, None)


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
    revised = json.dumps(after, sort_keys=True)
    inputs = {
        row["path"]: row["file_sha256"]
        for row in records.values()
        if row["name"] in evidence.DAILY_DATASETS
    }
    inputs[evidence.RECEIPT] = evidence.sha(revised.encode())
    generation = evidence.candidate_name(inputs, approved.base_manifest_sha256)
    changed = {
        str(evidence.SLICE / path): inputs[path]
        for path in (evidence.RECEIPT, records["player_game_stats"]["path"])
    }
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
    checked = after["source_as_of"]
    sources = {
        key: dict(path=path, revision="b" * 40, blob="c" * 40, sha256="f" * 64)
        for key, path in evidence.SOURCES.items()
    }
    sources["schedule"].update(
        checked_at=checked,
        source_as_of=checked,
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


@pytest.mark.needs_data
def test_github_schedule_requires_external_revision_and_success(transition):
    approval, receipt = transition
    hosted = dict(
        receipt, target="r2", publication_state=evidence.SWITCH, production_writes=4, replay=False
    )
    tag = "data-publication-23"
    hosted["workflow_run_id"] = "23"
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

    client = Client()

    def verify():
        return production.resolve_verified_publication(client, daily=approval)

    assert verify().generation_id == hosted["generation_id"]
    with pytest.raises(production.PublicationEvidenceError, match="no approved authority"):
        production.resolve_verified_publication(client)
    asset["digest"] = "sha256:" + "0" * 64
    with pytest.raises(production.PublicationEvidenceError, match="digest"):
        verify()
    asset["digest"] = f"sha256:{evidence.sha(body)}"
    for contradictory in (
        dict(replay=True),
        dict(production_writes=0),
        dict(production_writes=True),
    ):
        with pytest.raises(ValueError, match="target"):
            evidence.verify_daily_receipt(dict(hosted, **contradictory), approval, rehearsal=False)
    for key, invalid in (
        ("updated_at", "1990-01-01T00:00:00Z"),
        ("event", "workflow_dispatch"),
        ("head_sha", "f" * 40),
        ("run_attempt", 2),
        ("conclusion", "failure"),
    ):
        client = Client()
        client.run[key] = invalid
        with pytest.raises(production.PublicationEvidenceError):
            verify()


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
