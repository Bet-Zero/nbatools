"""Bounded on-demand source deltas; no publication, timer or acceptance waiver.

The cache stores originals and transport provenance, not statistical acceptance.
Seed it once from retained collection ZIPs. Each invocation uses a newly checked
schedule and immutable mirror inventory; unchanged blobs and successful direct
request identities are reused. Only an explicit subsequent daily run can resume
an interrupted daily mirror read. Direct requests and integrity failures stay held.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd
import requests

from nbatools.operations.readiness import _missing_due_game_ids
from tools.cloud_nba_archive import MAX_CAPTURE_BYTES, MIRROR, _DirectArchiveSession, fetch_capture
from tools.collect_rollover_readiness_laptop import build_owner_bundle, validate_request
from tools.collection_bundle import unpack

SEASON, KIND = "2026-27", "Regular Season"
MAX_REQUESTS, MAX_BYTES, MAX_SECONDS = 64, 32_000_000, 600
WINDOWS = {
    "q1": (1, 1),
    "q2": (2, 2),
    "q3": (3, 3),
    "q4": (4, 4),
    "h1": (1, 2),
    "h2": (3, 4),
    "ot": (5, 14),
}
PATH = re.compile(
    r"nba_stats/json/(?:scheduleleaguev2/2027\.json|"
    r"leaguegamelog/2027/regular-season_p\.json|"
    r"playerindex/2027\.json|teamgamelogs/2027/regular-season_(?:base|advanced)_totals\.json|"
    r"leaguedashplayerbiostats/2027/regular-season_totals\.json|"
    r"(?:playergamelogs|leaguegamefinder|leaguedashplayerstats|leaguedashteamstats|"
    r"leaguestandingsv3)/2027/[a-z_-]+\.json|"
    r"commonteamroster/2027/[0-9]{10}\.json|"
    r"(?:boxscoretraditionalv3|boxscoresummaryv3|playbyplayv3|gamerotation)"
    r"/2027/00226\d{5}\.json)"
)
MIRROR_SEASON = "2027"
MIRROR_API = f"https://api.github.com/repos/{MIRROR}"
MAX_METADATA_BYTES = 2_000_000
MIRROR_CORE_FILES = {
    "scheduleleaguev2": f"{MIRROR_SEASON}.json",
    "leaguegamefinder": "regular-season.json",
    "playergamelogs": "regular-season_base_totals.json",
}
MIRROR_FILES = {
    **MIRROR_CORE_FILES,
    "leaguedashplayerstats": "regular-season_advanced_pergame.json",
    "leaguedashteamstats": "regular-season_advanced_pergame.json",
    "leaguestandingsv3": "regular-season.json",
}
# Routine metadata is deliberately narrower than the exploratory mirror inventory.
CURRENT_FILES = {
    **{key: (value,) for key, value in MIRROR_FILES.items() if key != "leaguedashplayerstats"},
    "playerindex": ("2027.json",),
    "teamgamelogs": ("regular-season_base_totals.json", "regular-season_advanced_totals.json"),
    "leaguedashplayerbiostats": ("regular-season_totals.json",),
    "commonteamroster": (),
    "boxscoretraditionalv3": (),
}
MIRROR_CORE_PATHS = {
    f"nba_stats/json/scheduleleaguev2/{MIRROR_CORE_FILES['scheduleleaguev2']}",
    f"nba_stats/json/leaguegamefinder/{MIRROR_SEASON}/{MIRROR_CORE_FILES['leaguegamefinder']}",
    f"nba_stats/json/playergamelogs/{MIRROR_SEASON}/{MIRROR_CORE_FILES['playergamelogs']}",
}
PERIOD_EVIDENCE_ENDPOINTS = (
    "boxscoretraditionalv3",
    "boxscoresummaryv3",
    "playbyplayv3",
    "gamerotation",
)
MIRROR_RANGE_PATH = (
    f"nba_stats/json/playergamelogs/{MIRROR_SEASON}/{MIRROR_FILES['playergamelogs']}"
)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(job):
    parameters = dict(job["parameters"])
    if job["endpoint"] in {"leaguedashplayerstats", "leaguedashteamstats"}:
        if parameters.get("ISTRound") is not None:
            raise ValueError("Unexpected tournament-round filter")
        parameters.pop("ISTRound", None)
    return _sha(_json([job["endpoint"], parameters]))


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def _write(path, document):
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(_json(document) + b"\n")
    temporary.replace(path)


# The only already-qualified historical retry: retained602 timeout resolved by
# the authenticated517-response recovery. New failures need cloud diagnosis.
_RECOVERY_RESOLUTION = {
    "archive": "7eb2f30f0afa7806fd2e7a7bca98c1a42c1b3d480134c226f577f99f1415bf17",
    "request": "ee6eb91d35ff5f1c2c008df3cd460e516bf412c8a0f0161c366c87098823ad6d",
    "failed_archive": "03ee634189d3f245badbd0baadc60ddaeac4b9efd978c5d2bd62d02aa7d4ceb3",
}


def _retain_direct_failure(records, job, attempt, origin, index):
    key = identity(job)
    record = records.setdefault(key, {"job": job, "failures": [], "resolution": None})
    failure = {"origin_sha256": origin, "attempt_index": index, "attempt": attempt}
    if failure not in record["failures"]:
        record["failures"].append(failure)


def _merge_direct_failures(target, incoming):
    for key, record in incoming.items():
        current = target.setdefault(key, {"job": record["job"], "failures": [], "resolution": None})
        for failure in record["failures"]:
            if failure not in current["failures"]:
                current["failures"].append(failure)
        if record.get("resolution") is not None:
            current["resolution"] = record["resolution"]


def _tree_binding(record):
    return dict(
        basis="github_git_tree", path=record["path"], sha=record["blob"], size=record["bytes"]
    )


def compact_mirror_record(record):
    """Losslessly factor repeated tree metadata out of a private checkpoint.

    Each daily directory rebinds every previously seen game. Repeating the
    identical path, size and blob for each day can exceed the ZIP member limit.
    Preserve every commit and all other kinds of acquisition evidence verbatim.
    """
    revisions = record.get("revision_provenance", {})
    same = _tree_binding(record)
    trees = sorted(rev for rev, item in revisions.items() if item == same)
    if not trees:
        return record
    other = {rev: item for rev, item in revisions.items() if item != same}
    return dict(record, revision_provenance=other, tree_revisions=trees)


def _retain_mirror_revision(target, record):
    """Keep one original body and the first proof for each imported revision."""
    key = record["path"] + ":" + record["blob"]
    original = target.setdefault(key, record)
    if (original["sha256"], original["bytes"]) != (record["sha256"], record["bytes"]):
        raise ValueError("Retained archive blob has conflicting original bytes")
    revision = record["revision"]
    if revision != original["revision"]:
        original.setdefault("revision_provenance", {}).setdefault(revision, record["provenance"])


_RUN = r"runs/[0-9]{8}T[0-9]{12}Z"


def _run_members(payload):
    """Authenticate structural bounds before reading/extracting nested members."""
    import io
    import stat
    from pathlib import PurePosixPath

    if len(payload) > 20_000_000:
        raise ValueError("ZIP exceeds20MB bound")
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        items = z.infolist()
        names = [item.filename for item in items]
        total = sum(item.file_size for item in items)
        if len(items) > 2000 or len(set(names)) != len(names) or total > 100_000_000:
            raise ValueError("ZIP duplicate/expanded/entry bound differs")
        for item in items:
            name = item.filename
            if (
                item.is_dir()
                or stat.S_ISLNK(item.external_attr >> 16)
                or "\\" in name
                or ":" in name
                or any(ord(c) < 32 for c in name)
                or PurePosixPath(name).is_absolute()
                or PurePosixPath(name).as_posix() != name
                or any(part in {"", ".", ".."} for part in name.split("/"))
            ):
                raise ValueError("Unsafe returned ZIP member")
        return {item.filename: z.read(item) for item in items}, total, len(items)


def _install_immutable(path, raw):
    """Install complete bytes without replacing an existing retained original."""
    if path.exists() or path.is_symlink():
        return
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".retained-source-") as staging:
        complete = Path(staging) / "original"
        complete.write_bytes(raw)
        try:
            path.hardlink_to(complete)
        except FileExistsError:
            # The caller authenticates whichever complete original is retained.
            pass


def _preserve_zip(path, raw):
    _install_immutable(path, raw)
    if path.is_symlink():
        raise ValueError("Preserved ZIP must not be a symlink")
    if path.read_bytes() != raw:
        raise ValueError("Preserved immutable ZIP differs")


def _run_request_from_jobs(jobs):
    request = {
        "status": "collection_requirement_not_publication_approval",
        "season": SEASON,
        "season_type": KIND,
        "base_generation": "returned-run-scope-preflight",
        "base_manifest_sha256": "0" * 64,
        "jobs": jobs,
        "maximum_requests": len(jobs),
        "attempts_per_job": 1,
        "timeout_seconds": 30,
        "response_limit_bytes": 2_000_000,
        "minimum_interval_seconds": 1,
        "maximum_elapsed_seconds": 43_200,
    }
    return validate_request(request)


def _check_loose_batches(members, origin_sha256, verified_successes):
    groups = {name.split("/")[1] for name in members}
    jobs_seen, failures = set(), {}
    for request_sha in groups:
        prefix = "batches/" + request_sha + "/"
        report_raw = members.get(prefix + "acquisition.json")
        if report_raw is None:
            raise ValueError("Loose failed originals lack their acquisition binding")
        report = json.loads(report_raw)
        request = report["request"]
        if (
            validate_request(request) != request_sha
            or len(request["jobs"]) > 500
            or report.get("request_sha256") != request_sha
            or report.get("production_writes") != 0
            or report.get("canonical_period_accepted") is not False
            or len(report["attempts"]) > len(request["jobs"])
        ):
            raise ValueError("Loose failed acquisition binding differs")
        copy = members.get(prefix + "sources/capture-attempt.json")
        if copy is not None and copy != report_raw:
            raise ValueError("Loose acquisition copies differ")
        permitted = {
            prefix + "acquisition.json",
            prefix + "sources/capture-attempt.json",
            prefix + "collection-manifest.json",
        }
        for index, (attempt, job) in enumerate(
            zip(report["attempts"], request["jobs"], strict=False)
        ):
            if attempt["job"] != job:
                raise ValueError("Loose failed attempt order differs")
            if not attempt.get("transport_complete") or identity(job) not in verified_successes:
                # A loose completed original is still attempted, even when its
                # manifest cannot yet authenticate it. Do not recollect it.
                _retain_direct_failure(failures, job, attempt, origin_sha256, index)
            source = prefix + job["source_file"]
            permitted.add(source)
            if source in members and len(members[source]) > 2_000_000:
                raise ValueError("Loose failed body exceeds2MB bound")
        if any(name.startswith(prefix) and name not in permitted for name in members):
            raise ValueError("Unexpected loose failed source")
        jobs_seen.update(identity(job) for job in request["jobs"])
    if len(jobs_seen) > 500:
        raise ValueError("Loose returned run exceeds500 direct requests")
    return jobs_seen, failures


class DailyTransport:
    """One bounded acquisition across metadata, core, exact boxes and supplements."""

    def __init__(self):
        self.run_id = uuid4().hex
        self.deadline = time.monotonic() + MAX_SECONDS
        self.requests = 0
        self.bytes = 0

    def reserve(self, count, size):
        if self.requests + count > MAX_REQUESTS or self.bytes + size > MAX_BYTES:
            raise ValueError("Daily archive request or byte budget exhausted")
        self.check_time(count)
        self.requests += count
        self.bytes += size

    def check_time(self, remaining=0):
        if time.monotonic() + 31 * remaining > self.deadline:
            raise TimeoutError("Daily archive time budget exhausted")

    def capture(self, path, destination, revision, **options):
        """Bound direct reconciliation for the older core-only rehearsal."""
        limit = options["max_body_bytes"]
        self.reserve(1, limit)
        result = fetch_capture(path, destination, revision, **options)
        self.bytes -= limit - result["bytes"]
        self.check_time()
        return result


def _interrupted(exc):
    if isinstance(exc, requests.HTTPError):
        return getattr(exc.response, "status_code", None) in {408, 429, 500, 502, 503, 504}
    if isinstance(exc, requests.exceptions.SSLError):
        return False
    return isinstance(
        exc,
        (
            TimeoutError,
            KeyboardInterrupt,
            requests.Timeout,
            requests.ConnectionError,
            requests.exceptions.ChunkedEncodingError,
        ),
    )


def _later_daily_read(attempt):
    """Only an interrupted pinned GET can be retried in a different daily run."""
    if attempt["state"] == "started":
        return True
    if attempt["state"] != "failed" or attempt.get("validation_failed"):
        return False
    if attempt.get("interrupted") is True:
        return True
    # Old daily checkpoints recorded only the exception class. In fetch_capture
    # HTTPError and SSLError occur before any body is admitted. Never reuse
    # that response. A new direct, authenticated-as-before GET must pass every
    # check. New checkpoints distinguish denials from protocol errors.
    kind = attempt.get("error_type")
    return kind == "SSLError" or (
        kind == "HTTPError"
        and ("http_status" not in attempt or attempt["http_status"] in (403, 404))
    )


class SourceCache:
    """One writer; immutable bodies with atomic ledger updates and hash reentry."""

    def __init__(self, root, *, daily=None):
        self.root = Path(root)
        self.daily = daily
        if self.root.is_symlink():
            raise ValueError("Cache must not be a symlink")
        self.root.mkdir(parents=True, exist_ok=True)
        self.objects = self.root / "objects"
        self.objects.mkdir(exist_ok=True)
        self.path = self.root / "ledger.json"
        if self.objects.is_symlink() or self.path.is_symlink():
            raise ValueError("Cache paths must not be symlinks")
        self.data = (
            json.loads(self.path.read_bytes())
            if self.path.exists()
            else {
                "schema_version": 1,
                "direct": {},
                "mirror": {},
                "imports": {},
                "attempts": {},
                "classification": "retained_transport_not_statistical_acceptance",
                "production_writes": 0,
            }
        )
        if self.data.get("schema_version") != 1 or self.data.get("production_writes") != 0:
            raise ValueError("Invalid source ledger")
        for section in ("direct", "mirror"):
            for record in self.data[section].values():
                self.read(record)
        normalized = {}
        for key, record in self.data["direct"].items():
            canonical = identity(record["job"])
            literal = _sha(_json([record["job"]["endpoint"], record["job"]["parameters"]]))
            if key not in {canonical, literal}:
                raise ValueError("Direct source identity differs")
            if canonical in normalized:
                raise ValueError("Equivalent direct identities have conflicting retained originals")
            normalized[canonical] = record
        self.data["direct"] = normalized
        normalized_attempts = {}
        for key, record in self.data.get("direct_attempts", {}).items():
            canonical = identity(record["job"])
            literal = _sha(_json([record["job"]["endpoint"], record["job"]["parameters"]]))
            if key not in {canonical, literal}:
                raise ValueError("Failed direct identity differs")
            _merge_direct_failures(normalized_attempts, {canonical: record})
        self.data["direct_attempts"] = normalized_attempts
        for key, record in self.data["mirror"].items():
            revisions = record.get("revision_provenance", {})
            if "tree_revisions" in record:
                trees = record.pop("tree_revisions")
                if (
                    not isinstance(trees, list)
                    or not trees
                    or not all(isinstance(rev, str) for rev in trees)
                    or trees != sorted(set(trees))
                    or not isinstance(revisions, dict)
                    or not revisions.keys().isdisjoint(trees)
                ):
                    raise ValueError("Invalid retained tree revisions")
                record["revision_provenance"] = revisions
                revisions.update({rev: _tree_binding(record) for rev in trees})
            if (
                key != record["path"] + ":" + record["blob"]
                or git_blob(self.read(record)) != record["blob"]
                or not isinstance(revisions, dict)
                or any(
                    not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision)
                    for revision in (record["revision"], *revisions)
                )
                or record["revision"] in revisions
            ):
                raise ValueError("Archive blob or retained revision identity differs")

        for record in self.data.get("runs", {}).values():
            self._check_run_original(record)

    def unresolved_direct_attempts(self):
        unresolved = {}
        for key, record in self.data.get("direct_attempts", {}).items():
            resolution = record.get("resolution")
            source = self.data["direct"].get(key)
            if not (
                resolution
                and source
                and resolution.get("archive_sha256") == _RECOVERY_RESOLUTION["archive"]
                and resolution.get("response_sha256") == source["sha256"]
            ):
                unresolved[key] = record
        return unresolved

    def can_resume_daily(self, key, attempt):
        """A later run may retry a lost connection, never an invalid response."""
        run = attempt.get("daily_run", "")
        return (
            self.daily is not None
            and isinstance(run, str)
            and re.fullmatch("[0-9a-f]{32}", run)
            and run != self.daily.run_id
            and PATH.fullmatch(attempt.get("path", ""))
            and re.fullmatch("[0-9a-f]{40}", attempt.get("blob", ""))
            and re.fullmatch("[0-9a-f]{40}", attempt.get("revision", ""))
            and _valid_mirror_size(attempt["path"], attempt.get("bytes"))
            and key == attempt["path"] + ":" + attempt["blob"]
            and _later_daily_read(attempt)
        )

    def unresolved_transport_blocks(self):
        archive = {
            key: record
            for key, record in self.data["attempts"].items()
            if key not in self.data["mirror"] and not self.can_resume_daily(key, record)
        }
        runs = {
            key: {
                "state": record["receipt"]["state"],
                "seed_sha256": record["seed_sha256"],
                "error_type": record["receipt"].get("error_type"),
            }
            for key, record in self.data.get("runs", {}).items()
            if record.get("acquisition_blocked")
            or record["receipt"].get("state") == "failed_preserve_output_do_not_retry"
        }
        return {
            name: values
            for name, values in (("archive_attempts", archive), ("failed_runs", runs))
            if values
        }

    def require_transport_unblocked(self):
        if self.unresolved_transport_blocks():
            raise ValueError("Failed/interrupted transport requires explicit cloud diagnosis")

    def require_unblocked(self, jobs):
        self.require_transport_unblocked()
        blocked = self.unresolved_direct_attempts()
        if any(identity(job) in blocked for job in jobs):
            raise ValueError("Failed/interrupted direct request requires explicit cloud diagnosis")

    def mirror_record(self, *, path, blob, revision):
        """Return one reviewed revision binding for a content-addressed body."""
        record = self.data["mirror"].get(path + ":" + blob)
        if record is None or record["revision"] == revision:
            return record
        provenance = record.get("revision_provenance", {})
        if revision in provenance:
            return {**record, "revision": revision, "provenance": provenance[revision]}
        return None

    def read(self, record):
        parts = record.get("parts")
        if parts is None:
            return self._read_body(record)
        if (
            record.get("path") != MIRROR_RANGE_PATH
            or not isinstance(parts, list)
            or len(parts) != 2
            or any(set(part) != {"sha256", "bytes"} for part in parts)
            or [part["bytes"] for part in parts]
            != [
                MAX_CAPTURE_BYTES,
                record["bytes"] - MAX_CAPTURE_BYTES,
            ]
            or not MAX_CAPTURE_BYTES < record["bytes"] <= 2 * MAX_CAPTURE_BYTES
        ):
            raise ValueError("Invalid retained archive range inventory")
        raw = b"".join(self._read_body(part) for part in parts)
        if len(raw) != record["bytes"] or _sha(raw) != record["sha256"]:
            raise ValueError("Reassembled archive differs from retained original")
        return raw

    def _read_body(self, record):
        digest = record["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid source digest")
        path = self.objects / digest
        if path.is_symlink():
            raise ValueError("Source must not be a symlink")
        raw = path.read_bytes()
        if len(raw) != record["bytes"] or _sha(raw) != digest:
            raise ValueError("Retained original changed; no acquisition permitted")
        return raw

    def save(self):
        _write(self.path, self.data)

    def _body(self, raw):
        digest = _sha(raw)
        path = self.objects / digest
        _install_immutable(path, raw)
        record = {"sha256": digest, "bytes": len(raw)}
        self.read(record)
        return record

    def import_collection(self, archive, expected_sha256):
        """Authenticate the original container and every successful request first."""
        archive = Path(archive)
        if archive.stat().st_size > 20_000_000 or _sha(archive.read_bytes()) != expected_sha256:
            raise ValueError("Collection original differs")
        with zipfile.ZipFile(archive) as z:
            request = json.loads(z.read("collection-manifest.json"))["request"]
        legacy = "jobs" not in request
        if legacy:
            from tools.collect_rollover_q1_laptop import REQUEST

            if request != REQUEST:
                raise ValueError("Unknown legacy collection request")
            request_sha = _sha(_json(request))
            jobs = [
                {
                    "endpoint": endpoint,
                    "parameters": request["parameters"],
                    "source_file": f"sources/{endpoint}_0022600001_q1.json",
                }
                for endpoint in request["endpoints"]
            ]
        else:
            request_sha = validate_request(request)
            jobs = request["jobs"]
        incoming, failures = [], {}
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "verified"
            unpack(archive, request, output)
            report_raw = (output / "acquisition.json").read_bytes()
            report = json.loads(report_raw)
            if (
                (output / "sources/capture-attempt.json").read_bytes() != report_raw
                or report["request"] != request
                or report.get("request_sha256", request_sha if legacy else None) != request_sha
                or report["production_writes"] != 0
                or len(report["attempts"]) > len(jobs)
            ):
                raise ValueError("Collection attempt bindings differ")
            for index, (attempt, job) in enumerate(zip(report["attempts"], jobs, strict=False)):
                if not legacy and attempt["job"] != job:
                    raise ValueError("Collection attempt order differs")
                if not attempt.get(
                    "transport_complete", legacy and attempt.get("response_complete")
                ):
                    _retain_direct_failure(failures, job, attempt, expected_sha256, index)
                    continue
                raw = (output / job["source_file"]).read_bytes()
                if (
                    attempt.get("endpoint") != job["endpoint"]
                    or attempt.get("parameters") != job["parameters"]
                    or attempt.get("url") != "https://stats.nba.com/stats/" + job["endpoint"]
                    or attempt.get("source_file") != job["source_file"]
                    or attempt.get("http_status") != 200
                    or attempt.get("attempts") != 1
                    or attempt.get("response_complete") is not True
                    or attempt.get("error_type")
                    or len(raw) > 2_000_000
                    or len(raw) != attempt["response_bytes"]
                    or _sha(raw) != attempt["response_sha256"]
                    or not isinstance(json.loads(raw), dict)
                ):
                    raise ValueError("Completed source lacks exact successful transport evidence")
                previous = self.data["direct"].get(identity(job))
                if previous and previous["sha256"] != _sha(raw):
                    raise ValueError(
                        "Same direct identity has conflicting originals; reconcile explicitly"
                    )
                incoming.append((job, raw, attempt["finished_at"]))
        _merge_direct_failures(self.data["direct_attempts"], failures)
        for job, raw, captured_at in incoming:
            self.data["direct"][identity(job)] = {
                **self._body(raw),
                "job": job,
                "captured_at": captured_at,
                "original_zip_sha256": expected_sha256,
            }
        if (
            expected_sha256 == _RECOVERY_RESOLUTION["archive"]
            and request_sha == _RECOVERY_RESOLUTION["request"]
        ):
            for job, raw, _ in incoming:
                record = self.data["direct_attempts"].get(identity(job))
                if record and any(
                    f["origin_sha256"] == _RECOVERY_RESOLUTION["failed_archive"]
                    for f in record["failures"]
                ):
                    record["resolution"] = {
                        "archive_sha256": expected_sha256,
                        "response_sha256": _sha(raw),
                        "basis": "previously authenticated reviewed recovery",
                    }
        result = {"successful_sources": len(incoming), "original_path": str(archive.resolve())}
        self.data["imports"][expected_sha256] = result
        self.save()
        return result

    def import_run(self, archive, expected_sha256, seed_sha256):
        """Consume one returned runtime ZIP; preserve bytes, never qualify statistics.

        Every nested collection is authenticated in an isolated scratch cache.
        Only after all bounds, bindings and originals pass does one ledger update
        admit their successful transports. Failed/partial evidence stays explicit.
        """
        for digest in (expected_sha256, seed_sha256):
            if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError("Explicit outer ZIP and reviewed seed SHA256 required")
        archive = Path(archive)
        if archive.is_symlink() or archive.stat().st_size > 20_000_000:
            raise ValueError("Returned ZIP exceeds bounded regular-file protocol")
        payload = archive.read_bytes()
        if _sha(payload) != expected_sha256:
            raise ValueError("Returned ZIP differs from expected SHA256")
        previous = self.data.get("runs", {}).get(expected_sha256)
        missing_archive_bindings = {}
        if previous:
            if previous["seed_sha256"] != seed_sha256:
                raise ValueError("Returned ZIP belongs to another reviewed seed")
            self._check_run_original(previous)
            if previous.get("direct_attempt_tracking") == 3:
                for key in previous["completed_archive_blobs"]:
                    attempt = previous["archive_attempts"][key]
                    retained = self.mirror_record(
                        path=attempt["path"], blob=attempt["blob"], revision=attempt["revision"]
                    )
                    if retained is None:
                        missing_archive_bindings[key] = attempt["revision"]
                if not missing_archive_bindings:
                    return previous
        members, expanded, entries = _run_members(payload)
        receipts = [name for name in members if re.fullmatch(_RUN + r"/receipt\.json", name)]
        if len(receipts) != 1 or "state.json" not in members:
            raise ValueError("Returned ZIP needs exactly one run receipt and persistent state")
        receipt = json.loads(members[receipts[0]])
        state = json.loads(members["state.json"])
        failed = receipt.get("state") in {"failed_preserve_output_do_not_retry", "capture_stopped"}
        if (
            receipt.get("classification") != "unvalidated_acquisition_only"
            or receipt.get("seed_sha256") != seed_sha256
            or state.get("seed_sha256") != seed_sha256
            or receipt.get("production_writes") != 0
            or state.get("production_writes") != 0
            or receipt.get("statistical_acceptance") is not False
            or receipt.get("lag_hours") != 24
            or receipt.get("state")
            not in {
                "transport_complete",
                "no_missing_direct_requests",
                "failed_preserve_output_do_not_retry",
                "capture_stopped",
            }
        ):
            raise ValueError("Returned run/seed/acquisition-only bindings differ")
        if (
            receipt["state"] == "failed_preserve_output_do_not_retry"
            and state.get("blocked") is not True
        ):
            raise ValueError("Failed returned run must preserve its no-retry state")
        if (
            type(receipt.get("archive_requests")) is not int
            or not 0 <= receipt["archive_requests"] <= 32
            or type(receipt.get("archive_bytes")) is not int
            or not 0 <= receipt["archive_bytes"] <= 32_000_000
        ):
            raise ValueError("Returned archive transport bounds differ")
        blocked_files = set(state.get("blocked_files", []))
        planned = receipt.get("jobs", [])
        if len(planned) > 500:
            raise ValueError("Returned run exceeds500 direct requests")
        if planned:
            _run_request_from_jobs(planned)
        nested, loose, originals, evidence = [], {}, [], []
        with tempfile.TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            scratch = SourceCache(temporary / "cache")
            all_jobs, request_ids = [], set()
            for name, raw in members.items():
                evidence.append({"member": name, "sha256": _sha(raw), "bytes": len(raw)})
                match = re.fullmatch(r"batches/([a-f0-9]{64})/collection\.zip", name)
                if match:
                    inner, inner_size, inner_count = _run_members(raw)
                    expanded += inner_size
                    entries += inner_count
                    if expanded > 100_000_000 or entries > 2000:
                        raise ValueError("Nested return exceeds expanded/entry bounds")
                    manifest = json.loads(inner["collection-manifest.json"])
                    request = manifest["request"]
                    request_sha = validate_request(request)
                    if request_sha != match[1] or len(request["jobs"]) > 500:
                        raise ValueError("Nested request path/bounds differ")
                    report = json.loads(inner["acquisition.json"])
                    if report.get("canonical_period_accepted") is not False:
                        raise ValueError("Nested transport cannot claim statistical acceptance")
                    if receipt["state"] == "transport_complete" and (
                        report.get("transport_finished") is not True
                        or len(report["attempts"]) != len(request["jobs"])
                        or report.get("unattempted_jobs") != []
                        or not all(a.get("transport_complete") is True for a in report["attempts"])
                    ):
                        raise ValueError("Complete run contains an incomplete nested capture")
                    if request_sha in request_ids:
                        raise ValueError("Repeated nested request")
                    request_ids.add(request_sha)
                    all_jobs.extend(request["jobs"])
                    nested_path = temporary / (_sha(raw) + ".zip")
                    nested_path.write_bytes(raw)
                    result = scratch.import_collection(nested_path, _sha(raw))
                    nested.append(
                        {
                            "member": name,
                            "sha256": _sha(raw),
                            "request_sha256": request_sha,
                            "bytes": len(raw),
                            "successful_sources": result["successful_sources"],
                        }
                    )
                elif re.fullmatch(r"archive/[a-f0-9]{40}\.json", name):
                    if len(raw) > 8_000_000:
                        raise ValueError("Archive original exceeds8MB bound")
                    blob = name.removeprefix("archive/").removesuffix(".json")
                    matches = git_blob(raw) == blob
                    if not matches and (not failed or name not in blocked_files):
                        raise ValueError("Archive original differs from its Git blob")
                    originals.append(
                        {
                            "member": name,
                            "blob": blob,
                            "bytes": len(raw),
                            "sha256": _sha(raw),
                            "git_blob_matches": matches,
                            "classification": "unqualified_archive_original"
                            if matches
                            else "quarantined_partial_original",
                        }
                    )
                elif re.fullmatch(_RUN + r"/metadata/[0-9]{2}\.json", name):
                    if len(raw) > 2_000_000:
                        raise ValueError("Archive metadata exceeds2MB bound")
                    if not failed:
                        json.loads(raw)
                elif re.fullmatch(
                    r"batches/[a-f0-9]{64}/(?:acquisition|collection-manifest)\.json", name
                ) or re.fullmatch(r"batches/[a-f0-9]{64}/sources/[a-zA-Z0-9_-]+\.json", name):
                    if not failed:
                        raise ValueError("Loose batch originals require a failed run")
                    loose[name] = raw
                elif name not in {receipts[0], "state.json"}:
                    raise ValueError("Unexpected returned run member")
            if len(all_jobs) > 500 or len({identity(job) for job in all_jobs}) != len(all_jobs):
                raise ValueError("Nested run repeats requests or exceeds500 direct requests")
            if nested and all_jobs != planned:
                raise ValueError("Nested requests differ from run receipt plan")
            if not nested and planned and not failed:
                raise ValueError("Planned requests have no nested original capture")
            loose_jobs, loose_failures = _check_loose_batches(
                loose, expected_sha256, set(scratch.data["direct"]) | set(self.data["direct"])
            )
            _merge_direct_failures(scratch.data["direct_attempts"], loose_failures)
            if len(loose_jobs | {identity(job) for job in all_jobs}) > 500:
                raise ValueError("Returned run exceeds500 distinct direct requests")
            if receipt["state"] == "no_missing_direct_requests" and (nested or planned):
                raise ValueError("Empty delta cannot contain direct captures")
            archive_attempts, completed_archives = {}, {}
            original_by_blob = {item["blob"]: item for item in originals}
            for key, attempt in state.get("archive_attempts", {}).items():
                path, separator, blob = key.rpartition(":")
                if (
                    separator != ":"
                    or not PATH.fullmatch(path)
                    or not re.fullmatch(r"[a-f0-9]{40}", blob)
                    or attempt.get("state") not in {"started", "complete"}
                    or not re.fullmatch(r"[a-f0-9]{40}", attempt.get("revision", ""))
                ):
                    raise ValueError("Returned archive attempt identity/bounds differ")
                archive_attempts[key] = {
                    **attempt,
                    "path": path,
                    "blob": blob,
                    "outer_zip_sha256": expected_sha256,
                }
                original = original_by_blob.get(blob)
                if attempt["state"] == "complete" and original and original["git_blob_matches"]:
                    completed_archives[key] = {
                        "path": path,
                        "blob": blob,
                        "revision": attempt["revision"],
                        "sha256": original["sha256"],
                        "bytes": original["bytes"],
                        "provenance": {
                            "outer_zip_sha256": expected_sha256,
                            "member": original["member"],
                        },
                    }
            if missing_archive_bindings:
                # Earlier ledgers could replace a same-body binding. Restore only
                # the missing revisions from the now revalidated immutable capture.
                mirror = json.loads(json.dumps(self.data["mirror"]))
                for key, revision in missing_archive_bindings.items():
                    record = completed_archives.get(key)
                    if record is None or record["revision"] != revision:
                        raise ValueError("Preserved returned run archive binding differs")
                    self.read(record)
                    _retain_mirror_revision(mirror, record)
                next_data = {**self.data, "mirror": mirror}
                _write(self.path, next_data)
                self.data = next_data
                return previous
            for key, record in scratch.data["direct"].items():
                previous_source = self.data["direct"].get(key)
                if previous_source and previous_source["sha256"] != record["sha256"]:
                    raise ValueError(
                        "Returned source conflicts with an existing successful original"
                    )
            # All archive/nested/loose metadata has passed. Objects written below
            # remain unreferenced if an I/O failure prevents the final atomic ledger.
            import_root = self.root / "run-imports"
            if import_root.is_symlink():
                raise ValueError("Run import path must not be a symlink")
            import_root.mkdir(exist_ok=True)
            _preserve_zip(import_root / (expected_sha256 + ".zip"), payload)
            next_data = json.loads(json.dumps(self.data))
            _merge_direct_failures(next_data["direct_attempts"], scratch.data["direct_attempts"])
            next_data["attempts"].update(archive_attempts)
            for record in completed_archives.values():
                _retain_mirror_revision(next_data["mirror"], record)
            for item in nested:
                path = import_root / (item["sha256"] + ".collection.zip")
                _preserve_zip(path, members[item["member"]])
                item["original_path"] = str(path.resolve())
                next_data["imports"][item["sha256"]] = {
                    "successful_sources": item["successful_sources"],
                    "original_path": str(path.resolve()),
                    "outer_zip_sha256": expected_sha256,
                }
            for key, record in scratch.data["direct"].items():
                self._body(scratch.read(record))
                next_data["direct"][key] = record
            for item in originals:
                self._body(members[item["member"]])
            result = {
                "classification": "authenticated_run_transport_not_statistical_acceptance",
                "outer_sha256": expected_sha256,
                "bytes": len(payload),
                "original_path": str((import_root / (expected_sha256 + ".zip")).resolve()),
                "seed_sha256": seed_sha256,
                "receipt": receipt,
                "nested_collections": nested,
                "archive_originals": originals,
                "evidence_files": evidence,
                "loose_failed_files": sorted(loose),
                "successful_sources": len(scratch.data["direct"]),
                "failed_or_interrupted": failed,
                "direct_attempt_tracking": 3,
                "acquisition_blocked": state.get("blocked") is True,
                "archive_attempts": archive_attempts,
                "completed_archive_blobs": sorted(completed_archives),
                "blocked_direct_attempts": sorted(scratch.unresolved_direct_attempts()),
                "production_writes": 0,
            }
            next_data.setdefault("runs", {})[expected_sha256] = result
            previous_data = self.data
            self.data = next_data
            try:
                self.save()
            except BaseException:
                self.data = previous_data
                raise
        return result

    def _check_run_original(self, record):
        path = self.root / "run-imports" / (record["outer_sha256"] + ".zip")
        if (
            (self.root / "run-imports").is_symlink()
            or path.is_symlink()
            or path.stat().st_size != record["bytes"]
            or _sha(path.read_bytes()) != record["outer_sha256"]
        ):
            raise ValueError("Preserved returned run ZIP changed")
        for item in record["archive_originals"]:
            self.read(item)

    def import_mirror_manifest(self, manifest, sources):
        """Reuse a retained acquisition's exact files before planning archive deltas."""
        document = json.loads(Path(manifest).read_bytes())
        root = Path(sources).resolve()
        if (
            not re.fullmatch(r"[0-9a-f]{40}", document["revision"])
            or len(document["files"]) > 2000
            or sum(item["bytes"] for item in document["files"]) > 100_000_000
        ):
            raise ValueError("Retained source import exceeds bounded protocol")
        incoming = []
        for item in document["files"]:
            original = root / item["file"]
            path = original.resolve()
            if (
                not path.is_relative_to(root)
                or original.is_symlink()
                or not _valid_mirror_size(item["path"], path.stat().st_size)
            ):
                raise ValueError("Unsafe retained source path")
            raw = path.read_bytes()
            if (
                len(raw) != item["bytes"]
                or _sha(raw) != item["sha256"]
                or git_blob(raw) != item["sha"]
                or not PATH.fullmatch(item["path"])
            ):
                raise ValueError("Retained mirror source differs")
            incoming.append((item, raw))
        if len(incoming) > 2000 or sum(len(raw) for _, raw in incoming) > 100_000_000:
            raise ValueError("Retained source import exceeds bounded protocol")
        for item, raw in incoming:
            self.import_mirror(
                raw,
                path=item["path"],
                blob=item["sha"],
                revision=document["revision"],
                provenance=item,
            )
        return {"reused_originals": len(incoming), "production_writes": 0}

    def import_mirror(self, raw, *, path, blob, revision, provenance):
        if (
            not PATH.fullmatch(path)
            or not re.fullmatch(r"[0-9a-f]{40}", revision)
            or not _valid_mirror_size(path, len(raw))
            or git_blob(raw) != blob
        ):
            raise ValueError("Pinned current-season archive identity differs")
        if len(raw) <= MAX_CAPTURE_BYTES:
            body = self._body(raw)
        else:
            body = {
                "sha256": _sha(raw),
                "bytes": len(raw),
                "parts": [
                    self._body(raw[:MAX_CAPTURE_BYTES]),
                    self._body(raw[MAX_CAPTURE_BYTES:]),
                ],
            }
        _retain_mirror_revision(
            self.data["mirror"],
            {
                **body,
                "path": path,
                "blob": blob,
                "revision": revision,
                "provenance": provenance,
            },
        )
        self.save()


