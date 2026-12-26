"""Opt-in adapter for a private, already qualified stage. No updater or publication entry point.

Share the mandatory run's DailyTransport, after all required acquisitions. Use a
dedicated SourceCache so optional holds cannot block mandatory inputs. Keep the
returned observation with private recovery material, not in the public generation.
"""

import json
import re
import tempfile
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import requests

from nbatools.data.game_evidence import REGULAR, decode, inputs
from nbatools.data.qualified_slices import RECEIPT, directory
from nbatools.pipeline.game_evidence_stage import Change, predecessor
from nbatools.pipeline.game_renewal import (
    SEED_SCOPE,
    SEED_TREE,
    SHA,
    Inventory,
    digest,
    reconcile,
    slice_target,
)
from tools.cloud_nba_archive import fetch_capture
from tools.readiness_refresh import (
    _interrupted,
    _metadata,
    _mirror_tree,
    _retain_mirror_revision,
    git_blob,
)

UNAVAILABLE = (OSError, ValueError, TypeError, KeyError, requests.RequestException)


PRIVATE_MEMBER = re.compile(r"research-cache/(ledger\.json|objects/[0-9a-f]{64})")
_SUMMARY = re.compile(r"nba_stats/json/boxscoresummaryv3/([0-9]{4})/((?:002|004)[0-9]{7})\.json")


def _dedicated(cache):
    """Reject a mandatory ledger before adding any optional attempts."""
    data = cache.data
    if any(data.get(k) for k in ("direct", "direct_attempts", "imports", "runs")):
        raise ValueError("Use a dedicated research cache")
    for section in ("mirror", "attempts"):
        for key, record in data[section].items():
            if (
                not _SUMMARY.fullmatch(record["path"])
                or not SHA.fullmatch(record["blob"])
                or key != record["path"] + ":" + record["blob"]
            ):
                raise ValueError("Unexpected private research path")


def _reason(exc, cache):
    # Report only safe operational categories, never URLs, headers or source bodies.
    if isinstance(exc, TimeoutError):
        return "time_limit"
    if isinstance(exc, ValueError) and str(exc) == "Daily archive request or byte budget exhausted":
        return "budget"
    if _interrupted(exc):
        return "interrupted"
    if cache.unresolved_transport_blocks():
        return "diagnosis_required"
    return "unavailable" if isinstance(exc, OSError) else "invalid_source"


def _directory(entries, child):
    entry = entries[child]
    if entry["type"] != "tree" or entry["mode"] != "040000" or not SHA.fullmatch(entry["sha"]):
        raise ValueError("Expected a pinned mirror directory")
    return entry["sha"]


def discover(target, daily, *, endpoint=None):
    """No HEAD lookup. Optionally reuse the approved nba_stats/json directory."""
    rev = target.revision
    if daily is None or not rev or not SHA.fullmatch(rev):
        raise ValueError("A shared daily budget and a full mirror revision are required")
    if endpoint is None:
        commit = _metadata("git/commits/" + rev, daily)
        if commit["sha"] != rev:
            raise ValueError("Commit differs from core observation")
        tree = commit["tree"]["sha"]
        for part in ("nba_stats", "json", "boxscoresummaryv3"):
            tree = _directory(_mirror_tree(tree, daily=daily), part)
    else:
        if endpoint["revision"] != rev:
            raise ValueError("Summary directory belongs to another revision")
        tree = _directory(endpoint, "boxscoresummaryv3")
    return _directory(_mirror_tree(tree, daily=daily), str(target.year))


