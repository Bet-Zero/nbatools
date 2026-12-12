"""Local rehearsal failure containment. No live storage clients or requests."""

from datetime import UTC, datetime
from zipfile import ZipFile

import pytest

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes
from nbatools.operations.daily_evidence import sha
from nbatools.pipeline.generation_publication import GenerationConflictError
from tools import daily_store as store

NOW = datetime(2026, 12, 11, 15, tzinfo=UTC)


def _pointer(generation, prior):
    return dict(
        schema_version=1,
        generation_id=generation,
        previous_generation_id=prior,
        manifest_sha256=sha(generation.encode()),
        published_at=NOW.isoformat(),
    )


def test_store_is_local_only_and_rejects_overlap_symlinks_and_mismatched_code(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setattr(store, "code_revision", lambda: "b" * 40)
    marker = tmp_path / store.MARKER
    marker.write_bytes(store.encode(dict(isolated=True, root=str(tmp_path), code="b" * 40)))
    with store.exclusive(tmp_path):
        with pytest.raises(ValueError, match="already running"), store.exclusive(tmp_path):
            pytest.fail("overlap")
    with store.exclusive(tmp_path):
        pass
    (tmp_path / "other").symlink_to(tmp_path / "anything")
    with pytest.raises(ValueError, match="symlinks"), store.exclusive(tmp_path):
        pytest.fail("linked store")
    monkeypatch.setattr(store, "code_revision", lambda: "c" * 40)
    with pytest.raises(ValueError, match="compatible"), store.exclusive(tmp_path):
        pytest.fail("different code")
    for name, value in (("DATA_SOURCE", "r2"), ("VERCEL", "1"), ("VERCEL_ENV", "preview")):
        with monkeypatch.context() as env:
            env.setenv(name, value)
            with pytest.raises(ValueError, match="isolated local"), store.exclusive(tmp_path):
                pytest.fail("remote")


@pytest.mark.parametrize("outcome", ["success", "after_switch", "stale", "interrupted"])
def test_conditional_switch_and_failure_restore(tmp_path, outcome):
    old = _pointer("old", None)
    path = tmp_path / store.POINTER
    path.parent.mkdir(parents=True)
    path.write_bytes(store.encode(old))
    target = _pointer("new", "old")

    def check():
        assert store.read(path) == dict(target, pending_rollback=old)
        if outcome == "after_switch":
            raise ValueError("simulated failed probe")
        if outcome == "interrupted":
            raise KeyboardInterrupt
        return {"verified_pointer": target}

    if outcome == "success":
        pointer = store.switch_checked(tmp_path, old, target, check)
        assert pointer == store.read(path)
        assert pointer["generation_id"] == "new"
        assert "pending_rollback" not in pointer
        receipt = tmp_path / "receipts" / f"{pointer['receipt_sha256']}.json"
        assert store.digest(receipt) == pointer["receipt_sha256"]
    elif outcome == "stale":
        competitor = store.encode(_pointer("other", "old"))
        path.write_bytes(competitor)
        with pytest.raises(GenerationConflictError):
            store.switch_checked(tmp_path, old, target, check)
        assert path.read_bytes() == competitor
    else:
        with pytest.raises(ValueError if outcome == "after_switch" else KeyboardInterrupt):
            store.switch_checked(tmp_path, old, target, check)
        assert path.read_bytes() == store.encode(old)
        assert not (tmp_path / "receipts").exists()


def test_rollback_does_not_overwrite_a_competing_writer(tmp_path):
    old = _pointer("old", None)
    path = tmp_path / store.POINTER
    path.parent.mkdir(parents=True)
    path.write_bytes(store.encode(old))
    competitor = store.encode(_pointer("other", "new"))

    def competing():
        path.write_bytes(competitor)
        raise ValueError("simulated failed probe")

    with pytest.raises(GenerationConflictError):
        store.switch_checked(tmp_path, old, _pointer("new", "old"), competing)
    assert path.read_bytes() == competitor


def test_independent_archive_rehashes_every_member_and_detects_wrong_manifest(tmp_path):
    target = tmp_path / store.TREES / "new"
    item = target / "raw/box.csv"
    item.parent.mkdir(parents=True)
    item.write_bytes(b"game\n1234\n")
    manifest = dict(
        generation_id="new",
        schema_version=1,
        files=[dict(path="raw/box.csv", sha256=store.digest(item), size_bytes=item.stat().st_size)],
    )
    (target / MANIFEST_PATH).parent.mkdir()
    (target / MANIFEST_PATH).write_bytes(manifest_bytes(manifest))
    (tmp_path / "backups").mkdir()
    receipt = store.archive_candidate(tmp_path, target, manifest, NOW)
    archive = tmp_path / "backups/new/generation.zip"
    evidence = archive.parent / "backup-receipt.json"
    assert receipt["archive_sha256"] == store.digest(archive)
    assert store.archive_candidate(tmp_path, target, manifest, NOW) == receipt
    original = archive.read_bytes()
    archive.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="backup identity"):
        store.archive_candidate(tmp_path, target, manifest, NOW)
    archive.write_bytes(original)
    with ZipFile(archive, "w") as zipped:
        zipped.writestr(MANIFEST_PATH, manifest_bytes(dict(manifest, generation_id="bad")))
        zipped.write(item, "raw/box.csv")
    evidence.write_bytes(
        store.encode(
            dict(
                receipt, archive_sha256=store.digest(archive), archive_bytes=archive.stat().st_size
            )
        )
    )
    with pytest.raises(ValueError, match="member verification"):
        store.archive_candidate(tmp_path, target, manifest, NOW)