def due_population(schedule, games, checked_at):
    if checked_at.tzinfo is None:
        raise ValueError("Freshness check must have an explicit timezone")
    due = _missing_due_game_ids(schedule, games.iloc[:0], checked_at, SEASON, KIND)
    missing = _missing_due_game_ids(schedule, games, checked_at, SEASON, KIND)
    if due is None or missing is None:
        raise ValueError("Exact current due population is unknown; preserve readiness failure")
    return {
        "checked_at": checked_at.isoformat(),
        "lag_hours": 24,
        "due_game_ids": list(due),
        "missing_due_game_ids": list(missing),
        "final_acceptance_requires_new_freshness_check": True,
    }


def period_count(document, game_id):
    """Require both team arrays and root metadata; ambiguity never implies no OT."""
    box = document["boxScoreSummary"]
    if box["gameId"] != game_id:
        raise ValueError("Summary game identity differs")
    sides = [box[side]["periods"] for side in ("homeTeam", "awayTeam")]
    numbers = [[row["period"] for row in side] for side in sides]
    count = len(numbers[0])
    if (
        not 4 <= count <= 14
        or any(rows != list(range(1, count + 1)) for rows in numbers)
        or box["period"] != count
    ):
        raise ValueError("Summary period metadata ambiguous; qualified evidence required")
    return count