def _inventory(cache, rev, tree, retained=None):
    """Recheck the complete Git tree, even on a disconnected re-entry."""
    if retained is None:
        entries = _mirror_tree(tree, daily=cache.daily)
        raw = json.dumps(
            [
                {k: row[k] for k in ("path", "mode", "type", "size", "sha")}
                for _, row in sorted(entries.items())
            ],
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    else:
        raw = cache.read(retained)
        items = json.loads(raw)
        entries = {r["path"]: r for r in items}
        if len(entries) != len(items):
            raise ValueError("Duplicate cached game pin")
    inventory = Inventory.from_entries(rev, tree, entries)
    return inventory, {"tree": tree, **(retained or cache._body(raw))}


def _capture(cache, path, revision, box):
    """Use existing bounded transport, original store, interruption and diagnosis rules."""
    key = path + ":" + box.blob
    if key in cache.data["mirror"]:
        raw = cache.read(cache.data["mirror"][key])
        box.verify(raw)
        return raw
    cache.require_transport_unblocked()
    daily = cache.daily
    # Reserve first. A budget miss must not become a diagnosed bad response.
    daily.reserve(1, box.size)
    job = dict(path=path, revision=revision, blob=box.blob, bytes=box.size)
    previous = cache.data["attempts"].get(key)
    if previous:
        cache.data.setdefault("daily_interruptions", []).append(previous)
    attempt = cache.data["attempts"][key] = dict(
        **job, state="started", started_at=datetime.now(UTC).isoformat(), daily_run=daily.run_id
    )
    cache.save()
    try:
        with tempfile.TemporaryDirectory(dir=cache.root) as scratch:
            captured = Path(scratch) / "original"
            source = fetch_capture(
                path, captured, revision, direct_200=True, max_body_bytes=box.size
            )
            attempt["state"] = "validating"
            raw = captured.read_bytes()
            box.verify(raw)
            body = cache._body(raw)
            if body["sha256"] != source["sha256"] or body["bytes"] != source["bytes"]:
                raise ValueError("Summary capture receipt differs")
            _retain_mirror_revision(cache.data["mirror"], {**job, **body, "provenance": source})
            attempt["state"] = "completed"
    except BaseException as exc:
        attempt.update(
            state="failed",
            error_type=type(exc).__name__,
            interrupted=_interrupted(exc) and attempt["state"] == "started",
        )
        raise
    finally:
        cache.save()
    daily.check_time()
    return raw


def _same_inputs(target, previous):
    return previous and (
        previous.team_sha256 == target.team_sha256
        and previous.schedule_sha256 == target.schedule_sha256
        and previous.original_sha256 == target.original_sha256
    )


def renew(target, previous, schedule, cache, *, endpoint=None, replay=None):
    """Return an immutable index and private observation. replay never opens the network."""
    _dedicated(cache)
    daily = cache.daily
    if replay is None and daily is None:
        raise ValueError("Do not start a separate acquisition budget")
    proof = dict(
        revision=target.revision,
        parent=None,
        through=target.through.isoformat(),
        team_sha256=target.team_sha256,
        schedule_sha256=target.schedule_sha256,
        schedule=target.original_sha256 if schedule is not None else None,
        tree=None,
        baseline=None,
        used={},
        issues=[],
    )
    if replay is not None and any(
        replay[k] != proof[k]
        for k in ("revision", "through", "schedule", "team_sha256", "schedule_sha256")
    ):
        raise ValueError("Wrong evidence replay inputs")
    if schedule is not None and digest(schedule) != target.original_sha256:
        raise ValueError("Schedule does not match the retained original")
    if previous:
        body = previous.encode()
        proof["parent"] = {"sha256": digest(body), "bytes": len(body)}
        if replay is None:
            cache._body(body)
    same = _same_inputs(target, previous)
    if (
        same
        and previous.revision == target.revision
        and previous.summary_tree
        and (previous.calendar_checked or schedule is None)
        and not any(g.observation.status == "pending" for g in previous.games.values())
    ):
        proof.update(unchanged=True, coverage=previous.coverage(), **proof["parent"])
        if replay is not None and proof != replay:
            raise ValueError("Unchanged replay differs")
        return previous, proof

    current = seed = None
    if replay is not None:
        for name in ("tree", "baseline"):
            retained = replay[name]
            if not retained:
                continue
            item, proof[name] = _inventory(cache, target.revision, retained["tree"], retained)
            if name == "tree":
                current = item
            else:
                seed = item
        proof["issues"] = replay["issues"]
    else:
        try:
            cache.require_transport_unblocked()
            tree = discover(target, daily, endpoint=endpoint)
            current, proof["tree"] = _inventory(cache, target.revision, tree)
            if target.scope == SEED_SCOPE and (
                not previous
                or any(g.observation.status == "unchecked" for g in previous.games.values())
            ):
                if tree == SEED_TREE:
                    seed, proof["baseline"] = current, proof["tree"]
                else:
                    seed, proof["baseline"] = _inventory(cache, target.revision, SEED_TREE)
        except UNAVAILABLE as exc:
            current = proof["tree"] = None
            proof["issues"].append(f"inventory:{_reason(exc, cache)}")

    def acquire(gid, box):
        path = f"nba_stats/json/boxscoresummaryv3/{target.year}/{gid}.json"
        if replay is not None:
            if gid not in replay["used"]:
                return None
            raw = cache.read({"bytes": box.size, "sha256": replay["used"][gid]})
        else:
            if proof["issues"] and path + ":" + box.blob not in cache.data["mirror"]:
                return None
            try:
                raw = _capture(cache, path, target.revision, box)
            except UNAVAILABLE as exc:
                proof["issues"].append(f"summary:{gid}:{_reason(exc, cache)}")
                return None
        proof["used"][gid] = digest(raw)
        return raw

    index = reconcile(
        target,
        previous=previous,
        schedule=schedule,
        inventory=current,
        baseline=seed,
        acquire=acquire,
    )
    if (
        same
        and index.calendar_checked == previous.calendar_checked
        and (
            (current is None and previous.revision == target.revision)
            or (
                current is not None
                and index.games == previous.games
                and index.boundary == previous.boundary
                and previous.summary_tree is not None
            )
        )
    ):
        index = previous
    raw = index.encode()
    proof.update(
        bytes=len(raw),
        coverage=index.coverage(),
        status=dict(Counter(g.observation.status for g in index.games.values())),
        sha256=digest(raw),
    )
    if replay is not None and proof != replay:
        raise ValueError("Replayed research evidence differs")
    return index, proof


def _observed_target(stage, before, target, schedule, report):
    """Bind the successful core observation to exactly these qualified finals.

    Older rehearsals only recorded the pin in that observation. For current
    slices a differing revision can only follow a proved mandatory no-op.
    Data still owns the source, clock, replay and inventory gates.
    """
    folder = directory(*target.scope)
    receipt = (stage / folder / RECEIPT).read_bytes()
    current = json.loads(receipt)
    sources = report["sources"]
    revision = report["source_revision"]
    if (
        not SHA.fullmatch(revision)
        or not schedule
        or digest(schedule) != target.original_sha256
        or set(sources) != {"schedule", "finder", "player_logs"}
        or sources["schedule"]["sha256"] != target.original_sha256
        or any(s["revision"] != revision for s in sources.values())
        or report["latest_complete_slate"] != target.through.isoformat()
        or report["finals"] != len(target.finals)
        or report["finals_by_date"] != Counter(f.day.isoformat() for f in target.finals.values())
    ):
        raise ValueError("Unproven core identity for research evidence")
    if target.revision is None:
        if (
            "current_inputs" in current
            or "supplements" in report
            or sources["schedule"]["source_as_of"] != current["source_as_of"]
            or not set(report["added_game_ids"]) <= target.finals.keys()
        ):
            raise ValueError("Unproven core observation for older slice")
    elif revision != target.revision:
        unchanged = dict(
            zip(inputs(*target.scope), (target.team_sha256, target.schedule_sha256), strict=True)
        )
        unchanged[RECEIPT] = digest(receipt)
        if (
            report["added_game_ids"] != []
            or report["supplements"] != current["current_inputs"]["files"]
            or any(
                before[(folder / path).as_posix()].sha256 != sha for path, sha in unchanged.items()
            )
        ):
            raise ValueError("Unproven core identity for evidence-only renewal")
    return replace(target, revision=revision)


def prepare(
    stage,
    before,
    season,
    cache,
    *,
    schedule,
    kind=REGULAR,
    observation=None,
    endpoint=None,
    replay=None,
):
    """Plan on a disposable copy, using the independently verified parent inventory."""
    root, output = cache.root.resolve(), stage.resolve()
    if root.is_relative_to(output) or output.is_relative_to(root):
        raise ValueError("Keep private originals separate from the candidate")
    target = slice_target(stage, season, kind)
    previous = predecessor(
        stage, before, season, kind, restore=cache.read if replay is not None else None
    )
    if observation is not None:
        target = _observed_target(stage, before, target, schedule, observation)
    index, proof = renew(target, previous, schedule, cache, endpoint=endpoint, replay=replay)
    return Change.plan(index, before), proof


# Data can append these members to the existing protected handoff. Never carry
# a whole season of source bodies in every checkpoint's changing ZIP frame.
def checkpoint_members(cache, active, *, pending_revision=None):
    """Keep one delta and interrupted work. Earlier proofs live with their own private heads.

    active is the research proof in the authenticated observation, or None on
    first enrollment. During an interruption also pass the in-flight core pin.
    As in daily_handoff, yield (member name, bytes or verified local path).
    """
    if pending_revision is not None and not SHA.fullmatch(pending_revision):
        raise ValueError("Full pending revision required")
    _dedicated(cache)
    data = cache.data
    bodies = set()
    needed = {}
    if active:
        if parent := active["parent"]:
            decode(cache.read(parent))
            bodies.add(parent["sha256"])
        for key in ("tree", "baseline"):
            item = active[key]
            if item is None:
                continue
            source, _ = _inventory(cache, active["revision"], item["tree"], item)
            bodies.add(item["sha256"])
            if key == "tree":
                for gid, sha in active["used"].items():
                    box = source.boxes[gid]
                    raw = cache.read(dict(sha256=sha, bytes=box.size))
                    box.verify(raw)
                    needed[gid] = sha
                    bodies.add(sha)
            elif source.tree != SEED_TREE:
                raise ValueError("Invalid bootstrap proof")
        if needed != active["used"]:
            raise ValueError("Missing active source inventory")
    selected, attempts = {}, {}
    for section in ("mirror", "attempts"):
        for key, record in data[section].items():
            gid = Path(record["path"]).stem
            if section == "attempts":
                if record["state"] != "completed" or record["revision"] == pending_revision:
                    attempts[key] = record
            elif record["revision"] == pending_revision or needed.get(gid) == record["sha256"]:
                raw = cache.read(record)
                if git_blob(raw) != record["blob"]:
                    raise ValueError("Retained summary blob differs")
                selected[key] = record
                bodies.add(record["sha256"])
    ledger = dict(data, mirror=selected, attempts=attempts)
    yield (
        "research-cache/ledger.json",
        (json.dumps(ledger, sort_keys=True, separators=(",", ":")) + "\n").encode(),
    )
    for sha in sorted(bodies):
        yield f"research-cache/objects/{sha}", cache.objects / sha
