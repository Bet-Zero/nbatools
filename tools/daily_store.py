"""Local rehearsal storage only. No remote target, credentials, pruning or activation."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from nbatools.data.data_source import ACTIVE_GENERATION_PATH
from nbatools.data.generation_manifest import (
    MANIFEST_PATH,
    parse_generation_files,
    plan_object_reuse,
)
from nbatools.operations.daily_evidence import (
    RECEIPT,
    SHA,
    SWITCH,
    DailyAuthority,
    answer_fingerprint,
    capture_mode,
    sha,
    source_fingerprint,
    verify_daily_receipt,
)
from nbatools.pipeline.generation_publication import (
    _read_local_pointer,
    _write_local_pointer_atomic,
    validate_staged_generation,
)
from nbatools.pipeline.local_snapshot import check_tree, digest
from nbatools.pipeline.official_schedule import official_final_rows
from tools.cloud_backup import (
    BACKUP_MAX_MANIFEST_BYTES,
    MAX_ARCHIVE,
    MAX_BYTES,
    inventory,
    restore_backup,
)
from tools.cloud_refresh import _inspect_mirror_core
from tools.daily_data_trial import BACKUP_RECEIPT, EASTERN, SUFFIX, check_slate, read_table
from tools.daily_probe import answer_hashes, reference_samples
from tools.readiness_refresh import SourceCache

ROOT = Path(__file__).resolve().parents[1]
# Original public backup receipt for registered activation 47599250351.
SEED_RECEIPT = "75ee953c5f251ad777e9e9f1b8ecd40099be00ce9d9daf520eed6b3626358e76"
SEED = "qualified-current-core-2026-v2-20261205"
COMPLETE_QUALIFICATION = "130b90d40ddedbfc63cf254d7d93c0ff0bcaf607e35276a0f153a57c21d50813"
# Offline baselines. The protected worker also registers the reviewed first
# production release from its fixed GitHub workflow, never from the data itself.
QUALIFIED = {
    "033e0f6f4be224f92849590fa7ecde6a429e778853f07f0953ccd01ac52e614f": (
        "ratings-3e5b09aafa7aff4dcd867b41",
        "5079408c5b2d7c04b8ab39edd5389646db450c24af020f538d7af6c03cc3e7ba",
        "2026-12-12T13:47:00+00:00",
    ),
    "5d35d8d17406d5eaec7085d6e7c8666a2ec46cfb7e2f32c44a278f2d2579e982": (
        "turnovers-34edb631332ff201664316c0",
        "c19221acde298a288dafb180387c36ddd4942a6fbc63c3bcdcd4947975361db0",
        "2026-12-12T13:47:00+00:00",
    ),
    "d4addc06eeeaec546c54fbf0208ea254393985a7cdccbb108e1e2b4ec54e1ce0": (
        "roster-7d494988ff59fe9e6f1e53a8",
        "b3109e3f013017407750049f6cd81650e5ce28b79634a29d0108849714d8e2a7",
        "2026-12-12T13:47:00+00:00",
    ),
    "bb6058615f3cbd1c5de77d81b5173b278821d608f8776d2d324dffeaeb14f546": (
        "boxes-13ceedec6f83743300692d97",
        "32f9a33d1912e0b261ae92d2dfcc3552ce76824b2998e32ac768a9f2ff318cbf",
        "2026-12-12T13:47:00+00:00",
    ),
    "bb155bc7dc67f10dba9846dab0635031c5dc0b1a789fafff509aa3d38e144c8b": (
        "directory-e83a08f390561c6a656b55c5",
        "801da27613d6fcf9fc57d7e851f85625d74dc2cf706037e7576d97df2f460028",
        "2026-12-12T13:47:00+00:00",
    ),
    COMPLETE_QUALIFICATION: (
        "clocks-92425ddae92e39a0e060630d",
        "996d0ed1d26d5679d846027554738e82ac43601c7a21d0f07e3d39425991ca21",
        "2026-12-12T13:47:00+00:00",
    ),
}
MARKER = ".isolated-daily"
POINTER = Path("data") / ACTIVE_GENERATION_PATH
TREES = Path("data/generations")


def encode(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode()


def read(path):
    return json.loads(path.read_bytes())


def _write_once(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("Immutable daily record changed")
        return
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def code_revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    if git("status", "--porcelain", "--", "src", "tools", "api", "pyproject.toml", "uv.lock"):
        raise ValueError("Rehearse with a clean committed implementation")
    return git("rev-parse", "HEAD")


def _local(store):
    if (
        not store.is_absolute()
        or store.resolve() != store
        or os.getenv("DATA_SOURCE", "local") != "local"
        or os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
    ):
        raise ValueError("Daily rehearsal requires an absolute, isolated local store")


class StoreBusy(ValueError):
    """A second job cannot claim or change this store during an existing operation."""


@contextmanager
def exclusive(store):
    """All mutable work, including rollback and scheduled retries, shares this lock."""
    _local(store)
    with (store / MARKER).open("rb") as marker:
        try:
            fcntl.flock(marker.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise StoreBusy("An isolated update is already running") from error
        code = code_revision()
        if json.load(marker) != {"isolated": True, "code": code, "root": str(store)}:
            raise ValueError("Use the original isolated root and compatible committed code")
        if any(item.is_symlink() for item in store.rglob("*")):
            raise ValueError("An isolated store must not contain symlinks")
        yield code


def _new_store(store, cache):
    store.mkdir(mode=0o700)
    if cache is not None:
        if (
            not (cache / "ledger.json").is_file()
            or cache.resolve() in store.parents
            or any(p.is_symlink() for p in cache.rglob("*"))
        ):
            raise ValueError("Expected an existing isolated archive cache")
        shutil.copytree(cache, store / "cache")
        SourceCache(store / "cache").require_transport_unblocked()


def _finish_seed(store, code, pointer):
    _write_local_pointer_atomic(store / POINTER, encode(pointer), expected_fingerprint=None)
    _write_once(store / MARKER, encode({"isolated": True, "code": code, "root": str(store)}))
    return pointer


def seed_qualified(
    store: Path, source: Path, *, cache: Path | None = None, inputs: Path | None = None
):
    """Initialize an isolated store from the exact separately checked product variant."""
    _local(store)
    code = code_revision()
    report = source / "qualification.json"
    key = digest(report)
    if key not in QUALIFIED:
        raise ValueError("Unrecognized isolated source qualification")
    generation, pin, stamp = QUALIFIED[key]
    original = source / TREES / generation
    if original.resolve() in store.parents:
        raise ValueError("The rehearsal cannot be created inside the qualified tree")
    if inputs:
        if cache or inputs.resolve() in store.parents or key != COMPLETE_QUALIFICATION:
            raise ValueError("Rebuild inputs require the complete product and a separate worker")
        cache = inputs / "daily/sources"
    check_tree(original, pin)
    _new_store(store, cache)
    if inputs:
        from tools.daily_supplements import reuse_qualified_inputs

        reuse_qualified_inputs(original, inputs, SourceCache(store / "cache"))
    target = store / TREES / generation
    shutil.copytree(original, target)
    check_tree(target, pin)
    manifest = validate_staged_generation(target, generation)
    (store / "backups").mkdir()
    archive_candidate(store, target, manifest, datetime.fromisoformat(stamp))
    _write_once(store / "qualification.json", report.read_bytes())
    pointer = previous_pointer(store, {"base_receipt_sha256": key})
    return _finish_seed(store, code, pointer)


def seed(store: Path, archive: Path, *, cache: Path | None = None):
    """Restore the reviewed archive to a fresh, dedicated directory. Never attach to live data."""
    _local(store)
    code = code_revision()
    if digest(BACKUP_RECEIPT) != SEED_RECEIPT:
        raise ValueError("Seed backup receipt differs from the registered evidence")
    backup = read(BACKUP_RECEIPT)
    if backup["generation_id"] != SEED or digest(archive) != backup["archive_sha256"]:
        raise ValueError("Seed archive differs from registered backup")
    _new_store(store, cache)
    backup_dir = store / "backups" / SEED
    backup_dir.mkdir(parents=True)
    local = backup_dir / "generation.zip"
    shutil.copyfile(archive, local)
    restore_backup(local, backup, store / TREES / SEED, verify_inventory_only=True)
    _write_once(backup_dir / "backup-receipt.json", BACKUP_RECEIPT.read_bytes())
    pointer = previous_pointer(store, {"base_receipt_sha256": SEED_RECEIPT})
    return _finish_seed(store, code, pointer)


def archive_candidate(store, target, manifest, checked):
    """Create a physically separate ZIP and read back every object before any switch."""
    files = inventory(manifest)
    dest = store / "backups" / target.name
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=store) as temp:
            bundle = Path(temp) / "backup"
            bundle.mkdir()
            path = bundle / "generation.zip"
            with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as zipped:
                for name in (MANIFEST_PATH, *files):
                    zipped.write(target / name, name)
            if path.stat().st_size > MAX_ARCHIVE:
                raise ValueError("Daily backup exceeds the existing archive limit")
            receipt = dict(
                schema_version=1,
                generation_id=target.name,
                manifest_sha256=digest(target / MANIFEST_PATH),
                archive_sha256=digest(path),
                archive_bytes=path.stat().st_size,
                files=len(files),
                data_bytes=sum(row.size_bytes for row in files.values()),
                captured_at=checked.isoformat(),
                verified=True,
            )
            _write_once(bundle / "backup-receipt.json", encode(receipt))
            bundle.rename(dest)
    return verify_archive(dest, target.name, digest(target / MANIFEST_PATH))


def archive_pins(path):
    """Calculate result and identity pins from the independent copy, outside the receipt."""
    if path.stat().st_size > MAX_ARCHIVE or not zipfile.is_zipfile(path):
        raise ValueError("Independent backup identity mismatch")
    with zipfile.ZipFile(path) as zipped:
        if (
            zipped.getinfo(MANIFEST_PATH).file_size > BACKUP_MAX_MANIFEST_BYTES
            or sum(item.file_size for item in zipped.infolist())
            > MAX_BYTES + BACKUP_MAX_MANIFEST_BYTES
        ):
            raise ValueError("Independent archive exceeds bound")
        answers = answer_hashes(reference_samples(zipfile.Path(zipped)))
        return sha(zipped.read(MANIFEST_PATH)), answer_fingerprint(answers)


def verify_archive(dest, generation, manifest_sha):
    receipt = read(dest / "backup-receipt.json")
    path = dest / "generation.zip"
    if (
        path.stat().st_size > MAX_ARCHIVE
        or path.stat().st_size != receipt["archive_bytes"]
        or digest(path) != receipt["archive_sha256"]
        or receipt["manifest_sha256"] != manifest_sha
        or receipt["generation_id"] != generation
        or not zipfile.is_zipfile(path)
    ):
        raise ValueError("Independent backup identity mismatch")
    with zipfile.ZipFile(path) as zipped:
        if zipped.getinfo(MANIFEST_PATH).file_size > BACKUP_MAX_MANIFEST_BYTES:
            raise ValueError("Backup manifest too large")
        raw = zipped.read(MANIFEST_PATH)
        if sha(raw) != manifest_sha:
            raise ValueError("Independent backup failed member verification for manifest")
        manifest = json.loads(raw)
        files = inventory(manifest)
        if (
            manifest["generation_id"] != generation
            or sorted(zipped.namelist()) != sorted([MANIFEST_PATH, *files])
            or receipt["data_bytes"] != sum(row.size_bytes for row in files.values())
            or receipt["files"] != len(files)
        ):
            raise ValueError("Independent backup inventory mismatch")
        for key, item in files.items():
            if (
                zipped.getinfo(key).file_size != item.size_bytes
                or sha(zipped.read(key)) != item.sha256
            ):
                raise ValueError(f"Independent backup failed member verification for {key}")
    return receipt


def retain_tree(store, stage, parent, report):
    """Hard-link unchanged objects only after all writes to the disposable copy have ended."""
    raw, stats = plan_object_reuse(read(stage / MANIFEST_PATH), read(parent / MANIFEST_PATH))
    if stats != report["object_reuse"]:
        raise ValueError("Object reuse changed after validation")
    (stage / MANIFEST_PATH).write_bytes(raw)
    candidate = store / TREES / report["candidate"]
    manifest = check_tree(stage, sha(raw), candidate.name)
    if not candidate.exists():
        for name, item in parse_generation_files(manifest, candidate.name).items():
            if item.storage_generation is not None:
                path = stage / name
                path.unlink()
                os.link(parent / name, path)
        stage.rename(candidate)
    check_tree(candidate, sha(raw))
    return candidate, manifest


def capture_proof(store, bundle, checked, *, prior=None, replay=False):
    """Reopen the retained originals, including Git blob identity and exact game boxes."""
    cache = SourceCache(store / "cache")
    inventory = read(bundle / "inventory.json")
    observed, schedule, _, teams, players = _inspect_mirror_core(
        cache, inventory, checked_at=checked
    )
    observation = read(bundle / "core-observation.json")
    if (
        observation["state"] != "core_observed"
        or observation["inventory_sha256"] != digest(bundle / "inventory.json")
        or observation["mirror_revision"] != inventory["revision"]
        or any(
            observation[key] != observed[key]
            for key in ("sources", "games_due", "missing_team_or_player_sides")
        )
    ):
        raise ValueError("Retained core observation differs from its original captures")
    revision = inventory["revision"]
    changes = {}
    if (bundle / "supplements").is_dir():
        from tools.daily_supplements import _index, missing_boxes, retained_inputs

        if prior is None:
            raise ValueError("Missing predecessor for the current-season source comparison")
        changes["capture_mode"] = capture_mode(inventory, replay)
        audit = bundle / "player-check.json"
        changes["supplements"] = retained_inputs(
            bundle / "supplements",
            inventory,
            replay=replay,
            cache=cache,
            prior=prior,
            carried=read(audit).get("carried") if audit.is_file() else None,
        )
    prior_schedule = bundle / f"raw/schedule/{SUFFIX}.csv"
    if prior is not None or prior_schedule.exists():
        if prior is None or not prior_schedule.is_file():
            raise ValueError("Missing prior schedule evidence for a timed replacement")
        (entry,) = [d for d in prior["validation"]["datasets"] if d["name"] == "schedule"]
        if digest(prior_schedule) != entry["file_sha256"]:
            raise ValueError("Replacement evidence differs from the approved prior schedule")
        before = read_table(bundle, "schedule")
        before["game_id"] = before.game_id.astype(int)
        check_slate(
            schedule,
            before,
            observed,
            checked.astimezone(EASTERN).date(),
            prior=prior,
            report=changes,
        )
        if "supplements" in changes:
            changes["added_game_ids"] = added_finals(before, schedule)
        elif not changes.get("rescheduled_games"):
            raise ValueError("Prior schedule supplied without a verified replacement")
    if (bundle / "service-history.json").exists():
        from tools.daily_service import verify

        changes["historical_rosters"] = read(bundle / "service-history.json")
        verify(cache, changes["historical_rosters"], checked)
    verification = bundle / "player-check.json"
    if (bundle / "recovery").exists() or verification.exists():
        from tools.daily_reconciliation import Recovery, classify, plan

        def retained(name):
            expected = changes["supplements"][name]
            data = (bundle / "supplements" / name).read_bytes()
            if sha(data) != expected:
                raise ValueError("Recovery source has changed")
            return data

        review = None
        if verification.exists():
            name = f"raw/player_game_stats/{SUFFIX}.csv"
            (row,) = [d for d in prior["validation"]["datasets"] if d["path"] == name]
            if digest(bundle / name) != row["file_sha256"]:
                raise ValueError("Changed earlier player evidence")
            original = read_table(bundle, "player_game_stats").set_index(
                ["game_id", "team_id", "player_id"]
            )
            expected = read(verification)
            games, review = plan(
                teams,
                players,
                prior,
                retained,
                changes["added_game_ids"],
                prior_player=original,
                schedule=schedule,
                changed=expected["checked"],
            )
            review.carried = expected.get("carried", {})
            review.historical_boxes = {
                name.split("/")[-1][:-5]: rev
                for name, (rev, _) in missing_boxes(_index(inventory), prior).items()
            }
            if review.record() != expected:
                raise ValueError("Changed player verification")
            changes["player_check"] = expected
        else:
            games = classify(teams, players, changes["added_game_ids"], prior, retained)
        if games or (bundle / "recovery").exists():
            changes["recovery"] = Recovery(
                teams,
                players,
                retained,
                prior,
                bundle / "recovery",
                revision,
                checked,
                games,
                review=review,
            ).ledger
    boxes = {}
    for path in bundle.glob("box-*.json"):
        game = path.stem[4:]
        boxes[game] = dict(
            url=f"https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/{revision}/nba_stats/json/boxscoretraditionalv3/2027/{game}.json",
            sha256=digest(path),
            bytes=path.stat().st_size,
        )
    return source_fingerprint(
        dict(
            sources=observed["sources"],
            source_revision=revision,
            source_committed_at=datetime.fromisoformat(
                inventory["revision_committed_at"]
            ).isoformat(),
            exact_boxes=boxes,
            finals_by_date=official_final_rows(schedule).game_date.value_counts().to_dict(),
            **changes,
        )
    )


def added_finals(previous_schedule, current_schedule):
    """Reconstruct the additions from the independently pinned official schedules."""

    def ids(table):
        return set(official_final_rows(table).game_id.astype(str).str.zfill(10))

    before = ids(previous_schedule)
    after = ids(current_schedule)
    if before - after:
        raise ValueError("A published final disappeared from the retained schedule")
    return sorted(after - before)


def retain_proof(store, work, observation, checked, *, previous_slice=None, replay=False):
    bundle = work / "captures"
    bundle.mkdir()
    if (work / "recovery").is_dir():
        (work / "recovery").rename(bundle / "recovery")
    if (work / "supplements").is_dir():
        (work / "supplements").rename(bundle / "supplements")
    for path in (
        observation / "inventory.json",
        observation / "core-observation.json",
        *work.glob("box-*.json"),
        *work.glob("service-history.json"),
    ):
        shutil.copyfile(path, bundle / path.name)
    prior = None
    if previous_slice is not None:
        prior = read(previous_slice / RECEIPT)
        name = f"raw/schedule/{SUFFIX}.csv"
        (bundle / name).parent.mkdir(parents=True)
        shutil.copyfile(previous_slice / name, bundle / name)
        if (work / "player-check.json").exists():
            shutil.copyfile(work / "player-check.json", bundle / "player-check.json")
            name = f"raw/player_game_stats/{SUFFIX}.csv"
            (bundle / name).parent.mkdir()
            shutil.copyfile(previous_slice / name, bundle / name)
    proof = capture_proof(store, bundle, checked, prior=prior, replay=replay)
    dest = store / "captures" / proof
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists():
        bundle.rename(dest)
    if capture_proof(store, dest, checked, prior=prior, replay=replay) != proof:
        raise ValueError("Prior capture store was changed")
    return proof


def publication_pointer(receipt):
    return {**receipt["verified_pointer"], "receipt_sha256": sha(encode(receipt))}


def previous_pointer(store, receipt):
    """Look up the exact local predecessor by its independent receipt digest."""
    key = receipt["base_receipt_sha256"]
    if not SHA.fullmatch(key):
        raise ValueError("Invalid previous receipt pin")
    if key == SEED_RECEIPT:
        if digest(BACKUP_RECEIPT) != key:
            raise ValueError("Registered backup receipt changed")
        backup = read(BACKUP_RECEIPT)
        return dict(
            schema_version=1,
            generation_id=SEED,
            previous_generation_id=None,
            manifest_sha256=backup["manifest_sha256"],
            published_at=backup["captured_at"],
            receipt_sha256=key,
        )
    if key in QUALIFIED:
        generation, pin, stamp = QUALIFIED[key]
        report = store / "qualification.json"
        source = read(report)
        if (
            digest(report) != key
            or source["production_writes"] != 0
            or source["candidate"]["candidate_generation"] != generation
            or source["candidate"]["reuse_manifest_sha256"] != pin
        ):
            raise ValueError("Independent qualification no longer matches the isolated baseline")
        return dict(
            schema_version=1,
            generation_id=generation,
            previous_generation_id=SEED if "decision" in source else None,
            manifest_sha256=pin,
            published_at=stamp,
            receipt_sha256=key,
        )
    prior = read(store / "receipts" / f"{key}.json")
    if (
        not {
            "base_receipt_sha256",
            "verified_pointer",
            "workflow_sha",
            "backup",
            "observation",
            "manifest",
        }
        <= prior.keys()
    ):
        raise ValueError("Incomplete predecessor receipt")
    pointer = publication_pointer(prior)
    if pointer["receipt_sha256"] != key:
        raise ValueError("Predecessor receipt changed")
    return pointer


def verified_active(store, code, *, pointer=None, verify_tree=True):
    return verified_state(store, code, pointer=pointer, verify_tree=verify_tree)[0]


def verified_state(store, code, *, pointer=None, verify_tree=True, repair=None):
    """Verify the complete receipt chain to the reviewed seed and re-open active evidence."""
    from tools.daily_migration import receipt_code, require_boundary

    if pointer is None:
        pointer = read(store / POINTER)
    if "pending_rollback" in pointer:
        raise ValueError("Interrupted switch. Verify the prior version with recover-pending.")
    current = pointer
    checkout = code
    active_receipt = active_authority = None
    require_hosted = False
    seen = set()
    expected_backup = read(BACKUP_RECEIPT)
    if current["receipt_sha256"] in QUALIFIED:
        generation = QUALIFIED[current["receipt_sha256"]][0]
        expected_backup = read(store / "backups" / generation / "backup-receipt.json")
    while current["receipt_sha256"] not in {SEED_RECEIPT, *QUALIFIED}:
        key = current["receipt_sha256"]
        if not SHA.fullmatch(key) or key in seen:
            raise ValueError("Invalid or cyclic receipt chain")
        seen.add(key)
        # Cross the reviewed boundary once, working backwards. A receipt's
        # self-declared workflow SHA never selects the verifier.
        code = receipt_code(code, key)
        receipt = read(store / "receipts" / f"{key}.json")
        if encode(publication_pointer(receipt)) != encode(current):
            raise ValueError("Pointer differs from its receipt")
        generation = current["generation_id"]
        if (
            not generation.startswith(("daily-shadow-", "daily-current-"))
            or Path(generation).name != generation
        ):
            raise ValueError("Unexpected daily generation")
        previous = previous_pointer(store, receipt)
        checked = datetime.fromisoformat(receipt["checked_at"])
        if datetime.fromisoformat(previous["published_at"]) > checked:
            raise ValueError("Receipt predates its predecessor")
        captured = source_fingerprint(receipt["observation"])
        archive = read(store / "backups" / generation / "backup-receipt.json")
        if encode(archive) != encode(receipt["backup"]):
            raise ValueError("Backup receipt does not match the publication")
        archive_sha = archive["archive_sha256"]
        if current is pointer:
            # Recheck full external bodies for the active generation only. Older
            # links are pinned by their successor and their retained receipts.
            if repair is not None and "recovery" in receipt["observation"]:
                from tools.recovery_sources import restore_missing

                restore_missing(store / "captures" / captured, receipt["observation"], repair)
            prior = (
                json.loads(receipt["base_slice"])
                if {"supplements", "rescheduled_games"} & receipt["observation"].keys()
                else None
            )
            captured = capture_proof(
                store, store / "captures" / captured, checked, prior=prior, replay=receipt["replay"]
            )
            expected_backup = archive
            path = store / "backups" / generation / "generation.zip"
            pins = archive_pins(path)
            archive_sha = digest(path)
        else:
            # The complete prior receipt is already pinned by the verified successor.
            # Older archives are not needed to serve, advance or restore this snapshot.
            pins = archive["manifest_sha256"], answer_fingerprint(receipt["reference_answers"])
        authority = DailyAuthority(
            code,
            previous["generation_id"],
            previous["manifest_sha256"],
            previous["receipt_sha256"],
            captured,
            archive_sha,
            *pins,
        )
        hosted = receipt.get("publication_state") == SWITCH
        if require_hosted and not hosted:
            raise ValueError("A scheduled publication cannot follow an isolated transition")
        if hosted and not re.fullmatch("[1-9][0-9]*", receipt.get("workflow_run_id", "")):
            raise ValueError("Missing scheduled run identity")
        require_hosted = hosted
        verify_daily_receipt(receipt, authority, rehearsal=not hosted)
        if current is pointer:
            active_receipt, active_authority = receipt, authority
        current = previous
    require_boundary(checkout, seen, current["receipt_sha256"])
    if encode(current) != encode(
        previous_pointer(store, {"base_receipt_sha256": current["receipt_sha256"]})
    ):
        raise ValueError("Seed identity changed")
    root = store / TREES / pointer["generation_id"]
    actual = verify_archive(store / "backups" / root.name, root.name, pointer["manifest_sha256"])
    if encode(actual) != encode(expected_backup):
        raise ValueError("Independent backup was lost or changed")
    if verify_tree:
        check_tree(root, pointer["manifest_sha256"])
        check_answers(store, pointer, answer_hashes(reference_samples(root)))
    return pointer, active_receipt, active_authority


def check_answers(store, pointer, answers):
    key = pointer["receipt_sha256"]
    if key not in {SEED_RECEIPT, *QUALIFIED}:
        prior = read(store / "receipts" / f"{key}.json")
        if prior["reference_answers"] != answers:
            raise ValueError("Current answers differ from the verified receipt")


def switch_checked(store, old, pointer, verify):
    """Compare-and-switch under the job lock. Preserve a crash-recoverable pending state."""
    path = store / POINTER
    pending = encode({**pointer, "pending_rollback": old})
    _write_local_pointer_atomic(path, pending, expected_fingerprint=sha(encode(old)))
    try:
        receipt = verify()
        if receipt["verified_pointer"] != pointer:
            raise ValueError("Served pointer differs from prepared switch")
        final = publication_pointer(receipt)
        _write_once(store / "receipts" / f"{final['receipt_sha256']}.json", encode(receipt))
        _write_local_pointer_atomic(path, encode(final), expected_fingerprint=sha(pending))
    except BaseException:
        _write_local_pointer_atomic(path, encode(old), expected_fingerprint=sha(pending))
        raise
    return final


def recover_pending(store, code):
    path = store / POINTER
    current = _read_local_pointer(path)
    pending = read(path)
    if "pending_rollback" not in pending:
        raise ValueError("No interrupted switch to recover")
    prior = verified_active(store, code, pointer=pending["pending_rollback"])
    if current.previous_generation_id != prior["generation_id"]:
        raise ValueError("Pending pointer does not identify this rollback target")
    _write_local_pointer_atomic(path, encode(prior), expected_fingerprint=current.fingerprint)
    return prior