def direct_delta(cache, due_ids, *, period_counts=None):
    """Six required windows, OT only from qualified evidence; cache suppresses repeats."""
    cache.require_transport_unblocked()
    jobs, unresolved = [], []
    period_counts = period_counts or {}
    for gid in sorted(set(due_ids)):
        if not re.fullmatch(r"00226\d{5}", gid):
            raise ValueError("Invalid current-season due game")
        count = period_counts.get(gid)
        if count is None:
            unresolved.append(gid)
        elif type(count) is not int or not 4 <= count <= 14:
            raise ValueError("Invalid qualified period count")
        windows = [*list(WINDOWS)[:6], *(["ot"] if count and count > 4 else [])]
        for label in windows:
            start, end = WINDOWS[label]
            for endpoint in ("boxscoretraditionalv3", "boxscoreadvancedv3"):
                job = {
                    "endpoint": endpoint,
                    "parameters": {
                        "GameID": gid,
                        "StartPeriod": start,
                        "EndPeriod": end,
                        "RangeType": 1,
                        "StartRange": 0,
                        "EndRange": 28800,
                    },
                    "source_file": f"sources/{endpoint}_{gid}_{label}.json",
                }
                if identity(job) not in cache.data["direct"]:
                    jobs.append(job)
    cache.require_unblocked(jobs)
    return {
        "jobs": jobs,
        "period_population_unresolved": unresolved,
        "statistical_acceptance": False,
        "production_writes": 0,
    }


