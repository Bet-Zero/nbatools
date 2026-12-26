"""Exercise the daily acquisition boundary using only generated in-process responses."""

import io
import json
import time

import pandas as pd
import pytest
import requests

from nbatools.operations.daily_evidence import CURRENT_INPUTS, SLICE, sha
from tools import cloud_refresh, daily_supplements, daily_update
from tools import readiness_refresh as transport
from tools.daily_supplements import Renewal, retained_inputs
from tools.readiness_refresh import (
    DailyTransport,
    SourceCache,
    git_blob,
    mirror_delta,
    stage_mirror,
)

REVISION = "b" * 40
SOURCE = "nba_stats/json/"
BOX = "boxscoretraditionalv3/2027/0022600001.json"
BODY = b"{}"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected external request")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", forbidden)


def entry(name, raw=BODY):
    return {"path": SOURCE + name, "size": len(raw), "sha": git_blob(raw)}


def inventory(*names):
    return {"revision": REVISION, "entries": {"selected": [entry(name) for name in names]}}


def fetch(path, destination, revision, **options):
    destination.write_bytes(BODY)
    return {"bytes": len(BODY), "sha256": sha(BODY)}


def test_private_checkpoint_compacts_every_tree_pin_without_losing_provenance(tmp_path):
    from tools.daily_handoff import _cache_files

    cache = SourceCache(tmp_path / "cache")
    path, blob = SOURCE + BOX, git_blob(BODY)
    for i in range(5):
        cache.import_mirror(
            BODY,
            path=path,
            blob=blob,
            revision=str(i) * 40,
            provenance=dict(basis="github_git_tree", **entry(BOX))
            if i != 2
            else dict(basis="github_git_tree", **entry(BOX), additional="preserve"),
        )
    original = json.loads(cache.path.read_bytes())
    packed = dict(_cache_files(tmp_path, None))["cache/ledger.json"]
    key = path + ":" + blob
    encoded = json.loads(packed)
    current = encoded["mirror"][key]
    pins = current["tree_revisions"]
    assert pins == [str(i) * 40 for i in (1, 3, 4)]
    assert set(current["revision_provenance"]) == {"2" * 40}
    assert len(packed) < len(cache.path.read_bytes())
    cache.path.write_bytes(packed)
    assert SourceCache(cache.root).data == original
    assert dict(_cache_files(tmp_path, None))["cache/ledger.json"] == packed
    for invalid in ([], None, ["bad"], ["0" * 40], ["2" * 40], pins * 2):
        current["tree_revisions"] = invalid
        cache.path.write_text(json.dumps(encoded))
        with pytest.raises(ValueError):
            SourceCache(cache.root)


@pytest.mark.parametrize("failure", [requests.ReadTimeout(), TimeoutError(), KeyboardInterrupt()])
def test_interrupted_daily_read_requires_new_run_and_retains_failed_attempt(
    tmp_path, monkeypatch, failure
):
    daily = DailyTransport()
    cache = SourceCache(tmp_path, daily=daily)
    plan = mirror_delta(cache, inventory(BOX), ["0022600001"])
    partials = []

    def interrupted(path, destination, revision, **options):
        destination.write_bytes(b"{")
        partials.append(destination)
        raise failure

    monkeypatch.setattr(transport, "fetch_capture", interrupted)
    with pytest.raises(type(failure)):
        stage_mirror(cache, plan)
    (attempt,) = cache.data["attempts"].values()
    assert attempt["interrupted"] and attempt["daily_run"] == daily.run_id
    for blocked in (None, daily):
        with pytest.raises(ValueError, match="diagnosis"):
            stage_mirror(SourceCache(tmp_path, daily=blocked), plan)
    assert len(partials) == 1
    monkeypatch.setattr(transport, "fetch_capture", fetch)
    retry = SourceCache(tmp_path, daily=DailyTransport())
    assert stage_mirror(retry, plan)["completed"] == 1
    reloaded = SourceCache(tmp_path)
    assert reloaded.data["daily_interruptions"] == [attempt]
    assert partials[0].read_bytes() == b"{"
    assert stage_mirror(reloaded, plan)["completed"] == 0