def test_invalid_archive_stays_invalid_after_rehash(tmp_path):
    path = tmp_path / "generation.zip"
    path.write_bytes(b"deliberately invalid ZIP")
    receipt = dict(
        generation_id="daily",
        manifest_sha256="f" * 64,
        archive_sha256=store.digest(path),
        archive_bytes=path.stat().st_size,
    )
    (tmp_path / "backup-receipt.json").write_bytes(store.encode(receipt))
    with pytest.raises(ValueError, match="backup identity"):
        store.verify_archive(tmp_path, "daily", "f" * 64)


def test_bare_generation_and_manifest_cannot_masquerade_as_predecessor(tmp_path):
    raw = store.encode(dict(verified_pointer=dict(generation_id="fake", manifest_sha256="a" * 64)))
    digest = store.sha(raw)
    (tmp_path / "receipts").mkdir()
    (tmp_path / "receipts" / f"{digest}.json").write_bytes(raw)
    with pytest.raises(ValueError, match="Incomplete predecessor"):
        store.previous_pointer(tmp_path, dict(base_receipt_sha256=digest))


def test_controlled_seed_requires_reviewed_receipt_and_matching_manifest(tmp_path, monkeypatch):
    doc = dict(
        production_writes=0,
        candidate=dict(candidate_generation="court-test", reuse_manifest_sha256="a" * 64),
    )
    receipt = tmp_path / "qualification.json"
    receipt.write_bytes(store.encode(doc))
    key = store.digest(receipt)
    monkeypatch.setitem(store.QUALIFIED, key, ("court-test", "a" * 64, NOW.isoformat()))
    pointer = store.previous_pointer(tmp_path, dict(base_receipt_sha256=key))
    assert pointer["manifest_sha256"] == "a" * 64
    receipt.write_bytes(store.encode(dict(doc, production_writes=1)))
    with pytest.raises(ValueError, match="qualification"):
        store.previous_pointer(tmp_path, dict(base_receipt_sha256=key))


def test_interrupted_switch_recovers_only_the_verified_predecessor(tmp_path, monkeypatch):
    current = _pointer("next", "old")
    prior = _pointer("old", None)
    path = tmp_path / store.POINTER
    path.parent.mkdir(parents=True)
    path.write_bytes(store.encode(dict(current, pending_rollback=prior)))
    with pytest.raises(ValueError, match="recover-pending"):
        store.verified_active(tmp_path, "c" * 40)

    def verify(root, code, *, pointer):
        assert root == tmp_path and code == "c" * 40 and pointer == prior
        return pointer

    monkeypatch.setattr(store, "verified_active", verify)
    assert store.recover_pending(tmp_path, "c" * 40) == prior
    assert path.read_bytes() == store.encode(prior)
    with pytest.raises(ValueError, match="No interrupted"):
        store.recover_pending(tmp_path, "c" * 40)