def _metadata_auth(request):
    """Use the read-only job token only for fixed GitHub metadata requests."""
    if (
        os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("GITHUB_REPOSITORY") == "Bet-Zero/nbatools"
        and (token := os.getenv("GITHUB_TOKEN"))
    ):
        request.headers["Authorization"] = f"Bearer {token}"
    return request


def _directory(endpoint):
    if endpoint not in (
        *CURRENT_FILES,
        *PERIOD_EVIDENCE_ENDPOINTS,
        "boxscoreadvancedv3",
        "leaguegamelog",
    ):
        raise ValueError("Unapproved daily mirror directory")
    suffix = "" if endpoint in {"scheduleleaguev2", "playerindex"} else "/" + MIRROR_SEASON
    return f"nba_stats/json/{endpoint}{suffix}"


def _mirror_metadata(resource, *, daily=None):
    direct = re.fullmatch(r"git/trees/[0-9a-f]{40}:nba_stats/json/([a-z0-9]+)(?:/2027)?", resource)
    if direct:
        if resource.split(":")[1] != _directory(direct[1]):
            raise ValueError("Unexpected mirror metadata directory")
    elif not re.fullmatch(r"commits\?per_page=1|git/(?:commits|trees)/[0-9a-f]{40}", resource):
        raise ValueError("Unexpected mirror metadata resource")
    if daily:
        daily.reserve(1, MAX_METADATA_BYTES)
    with (
        _DirectArchiveSession() as session,
        session.get(
            f"{MIRROR_API}/{resource}",
            auth=_metadata_auth,
            headers={"Accept": "application/vnd.github+json", "Accept-Encoding": "identity"},
            allow_redirects=False,
            stream=True,
            timeout=(5, 15),
        ) as response,
    ):
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Mirror metadata requires a direct HTTP 200")
        if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
            raise ValueError("Mirror metadata requires identity response encoding")
        body = bytearray()
        deadline = time.monotonic() + 20
        for chunk in response.iter_content(65_536):
            body.extend(chunk)
            if len(body) > MAX_METADATA_BYTES or time.monotonic() > deadline:
                raise ValueError("Mirror metadata exceeded its response budget")
    if daily:
        daily.bytes -= MAX_METADATA_BYTES - len(body)
        daily.check_time()
    return json.loads(body)