@pytest.mark.parametrize(
    "failure",
    ["corrupt", "tls", "denied", "absent", "redirect", "unauthorized", "legacy", "outage", "lost"],
)
def test_only_interrupted_daily_transport_is_resumable(tmp_path, monkeypatch, failure):
    daily = DailyTransport()
    cache = SourceCache(tmp_path, daily=None if failure == "legacy" else daily)
    plan = mirror_delta(cache, inventory(BOX), ["0022600001"])

    def failed(path, destination, revision, **options):
        if failure == "corrupt":
            destination.write_bytes(b"[]")  # Same size, different Git object.
            return {}
        if failure == "tls":
            raise requests.exceptions.SSLError()
        response = requests.Response()
        response.status_code = {
            "denied": 403,
            "absent": 404,
            "redirect": 302,
            "unauthorized": 401,
        }.get(failure, 503)
        if failure == "redirect":
            raise requests.HTTPError(response=response)
        response.raise_for_status()

    monkeypatch.setattr(transport, "fetch_capture", failed)
    with pytest.raises((ValueError, requests.RequestException)):
        stage_mirror(cache, plan)
    if failure == "lost":
        (attempt,) = cache.data["attempts"].values()
        attempt.update(state="started")
        del attempt["interrupted"]
        cache.save()
    retry = SourceCache(tmp_path, daily=DailyTransport())
    monkeypatch.setattr(transport, "fetch_capture", fetch)
    if failure in {"outage", "lost", "denied", "absent", "tls"}:
        assert stage_mirror(retry, plan)["completed"] == 1
    else:
        with pytest.raises(ValueError, match="diagnosis"):
            stage_mirror(retry, plan)
        assert retry.daily.requests == 0