def test_controlled_turnover_replay_reuses_only_pinned_originals(tmp_path, monkeypatch):
    from tools import rebuild_candidate as rebuild

    calls = []
    content = b"verified team game log"

    def fetch(path, dest, revision, **options):
        assert path == "nba_stats/json/teamgamelogs/2027/regular-season_base_totals.json"
        assert revision == rebuild.replay.OBSERVATIONS[12][0]
        assert options == {"direct_200": True, "max_body_bytes": 1_200_000}
        calls.append(dest)
        dest.write_bytes(content)

    monkeypatch.setattr(rebuild, "TURNOVER_SOURCE", sha(content))
    monkeypatch.setattr(rebuild, "fetch_capture", fetch)
    with pytest.raises(ValueError, match="turnover capture"):
        rebuild._turnover_captures(tmp_path, retained=True)
    files = rebuild._turnover_captures(tmp_path, retained=False)
    assert len(files) == 4
    assert files[-1].name == "boxscoretraditionalv3-2027-0022600299.json"
    assert files[-1].parent.name == rebuild.replay.OBSERVATIONS[12][0]
    assert files[1].parent == files[2].parent == tmp_path / "context"
    assert rebuild._turnover_captures(tmp_path, retained=True) == files
    files[0].write_bytes(b"not the official capture")
    with pytest.raises(ValueError, match="turnover capture"):
        rebuild._turnover_captures(tmp_path, retained=True)
    assert calls == [files[0]]


def test_an_earlier_approved_product_cannot_claim_a_later_qualification(tmp_path, monkeypatch):
    from tools.rebuild_candidate import _check_qualification

    receipt = b"approved ratings evidence"
    pin = "a" * 64
    identity = store.sha(receipt)
    generation = "ratings-valid"
    monkeypatch.setitem(store.QUALIFIED, identity, (generation, pin, NOW.isoformat()))
    seen = []
    monkeypatch.setattr(store, "check_tree", lambda root, digest: seen.append((root, digest)))
    for name in ("ratings", "turnovers", "roster", "boxes", "directory", "clocks"):
        layer = tmp_path / name
        layer.mkdir()
        (layer / "qualification.json").write_bytes(receipt)
        root = layer / store.TREES / generation
        if name == "ratings":
            _check_qualification(layer, root, pin)
        else:
            with pytest.raises(ValueError, match="qualification"):
                _check_qualification(layer, root, pin)
    assert seen == [(tmp_path / "ratings" / store.TREES / generation, pin)]


def test_historical_clock_replay_uses_the_reviewed_sample_and_no_offline_network(
    tmp_path, monkeypatch
):
    from tools import rebuild_candidate as rebuild

    calls = set()

    def fetch(path, dest, revision, **options):
        assert revision == rebuild.replay.OBSERVATIONS[12][0]
        assert options == {"direct_200": True, "max_body_bytes": 65_000}
        year = 1997 if dest.stem[3:5] == "96" else 2001 + int(dest.stem[3:5])
        assert path == f"nba_stats/json/boxscoretraditionalv3/{year}/{dest.name}"
        assert dest.parent == tmp_path / "historical_clocks" and dest.stem not in calls
        calls.add(dest.stem)

    monkeypatch.setattr(rebuild, "fetch_capture", fetch)
    monkeypatch.setattr(rebuild, "sleep", lambda _: None)
    folder = rebuild._clock_captures(tmp_path, retained=False)
    assert len(calls) == 40
    assert {"0029600070", "0020500347", "0040500113"} <= calls
    assert rebuild._clock_captures(tmp_path, retained=True) == folder


def test_initial_storage_sizes_physical_keys_including_unpublished_intermediate_origins():
    from tools.rebuild_candidate import _initial_storage

    old = dict(path="prior", storage_generation="archive", size_bytes=17, sha256="1" * 64)
    seed = dict(schema_version=2, generation_id="seed", files=[old])
    intermediate = dict(
        path="games", storage_generation="daily-intermediate", size_bytes=93, sha256="2" * 64
    )
    extra = dict(path="supplement", size_bytes=33, sha256="3" * 64)
    candidate = dict(schema_version=2, generation_id="final", files=[old, intermediate, extra])
    result = _initial_storage(seed, candidate)
    assert result["reused_files"] == 1 and result["reused_bytes"] == 17
    assert result["additional_data_by_origin"] == {
        "daily-intermediate": dict(files=1, bytes=93),
        "final": dict(files=1, bytes=33),
    }
    assert result["data_and_manifest_puts"] == 3
    assert result["data_and_manifest_bytes"] == len(manifest_bytes(candidate)) + 126
    assert result["production_writes"] == 0 and result["remote_state_checked"] is False
    candidate["files"][0] = dict(old, sha256="9" * 64)
    with pytest.raises(ValueError, match="physical object"):
        _initial_storage(seed, candidate)