def _immediate_retry(exc):
    """Honor throttling and backoff. A literal zero requests no extra delay."""
    if isinstance(exc, requests.HTTPError):
        response = exc.response
        delay = getattr(response, "headers", {}).get("Retry-After")
        if getattr(response, "status_code", None) == 429 or delay not in (None, "0"):
            return False
    return _interrupted(exc)


def retry_daily(fetch, daily):
    """One retry of a transient read. Each attempt reserves its own full allowance."""
    try:
        return fetch()
    except Exception as exc:
        if not daily or not _immediate_retry(exc):
            raise
        daily.check_time(1)
        time.sleep(0.5)
        return fetch()


def _metadata(resource, daily):
    if not daily:
        return _mirror_metadata(resource)
    return retry_daily(lambda: _mirror_metadata(resource, daily=daily), daily)


def daily_directory(revision, endpoint, daily):
    """Read one non-recursive tree at the immutable commit:path and verify its object ID."""
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Invalid directory revision")
    tree = _metadata(f"git/trees/{revision}:{_directory(endpoint)}", daily)
    records, body = {}, bytearray()
    for row in tree["tree"]:
        name = row["path"]
        if (
            name in records
            or not name
            or "/" in name
            or "\0" in name
            or not re.fullmatch("[0-9a-f]{40}", row["sha"])
            or (row["mode"], row["type"]) not in {("100644", "blob"), ("040000", "tree")}
        ):
            raise ValueError("Invalid or duplicate Git directory member")
        records[name] = row
        body.extend((row["mode"].lstrip("0") + " " + name + "\0").encode())
        body.extend(bytes.fromhex(row["sha"]))
    digest = hashlib.sha1(f"tree {len(body)}\0".encode() + body).hexdigest()
    if tree["truncated"] is not False or tree["sha"] != digest:
        raise ValueError("Mirror directory is incomplete or differs from its Git identity")
    return records


def _mirror_tree(sha, *, daily=None):
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Full immutable mirror tree identity required")
    tree = _metadata(f"git/trees/{sha}", daily)
    if tree["sha"] != sha or tree["truncated"] is not False:
        raise ValueError("Mirror tree identity or completeness differs")
    entries = {row["path"]: row for row in tree["tree"]}
    if len(entries) != len(tree["tree"]):
        raise ValueError("Mirror tree has duplicate names")
    return entries


def _valid_mirror_size(path, size):
    limit = MAX_CAPTURE_BYTES * (2 if path == MIRROR_RANGE_PATH else 1)
    return type(size) is int and 0 < size <= limit


def _mirror_request_count(job):
    return 1 + int(job["bytes"] > MAX_CAPTURE_BYTES)