def test_daily_budget_includes_metadata_core_and_shared_exact_box(tmp_path, monkeypatch):
    index = inventory("scheduleleaguev2/2027.json", BOX)
    daily = DailyTransport()

    def send(adapter, request, *args, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response.raw = io.BytesIO(b"[{}]")
        return response

    def discover(revision, *, cache, current):
        assert current and cache.daily is daily
        assert transport._mirror_metadata("commits?per_page=1", daily=daily) == [{}]
        return index

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr(cloud_refresh, "discover_mirror", discover)
    frames = ({"state": "core_observed"}, pd.DataFrame(), pd.DataFrame(), None, None)
    monkeypatch.setattr(cloud_refresh, "_inspect_mirror_core", lambda *a, **kw: frames)
    monkeypatch.setattr(transport, "fetch_capture", fetch)
    observed = cloud_refresh.acquire_mirror_core(
        tmp_path / "cache", tmp_path / "run", current=True, daily=daily
    )
    assert observed["state"] == "core_observed" and daily.requests == 2
    cache = SourceCache(tmp_path / "cache", daily=daily)
    renewal = Renewal(tmp_path, tmp_path, index, cache, replay=False, exact=None)
    result = renewal.capture_exact(
        SOURCE + BOX, tmp_path / "exact", REVISION, direct_200=True, max_body_bytes=100_000
    )
    assert result["sha256"] == sha(BODY)
    assert renewal.read(BOX) == BODY
    assert daily.requests == 3 and daily.bytes == 4 + 2 * len(BODY)


@pytest.mark.parametrize(
    "error_type, hint, reason",
    [
        ("ReadTimeout", "connection", "transport"),
        ("ValueError", "byte budget", "budget"),
        ("ValueError", "schedule", "schedule"),
        ("ValueError", "unrecognized", "source"),
    ],
)
def test_failed_core_observation_never_relays_provider_text(
    tmp_path, monkeypatch, error_type, hint, reason
):
    failed = dict(state="failed", error_type=error_type, error=hint + " Private provider text")
    monkeypatch.setattr(daily_update, "acquire_mirror_core", lambda *a, **kw: failed)
    with pytest.raises(daily_update.DailyEvidenceError) as caught:
        daily_update._inputs(tmp_path, tmp_path, None, None, daily=DailyTransport())
    assert caught.value.reason == reason and "Private" not in str(caught.value)


def test_next_revision_can_advance_while_old_timeout_remains_auditable(tmp_path, monkeypatch):
    store = tmp_path / "isolated"
    old = {"generation_id": "seed", "published_at": "2026-12-12T09:00:00+00:00"}
    proof = store / daily_update.local.TREES / "seed" / daily_update.ROSTER_PROOF
    proof.parent.mkdir(parents=True)
    proof.write_bytes(BODY)
    earlier = SourceCache(store / "cache", daily=DailyTransport())
    expired = inventory(BOX)
    expired["revision"] = "a" * 40
    expired["entries"]["selected"] = [entry(BOX, b"[]")]
    plan = mirror_delta(earlier, expired, ["0022600001"])

    def outage(*args, **kwargs):
        raise requests.ReadTimeout()

    monkeypatch.setattr(transport, "fetch_capture", outage)
    with pytest.raises(requests.ReadTimeout):
        stage_mirror(earlier, plan)
    monkeypatch.setattr(transport, "fetch_capture", fetch)
    index = inventory(BOX)

    def acquire(cache, observation, *, daily, current, core_only):
        assert current and not core_only
        daily.reserve(3, 100)
        observation.mkdir(parents=True)
        inventory_bytes = json.dumps(index).encode()
        (observation / "inventory.json").write_bytes(inventory_bytes)
        return dict(
            state="core_observed",
            inventory_sha256=sha(inventory_bytes),
            games_due=dict(checked_at="2026-12-12T10:00:00+00:00"),
        )

    completed = []

    def prepare(work, stage, previous, checked, cache, inventory, report, *, capture, renewal):
        assert not renewal.replay
        capture(SOURCE + BOX, work / "exact", REVISION, direct_200=True, max_body_bytes=100_000)
        assert renewal.read(BOX) == BODY and cache.daily.requests == 4
        assert cache.data["attempts"].items() >= earlier.data["attempts"].items()
        completed.append(True)
        report["added_game_ids"] = ["0022600001"]
        raise ValueError("Stop after transport. Private provider text")

    monkeypatch.setattr(daily_update, "acquire_mirror_core", acquire)
    monkeypatch.setattr(daily_update, "prepare_candidate", prepare)
    with pytest.raises(daily_update.GameRecoveryError, match="0022600001") as caught:
        daily_update._advance(store, "c" * 40, tmp_path / "work", old, None, None)
    assert completed == [True]
    assert caught.value.reason == "qualification" and "Private" not in str(caught.value)


@pytest.mark.parametrize("limit", ["requests", "bytes", "seconds"])
def test_transport_exhaustion_holds_before_attempt_and_counts_both_ranges(tmp_path, limit):
    daily = DailyTransport()
    cache = SourceCache(tmp_path, daily=daily)
    job = {
        "path": transport.MIRROR_RANGE_PATH,
        "blob": "c" * 40,
        "bytes": transport.MAX_CAPTURE_BYTES + 1,
        "revision": REVISION,
    }
    if limit == "requests":
        daily.requests = transport.MAX_REQUESTS - 1
    elif limit == "bytes":
        daily.bytes = transport.MAX_BYTES - job["bytes"] + 1
    else:
        daily.deadline = time.monotonic() + 60
    with pytest.raises((ValueError, TimeoutError), match="Daily archive"):
        stage_mirror(cache, {"revision": REVISION, "jobs": [job]})
    assert not cache.data["attempts"]


def test_catch_up_can_reuse_first_bounded_run_and_keep_64_new_boxes(tmp_path, monkeypatch):
    names = [
        *sorted(CURRENT_INPUTS),
        *(f"boxscoretraditionalv3/2027/00226{i:05d}.json" for i in range(1, 65)),
    ]
    extra = "boxscoretraditionalv3/2027/0022600065.json"
    index = inventory(*names, extra)
    monkeypatch.setattr(transport, "fetch_capture", fetch)
    for slot in (1, 2):
        daily = DailyTransport()
        cache = SourceCache(tmp_path / "cache", daily=daily)
        renewal = Renewal(tmp_path, tmp_path / str(slot), index, cache, replay=False, exact=None)
        if slot == 1:
            with pytest.raises(ValueError, match="request or byte"):
                for name in names:
                    renewal.read(name)
            assert daily.requests == 64 and len(cache.data["mirror"]) == 64
        else:
            for name in names:
                renewal.read(name)
            assert daily.requests == len(names) - 64
            assert retained_inputs(renewal.folder, index, replay=False) == renewal.files
            with pytest.raises(ValueError, match="evidence file budget"):
                renewal.read(extra)


def test_box_only_replay_checks_prior_inventory_and_requires_changed_original(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        daily_supplements, "traditional_blobs", lambda *a, **kw: pytest.fail("network access")
    )
    before = inventory(*CURRENT_INPUTS)
    before["revision"] = "a" * 40
    before["entries"]["boxscoretraditionalv3"] = [entry(BOX)]
    current = inventory(*CURRENT_INPUTS)
    changed = b'{"position":"C"}'
    current["entries"]["boxscoretraditionalv3"] = [entry(BOX, changed)]
    prior = {
        "current_inputs": {
            "revision": before["revision"],
            "files": dict.fromkeys(CURRENT_INPUTS, sha(BODY)),
        }
    }
    games = tmp_path / SLICE / "raw/games" / f"{SLICE.name}.csv"
    games.parent.mkdir(parents=True)
    games.write_text("game_id\n0022600001\n")
    for path in CURRENT_INPUTS:
        (tmp_path / path.replace("/", "-")).write_bytes(BODY)

    def check(name):
        renewal = Renewal(
            tmp_path,
            tmp_path / name,
            current,
            None,
            replay=True,
            exact=tmp_path,
            previous_inventory=before,
        )
        assert renewal.required(prior, core_changed=False)
        assert renewal.changed_boxes == {"0022600001"}
        assert renewal.files[BOX] == sha(changed)

    with pytest.raises(ValueError, match="Missing or invalid"):
        check("missing")
    body = tmp_path / BOX.replace("/", "-")
    body.write_bytes(BODY)
    with pytest.raises(ValueError, match="pinned Git"):
        check("wrong")
    body.write_bytes(changed)
    check("renew")
    current["revision"] = before["revision"]
    with pytest.raises(ValueError, match="unchanged immutable revision"):
        check("unchanged")
    current["revision"] = REVISION
    current["entries"]["boxscoretraditionalv3"].clear()
    with pytest.raises(ValueError, match="disappeared"):
        check("disappeared")


@pytest.mark.parametrize("kind", ["SSLError", "HTTPError"])
def test_predecessor_daily_failed_get_must_fetch_and_validate_again(tmp_path, monkeypatch, kind):
    cache = SourceCache(tmp_path, daily=DailyTransport())
    plan = mirror_delta(cache, inventory(BOX), ["0022600001"])
    job = plan["jobs"][0]
    key = job["path"] + ":" + job["blob"]
    previous = dict(
        job,
        state="failed",
        daily_run=cache.daily.run_id,
        error_type=kind,
        started_at="2026-12-23T00:00:00+00:00",
    )
    cache.data["attempts"][key] = previous
    cache.save()
    with pytest.raises(ValueError, match="diagnosis"):
        cache.require_transport_unblocked()
    fresh = SourceCache(tmp_path, daily=DailyTransport())
    monkeypatch.setattr(transport, "fetch_capture", fetch)
    assert stage_mirror(fresh, plan)["completed"] == 1
    assert fresh.daily.requests == 1 and fresh.daily.bytes == len(BODY)
    assert fresh.data["daily_interruptions"] == [previous]
    assert fresh.read(fresh.data["mirror"][key]) == BODY


@pytest.mark.parametrize("status,reason", [(403, "denied"), (404, "source"), ("tls", "tls")])
def test_core_owner_reason_omits_private_provider_error(tmp_path, monkeypatch, status, reason):
    def down(*args, **kwargs):
        if status == "tls":
            raise requests.exceptions.SSLError("PRIVATE")
        response = requests.Response()
        response.status_code = status
        raise requests.HTTPError("PRIVATE", response=response)

    monkeypatch.setattr(cloud_refresh, "discover_mirror", down)
    with pytest.raises(daily_update.DailyEvidenceError) as err:
        daily_update._inputs(tmp_path, tmp_path, None, None, daily=DailyTransport())
    assert err.value.reason == reason
    assert "PRIVATE" not in (tmp_path / "observation/core-observation.json").read_text()


def test_denial_then_changed_bytes_keep_integrity_hold(tmp_path, monkeypatch):
    calls = []

    def read(path, destination, revision, **opts):
        calls.append((path, revision))
        if len(calls) <= 3:
            response = requests.Response()
            response.status_code = 403
            raise requests.HTTPError(response=response)
        destination.write_bytes(b"[]")
        return {}

    monkeypatch.setattr(transport, "fetch_capture", read)
    for slot in range(3):
        cache = SourceCache(tmp_path, daily=DailyTransport())
        plan = mirror_delta(cache, inventory(BOX), ["0022600001"])
        with pytest.raises(requests.HTTPError):
            stage_mirror(cache, plan)
        with pytest.raises(ValueError, match="diagnosis"):
            stage_mirror(cache, plan)
        assert not cache.data["mirror"] and cache.daily.requests == 1 and len(calls) == slot + 1
    with pytest.raises(ValueError, match="identity"):
        stage_mirror(SourceCache(tmp_path, daily=DailyTransport()), plan)
    later = SourceCache(tmp_path, daily=DailyTransport())
    with pytest.raises(ValueError, match="diagnosis"):
        stage_mirror(later, plan)
    assert later.daily.requests == 0 and not later.data["mirror"]
    assert calls == [(SOURCE + BOX, REVISION)] * 4