def discover_mirror(
    revision=None,
    *,
    include_summaries=False,
    include_period_evidence=False,
    cache=None,
    core_only=False,
    current=False,
):
    """Inventory pinned source metadata, optionally limited to the three core files."""
    if current and (core_only or include_summaries or include_period_evidence):
        raise ValueError("Routine current inventory cannot include other source families")
    if core_only and (include_summaries or include_period_evidence):
        raise ValueError("Core-only discovery cannot include supplemental source families")
    daily = cache.daily if cache is not None else None
    if revision is None:
        (commit,) = _metadata("commits?per_page=1", daily)
        metadata = commit["commit"]
    elif re.fullmatch(r"[0-9a-f]{40}", revision):
        commit = metadata = _metadata(f"git/commits/{revision}", daily)
    else:
        raise ValueError("Full immutable mirror revision required")
    if not re.fullmatch(r"[0-9a-f]{40}", commit["sha"]) or (
        revision is not None and commit["sha"] != revision
    ):
        raise ValueError("Mirror revision identity differs")

    def subtree(tree, name):
        row = tree[name]
        if row["type"] != "tree":
            raise ValueError("Mirror source directory is not a Git tree")
        return _mirror_tree(row["sha"], daily=daily)

    direct = current and daily is not None
    if not direct:
        root = _mirror_tree(metadata["tree"]["sha"], daily=daily)
        source = subtree(subtree(root, "nba_stats"), "json")
    entries = {}
    endpoints = list(MIRROR_CORE_FILES)
    if current:
        endpoints = list(CURRENT_FILES)
    elif not core_only:
        endpoints = [*MIRROR_FILES, "commonteamroster", "boxscoretraditionalv3"]
        if include_period_evidence:
            endpoints.extend(PERIOD_EVIDENCE_ENDPOINTS[1:])
        elif include_summaries:
            endpoints.append("boxscoresummaryv3")
    for endpoint in endpoints:
        if direct:
            tree = daily_directory(commit["sha"], endpoint, daily)
            path = _directory(endpoint)
        else:
            tree = subtree(source, endpoint)
            path = f"nba_stats/json/{endpoint}"
            if endpoint not in {"scheduleleaguev2", "playerindex"}:
                tree = subtree(tree, MIRROR_SEASON)
                path += f"/{MIRROR_SEASON}"
        if current and CURRENT_FILES[endpoint]:
            tree = {name: tree[name] for name in CURRENT_FILES[endpoint]}
        elif endpoint in MIRROR_FILES:
            tree = {name: tree[name] for name in (MIRROR_FILES[endpoint],)}
        records = []
        for name, row in sorted(tree.items()):
            member = f"{path}/{name}"
            if not PATH.fullmatch(member):
                continue
            if row["type"] != "blob" or row["mode"] != "100644":
                raise ValueError("Mirror capture is not a regular Git blob")
            if not re.fullmatch(r"[0-9a-f]{40}", row["sha"]) or not _valid_mirror_size(
                member, row["size"]
            ):
                raise ValueError("Invalid bounded archive inventory")
            records.append({"path": member, "sha": row["sha"], "size": row["size"]})
        if not records:
            raise ValueError(f"No current-season mirror entries for {endpoint}")
        entries[endpoint] = records
    inventory = {
        "revision": commit["sha"],
        "revision_committed_at": metadata["committer"]["date"],
        "entries": entries,
        "classification": "transport_inventory_only",
        "production_writes": 0,
    }
    if cache is not None:
        cache.require_transport_unblocked()
        bindings = []
        for records in entries.values():
            for row in records:
                path, blob = row["path"], row["sha"]
                retained = cache.data["mirror"].get(path + ":" + blob)
                if retained is None:
                    continue
                if retained["bytes"] != row["size"]:
                    raise ValueError("Mirror metadata size differs from the retained blob")
                if cache.mirror_record(path=path, blob=blob, revision=commit["sha"]) is None:
                    bindings.append(
                        {
                            **retained,
                            "revision": commit["sha"],
                            "provenance": {"basis": "github_git_tree", **row},
                        }
                    )
        for binding in bindings:
            _retain_mirror_revision(cache.data["mirror"], binding)
        if bindings:
            cache.save()
        inventory["new_cached_revision_bindings"] = len(bindings)
    return inventory


def traditional_blobs(revision, *, daily=None):
    """Read just the prior Traditional tree on initial handoff. Never fetch old game bodies."""
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Missing prior Traditional source revision")
    if daily:
        tree = daily_directory(revision, "boxscoretraditionalv3", daily)
    else:
        commit = _metadata(f"git/commits/{revision}", daily)
        if commit["sha"] != revision:
            raise ValueError("Prior Traditional commit differs")
        tree = _mirror_tree(commit["tree"]["sha"], daily=daily)
        for part in ("nba_stats", "json", "boxscoretraditionalv3", MIRROR_SEASON):
            if tree[part]["type"] != "tree":
                raise ValueError("Invalid prior Traditional tree")
            tree = _mirror_tree(tree[part]["sha"], daily=daily)
    return {
        name[:-5]: row["sha"]
        for name, row in tree.items()
        if re.fullmatch(r"00226[0-9]{5}\.json", name) and row["type"] == "blob"
    }


def mirror_delta(cache, inventory, due_ids, *, core_only=False):
    cache.require_transport_unblocked()
    revision = inventory["revision"]
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Full immutable mirror revision required")
    due_ids = set(due_ids)
    selected = {}
    for entry in inventory["entries"].values():
        for item in entry if isinstance(entry, list) else [entry]:
            path = item["path"]
            if not PATH.fullmatch(path) or (core_only and path not in MIRROR_CORE_PATHS):
                continue
            game = re.search(r"/(00226\d{5})\.json$", path)
            if game and game[1] not in due_ids:
                continue
            blob, size = item["sha"], item["size"]
            if not re.fullmatch(r"[0-9a-f]{40}", blob) or not _valid_mirror_size(path, size):
                raise ValueError("Invalid bounded archive inventory")
            row = {"path": path, "blob": blob, "bytes": size, "revision": revision}
            if selected.setdefault(path, row) != row:
                raise ValueError("Conflicting entries for one archive path")
    jobs = [
        row
        for path, row in sorted(selected.items())
        if path + ":" + row["blob"] not in cache.data["mirror"]
    ]
    return {
        "revision": revision,
        "jobs": jobs,
        "planned_requests": sum(map(_mirror_request_count, jobs)),
        "planned_response_bytes": sum(row["bytes"] for row in jobs),
        "reused_originals": len(selected) - len(jobs),
        "classification": "transport_staging_only",
        "production_writes": 0,
    }


def period_evidence_plan(cache, inventory, game_ids):
    """Select the exact archived originals needed for a bounded clock and score proof."""
    if (
        not game_ids
        or len(game_ids) != len(set(game_ids))
        or not all(re.fullmatch(r"00226\d{5}", game) for game in game_ids)
    ):
        raise ValueError("Exact unique current-season game IDs required")
    entries = {}
    wanted = set(game_ids)
    for endpoint in PERIOD_EVIDENCE_ENDPOINTS:
        prefix = f"nba_stats/json/{endpoint}/{MIRROR_SEASON}"
        eligible = {f"{prefix}/{gid}.json" for gid in wanted}
        rows = [row for row in inventory["entries"].get(endpoint, []) if row["path"] in eligible]
        if len(rows) != len(eligible) or {row["path"] for row in rows} != eligible:
            raise ValueError(f"The pinned inventory lacks an exact {endpoint} source set")
        entries[endpoint] = rows
    return {
        "mirror": mirror_delta(cache, {**inventory, "entries": entries}, wanted),
        "game_ids": sorted(wanted),
        "production_writes": 0,
        "canonical_period_rows_accepted": 0,
    }


def period_clock_proof(cache, inventory, game_id):
    from tools.period_event_evidence import rotation_clock_facts

    records = _period_source_records(cache, inventory, game_id)
    proof = rotation_clock_facts(
        cache.read(records["gamerotation"]),
        cache.read(records["boxscoretraditionalv3"]),
        cache.read(records["boxscoresummaryv3"]),
    )
    if proof["game_id"] != game_id:
        raise ValueError("Verified rotation game does not match the requested archive game")
    return {**proof, "mirror_revision": inventory["revision"], "production_writes": 0}


def _period_source_records(cache, inventory, game_id):
    selection = period_evidence_plan(cache, inventory, [game_id])
    if selection["mirror"]["jobs"]:
        raise ValueError("The exact archived period inputs must be staged first")
    records = {}
    revision = inventory["revision"]
    for endpoint in PERIOD_EVIDENCE_ENDPOINTS:
        path = f"nba_stats/json/{endpoint}/{MIRROR_SEASON}/{game_id}.json"
        (entry,) = [item for item in inventory["entries"][endpoint] if item["path"] == path]
        record = cache.mirror_record(path=path, blob=entry["sha"], revision=revision)
        if record is None:
            raise ValueError("Cached period input has no binding to the selected revision")
        records[endpoint] = record
    return records


def observe_period_batch(cache, inventory, game_ids):
    from tools.period_event_evidence import observe_period_sources

    if not game_ids or len(game_ids) != len(set(game_ids)) or len(game_ids) > MAX_REQUESTS:
        raise ValueError("A bounded set of unique period-game identities is required")
    results = {}
    for game_id in sorted(game_ids):
        records = _period_source_records(cache, inventory, game_id)
        result = observe_period_sources(
            game_id=game_id,
            **{endpoint: cache.read(record) for endpoint, record in records.items()},
        )
        results[game_id] = {
            **result,
            "source_sha256": {name: record["sha256"] for name, record in records.items()},
        }
    return {
        "mirror_revision": inventory["revision"],
        "games": results,
        "canonical_period_rows_accepted": 0,
        "production_writes": 0,
    }


def stage_mirror(
    cache, plan, *, max_requests=MAX_REQUESTS, max_bytes=MAX_BYTES, max_seconds=MAX_SECONDS
):
    """Reuse complete originals. A daily transport can resume an earlier interruption."""
    cache.require_transport_unblocked()
    if not (
        1 <= max_requests <= MAX_REQUESTS
        and 1 <= max_bytes <= MAX_BYTES
        and 31 <= max_seconds <= MAX_SECONDS
    ):
        raise ValueError("Archive run bounds exceed reviewed protocol")
    jobs = plan["jobs"]
    if len(jobs) > max_requests or len({j["path"] for j in jobs}) != len(jobs):
        raise ValueError("Archive delta exceeds finite run bounds")
    for job in jobs:
        if (
            not PATH.fullmatch(job["path"])
            or not re.fullmatch(r"[0-9a-f]{40}", job["blob"])
            or job["revision"] != plan["revision"]
            or not re.fullmatch(r"[0-9a-f]{40}", job["revision"])
            or not _valid_mirror_size(job["path"], job["bytes"])
        ):
            raise ValueError("Invalid pinned archive job")
    if (
        sum(job["bytes"] for job in jobs) > max_bytes
        or sum(map(_mirror_request_count, jobs)) > max_requests
    ):
        raise ValueError("Archive delta exceeds finite run bounds")
    started, completed = time.monotonic(), 0
    for job in jobs:
        key = job["path"] + ":" + job["blob"]
        if key in cache.data["mirror"]:
            continue
        prior = cache.data["attempts"].get(key)
        if prior is not None and not cache.can_resume_daily(key, prior):
            raise ValueError("Prior failed/interrupted archive request requires diagnosis")
        requests_needed = _mirror_request_count(job)
        if time.monotonic() - started + 31 * requests_needed > max_seconds:
            return {"state": "elapsed_limit", "completed": completed, "production_writes": 0}
        attempt = {**job, "state": "started", "started_at": datetime.now(UTC).isoformat()}
        name = _sha(key.encode())
        if cache.daily:
            cache.daily.reserve(requests_needed, job["bytes"])
            attempt["daily_run"] = cache.daily.run_id
            # Never overwrite a partial body, including a successful first range.
            name += "." + cache.daily.run_id
            if prior is not None:
                cache.data.setdefault("daily_interruptions", []).append(prior)
        cache.data["attempts"][key] = attempt
        cache.save()
        destination = cache.root / (name + ".original")
        try:
            if requests_needed == 1:
                source = _daily_body(job, destination, cache, attempt)
                captures = [destination]
            else:
                captures, source = _fetch_mirror_ranges(job, destination, daily=cache.daily)
            if cache.daily:
                # Until verification completes, an abrupt runner exit leaves
                # only "started" on disk. A diagnosed invalid response is held.
                attempt["state"] = "validating"
            raw = b"".join(path.read_bytes() for path in captures)
            if len(raw) != job["bytes"]:
                raise ValueError("Archive body differs from pinned inventory size")
            cache.import_mirror(
                raw, path=job["path"], blob=job["blob"], revision=job["revision"], provenance=source
            )
            attempt["state"] = "completed"
            completed += 1
        except BaseException as exc:
            if cache.daily:
                if isinstance(exc, requests.HTTPError):
                    attempt["http_status"] = getattr(exc.response, "status_code", None)
                if attempt["state"] == "started" and _interrupted(exc):
                    attempt["interrupted"] = True
                if attempt["state"] == "validating":
                    attempt["validation_failed"] = True
            attempt.update(state="failed", error_type=type(exc).__name__)
            cache.save()
            raise
        cache.save()
        if cache.daily:
            cache.daily.check_time()
        for path in captures:
            path.unlink()
    return {
        "state": "transport_staged_not_qualified",
        "completed": completed,
        "production_writes": 0,
    }


def _daily_body(job, destination, cache, attempt):
    def fetch():
        return fetch_capture(
            job["path"],
            destination,
            job["revision"],
            direct_200=True,
            max_body_bytes=job["bytes"],
        )

    try:
        return fetch()
    except Exception as exc:
        # Never overwrite a partial body or retry a failed integrity check.
        if not cache.daily or destination.exists() or not _immediate_retry(exc):
            raise
        try:
            cache.daily.reserve(1, job["bytes"])
        except (ValueError, TimeoutError):
            raise exc from None
        attempt["retry_after"] = type(exc).__name__
        cache.save()
        time.sleep(0.5)
        cache.daily.check_time(1)
        return fetch()


def _fetch_mirror_ranges(job, destination, *, daily=None):
    """Retain both separate originals if the second range or complete Git hash fails."""
    total = job["bytes"]
    paths, receipts = [], []
    for start, end in ((0, MAX_CAPTURE_BYTES - 1), (MAX_CAPTURE_BYTES, total - 1)):
        if daily:
            daily.check_time(1)
        path = destination.with_name(f"{destination.name}.{start}")
        receipts.append(
            fetch_capture(
                job["path"],
                path,
                job["revision"],
                max_body_bytes=end - start + 1,
                byte_range=(start, end, total),
            )
        )
        paths.append(path)
    return paths, {"basis": "github_raw_http_ranges", "ranges": receipts}


def readiness_dependencies(cutoff):
    """Explicit finite November4 source-basis probes; never retry their originals."""
    from nba_api.stats.endpoints import LeagueDashPlayerStats, LeagueDashTeamStats

    from tools.collect_rollover_readiness_laptop import DIAGNOSTIC_GAME_IDS

    diagnostics = []
    for gid, label in [
        (gid, label) for gid in sorted(DIAGNOSTIC_GAME_IDS) for label in list(WINDOWS)[:6]
    ]:
        first, last = WINDOWS[label]
        for endpoint in ("boxscoretraditionalv3", "boxscoreadvancedv3"):
            diagnostics.append(
                {
                    "endpoint": endpoint,
                    "parameters": {
                        "GameID": gid,
                        "StartPeriod": first,
                        "EndPeriod": last,
                        "RangeType": 2,
                        "StartRange": (first - 1) * 7200,
                        "EndRange": last * 7200,
                    },
                    "source_file": f"sources/{endpoint}_{gid}_{label}_range2.json",
                }
            )
    diagnostics.append(
        {
            "endpoint": "boxscoretraditionalv3",
            "parameters": {
                "GameID": "0022600172",
                **dict.fromkeys(
                    ["StartPeriod", "EndPeriod", "RangeType", "StartRange", "EndRange"], "0"
                ),
            },
            "source_file": "sources/boxscoretraditionalv3_0022600172_full.json",
        }
    )
    snapshots = []
    for cls in (LeagueDashPlayerStats, LeagueDashTeamStats):
        obj = cls(
            season=SEASON,
            season_type_all_star=KIND,
            measure_type_detailed_defense="Advanced",
            per_mode_detailed="PerGame",
            date_from_nullable="",
            date_to_nullable=cutoff,
            get_request=False,
        )
        snapshots.append(
            {
                "endpoint": obj.endpoint,
                "parameters": obj.parameters,
                "source_file": f"sources/{obj.endpoint}_advanced_snapshot.json",
            }
        )
    return diagnostics, snapshots


def build_reusable_bundle(
    cache,
    destination,
    *,
    schedule_raw,
    schedule_blob,
    summaries,
    base_generation,
    base_manifest_sha256,
    dependencies=(),
    snapshot_templates=(),
):
    """One reusable no-install launcher; only finite approved source templates.

    summaries maps each already qualified game to its pinned blob and period count;
    None explicitly preserves a metadata ambiguity. Seed successes retain original
    ZIP hashes; full original bytes stay in GitHub staging and the cloud cache.
    """
    import base64
    import zlib

    from tools.capture_launchers import MAC_LAUNCHER, WINDOWS_LAUNCHER

    if (
        git_blob(schedule_raw) != schedule_blob
        or not re.fullmatch(r"[0-9a-f]{64}", base_manifest_sha256)
        or not base_generation
    ):
        raise ValueError("Reusable package source/base binding differs")
    for gid, item in summaries.items():
        if (
            not re.fullmatch(r"00226\d{5}", gid)
            or not re.fullmatch(r"[0-9a-f]{40}", item["blob"])
            or (
                item["periods"] is not None
                and (type(item["periods"]) is not int or not 4 <= item["periods"] <= 14)
            )
        ):
            raise ValueError("Invalid qualified Summary seed")
    seed = {
        "schema_version": 1,
        "season": SEASON,
        "base_generation": base_generation,
        "base_manifest_sha256": base_manifest_sha256,
        "successes": {
            key: {
                "job": value["job"],
                "sha256": value["sha256"],
                "original_zip_sha256": value["original_zip_sha256"],
            }
            for key, value in cache.data["direct"].items()
        },
        "schedule": {"blob": schedule_blob, "body_base64": base64.b64encode(schedule_raw).decode()},
        "summaries": summaries,
        "dependencies": list(dependencies),
        "snapshot_templates": list(snapshot_templates),
        "production_writes": 0,
    }
    blocked = cache.unresolved_direct_attempts()
    if blocked:
        seed["blocked_attempts"] = blocked
    transport_blocks = cache.unresolved_transport_blocks()
    if transport_blocks:
        seed["transport_blocks"] = transport_blocks
    extra = [*dependencies, *snapshot_templates]
    if extra:
        validate_request(
            {
                "status": "collection_requirement_not_publication_approval",
                "season": SEASON,
                "season_type": KIND,
                "base_generation": base_generation,
                "base_manifest_sha256": base_manifest_sha256,
                "jobs": extra,
                "maximum_requests": len(extra),
                "attempts_per_job": 1,
                "timeout_seconds": 30,
                "response_limit_bytes": 2_000_000,
                "minimum_interval_seconds": 1,
                "maximum_elapsed_seconds": 43_200,
            }
        )
    collector = Path(__file__).with_name("collect_rollover_readiness_laptop.py").read_text()
    collector = collector.rsplit('\nif __name__ == "__main__":', 1)[0]
    runtime = Path(__file__).with_name("readiness_refresh_laptop.py").read_text()
    runtime = runtime.replace("from __future__ import annotations\n", "", 1)
    encoded = base64.b64encode(zlib.compress(_json(seed))).decode()
    runtime = runtime.replace(
        "SEED = None", f"SEED = json.loads(zlib.decompress(base64.b64decode({encoded!r})))", 1
    )
    source = collector + "\n\n" + runtime
    compile(source, "run_capture.py", "exec")
    instructions = (
        "Open Run Capture.command (Mac) or Run Capture.bat (Windows). It uses the existing "
        "Python/nba_api and installs nothing. Keep this entire folder between invocations.\n"
        "Each launch discovers the latest immutable public archive schedule/Summary catalog, "
        "keeps the24-hour due rule, reuses every previous success, and captures a finite delta "
        "of at most40games/500direct requests. One attempt per new request;30s/2MB limits; "
        "no timer and no publication. Known source disagreements stay quarantined.\n"
        "Return readiness-refresh/current-run.zip, including after a failure. Preserve the "
        "folder for cloud diagnosis; failed/interrupted requests are never retried automatically.\n"
        "This is source acquisition only. No dataset or freshness acceptance is granted.\n"
    )
    with Path(destination).open("xb") as handle:
        with zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("run_capture.py", source)
            command = zipfile.ZipInfo("Run Capture.command")
            command.create_system = 3
            command.external_attr = 0o100755 << 16
            mac = MAC_LAUNCHER.replace(
                "readiness-capture/collection.zip", "readiness-refresh/current-run.zip"
            )
            windows = WINDOWS_LAUNCHER.replace(
                "readiness-capture\\collection.zip", "readiness-refresh\\current-run.zip"
            )
            z.writestr(command, mac)
            z.writestr("Run Capture.bat", windows.replace("\n", "\r\n"))
            z.writestr("READ ME.txt", instructions)
    return {
        "seed_sha256": _sha(_json(seed)),
        "seed_successes": len(seed["successes"]),
        "owner_bundle_sha256": _sha(Path(destination).read_bytes()),
        "runtime_sha256": _sha(source.encode()),
        "production_writes": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed")
    seed.add_argument("archive", type=Path)
    seed.add_argument("--sha256", required=True)
    returned = sub.add_parser("import-run")
    returned.add_argument("archive", type=Path)
    returned.add_argument("--sha256", required=True)
    returned.add_argument("--seed-sha256", required=True)
    retained = sub.add_parser("seed-mirror")
    retained.add_argument("manifest", type=Path)
    retained.add_argument("--sources", required=True, type=Path)
    reusable = sub.add_parser("reusable-package")
    reusable.add_argument("--schedule-json", required=True, type=Path)
    reusable.add_argument("--summary-seed", required=True, type=Path)
    reusable.add_argument("--base-generation", required=True)
    reusable.add_argument("--base-manifest-sha256", required=True)
    reusable.add_argument("--output", required=True, type=Path)
    discovery = sub.add_parser("discover-mirror")
    discovery.add_argument("--revision")
    discovery.add_argument("--include-summaries", action="store_true")
    discovery.add_argument("--include-period-evidence", action="store_true")
    discovery.add_argument("--output", required=True, type=Path)
    planning = sub.add_parser("plan")
    planning.add_argument("--schedule", required=True, type=Path)
    planning.add_argument("--games", required=True, type=Path)
    planning.add_argument("--inventory", required=True, type=Path)
    planning.add_argument("--period-counts", type=Path)
    planning.add_argument("--checked-at")
    planning.add_argument("--mirror-only", nargs="?", const="all", choices=("core", "all"))
    planning.add_argument("--output", required=True, type=Path)
    periods = sub.add_parser("period-evidence-plan")
    periods.add_argument("--inventory", required=True, type=Path)
    periods.add_argument("--game-id", required=True, action="append")
    periods.add_argument("--output", required=True, type=Path)
    clocks = sub.add_parser("period-clock-proof")
    clocks.add_argument("--inventory", required=True, type=Path)
    clocks.add_argument("--game-id", required=True)
    clocks.add_argument("--output", required=True, type=Path)
    batch = sub.add_parser("period-batch-observation")
    batch.add_argument("--inventory", required=True, type=Path)
    batch.add_argument("--game-id", required=True, action="append")
    batch.add_argument("--output", required=True, type=Path)
    staging = sub.add_parser("stage")
    staging.add_argument("plan", type=Path)
    package = sub.add_parser("package")
    package.add_argument("plan", type=Path)
    package.add_argument("--base-generation", required=True)
    package.add_argument("--base-manifest-sha256", required=True)
    package.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "discover-mirror":
        cache = SourceCache(args.cache) if args.cache is not None else None
        result = discover_mirror(
            args.revision,
            include_summaries=args.include_summaries,
            include_period_evidence=args.include_period_evidence,
            cache=cache,
        )
        _write(args.output, result)
        summary = {key: value for key, value in result.items() if key != "entries"}
        summary["counts"] = {name: len(rows) for name, rows in result["entries"].items()}
        print(json.dumps(summary, sort_keys=True))
        return
    if args.cache is None:
        parser.error("--cache is required for this command")
    if args.command == "plan" and args.mirror_only and args.period_counts is not None:
        parser.error("--period-counts applies to direct-source planning")
    cache = SourceCache(args.cache)
    if args.command == "period-evidence-plan":
        result = period_evidence_plan(cache, json.loads(args.inventory.read_bytes()), args.game_id)
        _write(args.output, result)
        return
    if args.command == "period-clock-proof":
        result = period_clock_proof(cache, json.loads(args.inventory.read_bytes()), args.game_id)
        _write(args.output, result)
        return
    if args.command == "period-batch-observation":
        result = observe_period_batch(cache, json.loads(args.inventory.read_bytes()), args.game_id)
        _write(args.output, result)
        return
    if args.command == "seed":
        result = cache.import_collection(args.archive, args.sha256)
    elif args.command == "import-run":
        result = cache.import_run(args.archive, args.sha256, args.seed_sha256)
    elif args.command == "seed-mirror":
        result = cache.import_mirror_manifest(args.manifest, args.sources)
    elif args.command == "reusable-package":
        schedule_raw = args.schedule_json.read_bytes()
        result = build_reusable_bundle(
            cache,
            args.output,
            schedule_raw=schedule_raw,
            schedule_blob=git_blob(schedule_raw),
            summaries=json.loads(args.summary_seed.read_bytes()),
            base_generation=args.base_generation,
            base_manifest_sha256=args.base_manifest_sha256,
        )
    elif args.command == "plan":
        checked = datetime.fromisoformat(args.checked_at) if args.checked_at else datetime.now(UTC)
        population = due_population(pd.read_csv(args.schedule), pd.read_csv(args.games), checked)
        result = {
            "population": population,
            "mirror": mirror_delta(
                cache,
                json.loads(args.inventory.read_bytes()),
                population["due_game_ids"],
                core_only=args.mirror_only == "core",
            ),
        }
        if not args.mirror_only:
            counts = json.loads(args.period_counts.read_bytes()) if args.period_counts else {}
            result["direct"] = direct_delta(cache, population["due_game_ids"], period_counts=counts)
        _write(args.output, result)
    elif args.command == "stage":
        result = stage_mirror(cache, json.loads(args.plan.read_bytes())["mirror"])
    else:
        delta = json.loads(args.plan.read_bytes()).get("direct")
        if delta is None:
            raise ValueError("A direct-source plan is required for an acquisition package")
        jobs = [job for job in delta["jobs"] if identity(job) not in cache.data["direct"]]
        if not jobs:
            raise ValueError("No incomplete direct requests; no package required")
        cache.require_unblocked(jobs)
        request = {
            "status": "collection_requirement_not_publication_approval",
            "season": SEASON,
            "season_type": KIND,
            "base_generation": args.base_generation,
            "base_manifest_sha256": args.base_manifest_sha256,
            "jobs": jobs,
            "maximum_requests": len(jobs),
            "attempts_per_job": 1,
            "timeout_seconds": 30,
            "response_limit_bytes": 2_000_000,
            "minimum_interval_seconds": 1,
            "maximum_elapsed_seconds": min(43_200, len(jobs) * 32 + 31),
        }
        result = build_owner_bundle(request, args.output)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
