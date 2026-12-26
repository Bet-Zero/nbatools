"""Local, offline exercise of the optional adapter, recovery and serving boundaries."""

import io
import json
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
import requests

from nbatools.data import research
from nbatools.data.data_source import data_generation_context
from nbatools.data.game_evidence import REGULAR, index_path, inputs, selected
from nbatools.data.generation_manifest import (
    MANIFEST_PATH,
    GenerationFile,
    parse_generation_files,
    plan_object_reuse,
)
from nbatools.data.player_games import CoverageGap
from nbatools.data.qualified_slices import directory
from nbatools.data.seasons import request_calendar
from nbatools.interpretation import interpret
from nbatools.pipeline.game_evidence_stage import Change, predecessor
from nbatools.pipeline.game_renewal import digest
from nbatools.pipeline.generation_publication import _write_generation_manifest
from tests.data.test_game_renewal import (
    BOS,
    EVENT,
    FIRST,
    LAST,
    POST,
    PRE,
    REV,
    SEASON,
    body,
    build,
    event,
    fixture,
    snapshot,
    summary,
    tree,
)
from tools import renew_game_evidence as adapter
from tools.readiness_refresh import DailyTransport, SourceCache


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("Unexpected network call")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", forbidden)


@pytest.fixture
def public(monkeypatch):
    first, last = fixture(FIRST, PRE), fixture(LAST, POST, neutral=True)
    source = snapshot(first, event(), last)
    bodies = {FIRST: body(summary(first)), LAST: body(summary(last, high=22))}
    item, nodes = tree(bodies)
    endpoint = {
        "revision": REV,
        "boxscoresummaryv3": dict(type="tree", mode="040000", sha="e" * 40),
    }
    calls = []

    def metadata(key, *, daily):
        daily.reserve(1, 1500)
        if key == "e" * 40:
            return {"2029": dict(type="tree", mode="040000", sha=item.tree)}
        assert key == item.tree
        return nodes

    def capture(path, destination, revision, **options):
        gid = Path(path).stem
        calls.append(gid)
        assert path == f"nba_stats/json/boxscoresummaryv3/2029/{gid}.json"
        assert revision == REV and options == dict(direct_200=True, max_body_bytes=len(bodies[gid]))
        destination.write_bytes(bodies[gid])
        return dict(bytes=len(bodies[gid]), sha256=digest(bodies[gid]))

    monkeypatch.setattr(adapter, "_mirror_tree", metadata)
    monkeypatch.setattr(adapter, "fetch_capture", capture)
    return source, bodies, endpoint, calls


def test_budget_exhaustion_delayed_recovery_and_disconnected_replay(public, tmp_path):
    (target, raw, *_), _, endpoint, calls = public
    daily = DailyTransport()
    daily.requests = 61
    cache = SourceCache(tmp_path, daily=daily)
    half, proof = adapter.renew(target, None, raw, cache, endpoint=endpoint)
    assert daily.requests == 64 and calls == [FIRST]
    assert half.missing("leads") == [LAST] and proof["issues"]
    assert not cache.unresolved_transport_blocks()
    fresh = SourceCache(tmp_path, daily=DailyTransport())
    full, done = adapter.renew(target, half, raw, fresh, endpoint=endpoint)
    assert full.coverage()["leads"] == 2 and full.games[LAST].observation.leads == (12, 22)
    assert calls == [FIRST, LAST] and fresh.daily.requests == 3 and not done["issues"]
    again = SourceCache(tmp_path, daily=DailyTransport())
    assert adapter.renew(target, full, raw, again)[0].encode() == full.encode()
    assert not again.daily.requests
    # A new cache can contain more observations than the earlier proof. Reproduce both.
    restored = SourceCache(tmp_path)
    assert adapter.renew(target, None, raw, restored, replay=proof)[0] == half
    assert adapter.renew(target, half, raw, restored, replay=done)[0] == full
    assert calls == [FIRST, LAST]
    with pytest.raises(ValueError, match="replay inputs"):
        adapter.renew(replace(target, revision="f" * 40), half, raw, restored, replay=done)
    with pytest.raises(ValueError, match="differs"):
        adapter.renew(target, half, raw, restored, replay=dict(done, used={}))
    with pytest.raises(ValueError, match="original"):
        adapter.renew(target, full, raw + b" ", again)


def test_metadata_budget_failure_blocks_no_core_or_site_and_recovers(public, tmp_path):
    (target, raw, *_), _, endpoint, calls = public
    for limit in ("requests", "bytes", "deadline"):
        daily = DailyTransport()
        setattr(daily, limit, dict(requests=64, bytes=32_000_000, deadline=0)[limit])
        pending, proof = adapter.renew(
            target, None, raw, SourceCache(tmp_path, daily=daily), endpoint=endpoint
        )
        assert pending.coverage() == dict(leads=0, quarters=0, arena=2, cup_stage=0)
        assert pending.boundary and proof["issues"] and not calls
    cache = SourceCache(tmp_path, daily=DailyTransport())
    ready, _ = adapter.renew(target, pending, raw, cache, endpoint=endpoint)
    assert calls == [FIRST, LAST] and not ready.missing("leads")
    changed = replace(target, revision="b" * 40)
    unknown, receipt = adapter.renew(changed, ready, raw, cache, endpoint=endpoint)
    assert receipt["issues"] and unknown.missing("quarters") == [FIRST, LAST]
    assert unknown.coverage()["arena"] == 2


def test_lost_process_does_not_redownload_completed_bodies(public, monkeypatch, tmp_path):
    (target, raw, *_), _, endpoint, calls = public
    previous = adapter.fetch_capture

    def killed(path, dest, *args, **kwargs):
        if LAST in path:
            dest.write_bytes(b"partial")
            raise KeyboardInterrupt
        return previous(path, dest, *args, **kwargs)

    cache = SourceCache(tmp_path, daily=DailyTransport())
    with monkeypatch.context() as ctx:
        ctx.setattr(adapter, "fetch_capture", killed)
        with pytest.raises(KeyboardInterrupt):
            adapter.renew(target, None, raw, cache, endpoint=endpoint)
    assert cache.unresolved_transport_blocks() and calls == [FIRST]
    transferred = carry(cache, tmp_path / "clean-worker", pending=REV)
    restarted = SourceCache(transferred, daily=DailyTransport())
    result, receipt = adapter.renew(target, None, raw, restarted, endpoint=endpoint)
    assert result.coverage()["leads"] == 2 and calls == [FIRST, LAST]
    assert set(receipt["used"]) == {FIRST, LAST} and restarted.daily.requests == 3
    assert restarted.data["daily_interruptions"][0]["interrupted"] is True


def test_invalid_capture_held_separately_and_cache_corruption_detected(
    public, monkeypatch, tmp_path
):
    (target, raw, *_), _, endpoint, calls = public

    def bad(path, dest, *args, **kw):
        calls.append(path)
        dest.write_bytes(b"{}")
        return dict(bytes=2, sha256=digest(b"{}"))

    monkeypatch.setattr(adapter, "fetch_capture", bad)
    daily = DailyTransport()
    core = SourceCache(tmp_path / "core", daily=daily)
    cache = SourceCache(tmp_path / "research", daily=daily)
    blocked, report = adapter.renew(target, None, raw, cache, endpoint=endpoint)
    assert len(calls) == 1 and report["issues"] and not blocked.coverage()["quarters"]
    core.require_transport_unblocked()
    retry = SourceCache(cache.root, daily=DailyTransport())
    assert retry.unresolved_transport_blocks()
    held, issue = adapter.renew(target, blocked, raw, retry, endpoint=endpoint)
    assert held == blocked and issue["issues"] and not held.coverage()["leads"]
    assert len(calls) == 1
    (cache.objects / report["tree"]["sha256"]).write_bytes(b"not a tree")
    with pytest.raises(ValueError, match="changed"):
        adapter.renew(target, None, raw, SourceCache(cache.root), replay=report)


def install_inputs(stage, source):
    for path, raw in zip(inputs(SEASON, REGULAR), source[2:], strict=True):
        dest = stage / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)


def manifest(stage, version):
    _write_generation_manifest(stage, version)
    return json.loads((stage / MANIFEST_PATH).read_bytes())


def test_exactly_one_new_object_and_atomic_restart_in_disposable_stage(
    public, tmp_path, monkeypatch
):
    source, blobs, *_ = public
    stage = tmp_path / "staging"
    install_inputs(stage / directory(SEASON, REGULAR), source)
    base = manifest(stage, "prior")
    before = parse_generation_files(base, "prior")
    index = build(source, blobs)
    assert predecessor(stage, before, SEASON, REGULAR) is None
    change = Change.plan(index, before)
    dest = stage / change.name
    with monkeypatch.context() as ctx:

        def stop(*a):
            raise KeyboardInterrupt

        ctx.setattr(Path, "replace", stop)
        with pytest.raises(KeyboardInterrupt):
            change.install(stage)
    assert not dest.exists() and not list(dest.parent.iterdir())
    change.install(stage)
    change.install(stage)
    assert dest.read_bytes() == index.encode()
    (stage / MANIFEST_PATH).unlink()
    raw, bill = plan_object_reuse(manifest(stage, "next"), base)
    after = parse_generation_files(json.loads(raw), "next")
    assert bill["planned_candidate_puts"] == 2
    assert change.hashes == {change.name: after[change.name].sha256}
    assert change.verify(before, after, base="prior") == set()
    assert predecessor(stage, after, SEASON, REGULAR) == index
    repeat = Change.plan(index, after)
    assert not repeat.changed
    rogue = GenerationFile(1, "f" * 64)
    for altered in (
        before,
        dict(after, foreign=rogue),
        {**after, change.name: rogue},
        {**after, change.name: replace(after[change.name], storage_generation="other")},
    ):
        with pytest.raises(ValueError):
            change.verify(before, altered, base="prior")
    dest.write_bytes(b"poisoned predecessor")
    with pytest.raises(ValueError, match="predecessor"):
        repeat.install(stage)
    with pytest.raises(ValueError, match="parent|Parent"):
        predecessor(stage, after, SEASON, REGULAR)
    dest.unlink()
    dest.symlink_to(tmp_path / "foreign")
    with pytest.raises(ValueError, match="linked"):
        change.install(stage)


def make_local(root, version, source, index):
    folder = root / "data/generations" / version
    install_inputs(folder, source)
    path = folder / index_path(SEASON, REGULAR)
    path.parent.mkdir(parents=True)
    path.write_bytes(index.encode())
    manifest(folder, version)
    return path


def team_rows(source):
    df = pd.read_csv(io.BytesIO(source[2]), dtype={"game_id": str})
    df["game_date"] = pd.to_datetime(df.game_date)
    df["team_pts"] = df.pts
    df["opp_pts"] = df.pts - df.plus_minus
    return df


def test_pinned_generation_cannot_see_later_games_and_restore_reverses_queries(
    public, tmp_path, monkeypatch
):
    source, blobs, *_ = public
    early = snapshot(fixture(FIRST, PRE))
    a = build(early, blobs)
    b = build(source, blobs)
    make_local(tmp_path, "early", early, a)
    current = make_local(tmp_path, "later", source, b)
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "early")
    with data_generation_context(), request_calendar(POST):
        monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "later")
        assert selected(SEASON) == a and SEASON not in research.break_calendar(SEASON)
        with pytest.raises(CoverageGap, match="All-Star"):
            research.attach_research(team_rows(early), SEASON, REGULAR, {"all_star"}, [])
        with pytest.raises(CoverageGap, match="disagree"):
            research.attach_research(team_rows(source), SEASON, REGULAR, {"max_lead"}, [])
    with data_generation_context(), request_calendar(POST):
        assert selected(SEASON) == b
        selected(SEASON).games.clear()
        assert selected(SEASON) == b
        assert research.break_calendar(SEASON)[SEASON][-1] == str(POST)
        request, _ = interpret("Celtics record since the All-Star break", resolver=lambda _: None)
        assert request.start_date == POST and request.team_ids == (BOS,)
        stats = team_rows(source)
        research.attach_research(
            stats, SEASON, REGULAR, {"all_star", "max_deficit", "arena", "halftime_margin"}, []
        )
        assert stats.all_star.tolist() == ["before", "before", "after", "after"]
        assert stats.max_deficit.tolist() == [15, 12, 22, 12]
        assert stats.halftime_margin.tolist() == [-1, 1, -1, 1]
        assert stats.arena.tolist() == ["TD Garden"] * 2 + ["Mexico City Arena"] * 2
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "early")
    assert selected(SEASON) == a
    # A manifest that points to different finals still cannot borrow a later result.
    make_local(tmp_path, "mixed", early, b)
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "mixed")
    with pytest.raises(CoverageGap, match="Cannot verify"):
        research.break_calendar(SEASON)
    current.write_bytes(a.encode())
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", "later")
    with pytest.raises(CoverageGap, match="Cannot verify"):
        research.attach_research(team_rows(source), SEASON, REGULAR, {"max_lead"}, [])


def test_scoped_missing_maximum_cannot_change_a_record_or_its_inverse(public, monkeypatch):
    source, blobs, *_ = public
    partial = build(source, blobs, skip=[LAST])
    monkeypatch.setattr(research, "selected", lambda *a: partial)
    for fields in ({"max_lead"}, {"max_deficit"}, {"halftime_margin"}, {"cup_stage"}):
        with pytest.raises(CoverageGap, match="candidate games"):
            research.attach_research(team_rows(source), SEASON, REGULAR, fields, [])
    assert research.uncovered([SEASON], REGULAR, {"max_lead"}) == [SEASON]
    rows = team_rows(source)
    notes = []
    research.attach_research(rows, SEASON, REGULAR, {"max_deficit"}, notes, eligible={FIRST})
    assert any("maximum leads for 1 of 2 finals" in note for note in notes)
    assert rows.max_deficit.iloc[:2].tolist() == [15, 12] and rows.max_deficit.iloc[2:].isna().all()
    research.attach_research(team_rows(source), SEASON, REGULAR, {"max_lead"}, [], through=PRE)
    assert research.score_cutoff(SEASON, REGULAR) == POST


def carry(cache, root, active=None, *, pending=None):
    """Round-trip the allowed handoff delta without the old working directory."""
    for name, data in adapter.checkpoint_members(cache, active, pending_revision=pending):
        assert adapter.PRIVATE_MEMBER.fullmatch(name)
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data if isinstance(data, bytes) else data.read_bytes())
    return root / "research-cache"


def test_private_delta_restores_only_active_originals_and_inventory(public, tmp_path):
    (target, raw, *_), _, endpoint, calls = public
    cache = SourceCache(tmp_path / "captured", daily=DailyTransport())
    cache.daily.requests = 61
    early, p = adapter.renew(target, None, raw, cache, endpoint=endpoint)
    cache = SourceCache(cache.root, daily=DailyTransport())
    late, proof = adapter.renew(target, early, raw, cache, endpoint=endpoint)
    assert calls == [FIRST, LAST]
    assert set(p["used"]) == {FIRST} and set(proof["used"]) == {LAST}
    restored = SourceCache(carry(cache, tmp_path / "transfer", proof))
    assert {path.name for path in restored.objects.iterdir()} == {
        proof["tree"]["sha256"],
        proof["used"][LAST],
        proof["parent"]["sha256"],
    }
    assert adapter.renew(target, early, raw, restored, replay=proof)[0] == late
    assert not adapter.PRIVATE_MEMBER.fullmatch("research-cache/objects/../ledger.json")
    with pytest.raises(ValueError, match="Missing active"):
        list(adapter.checkpoint_members(cache, dict(proof, tree=None)))
    with pytest.raises(ValueError, match="pending revision"):
        list(adapter.checkpoint_members(cache, None, pending_revision="main"))
    cache.data["mirror"]["other"] = {"path": "nba_stats/json/other"}
    with pytest.raises(ValueError, match="private research path"):
        list(adapter.checkpoint_members(cache, proof))


def test_off_day_correction_requires_verified_unchanged_core(public, tmp_path, monkeypatch):
    source, blobs, endpoint, calls = public
    target, raw, *_ = source
    stage = tmp_path / "scratch"
    folder = stage / directory(SEASON, REGULAR)
    install_inputs(folder, source)
    original = "7" * 40
    monkeypatch.setattr(adapter, "slice_target", lambda *_: replace(target, revision=original))
    # The core check and receipt parser belong to Data. Exercise the interface
    # after its unchanged-core branch has reproduced every published digest.
    approved = {"standings": "2" * 64}
    (folder / "receipt.json").write_bytes(body({"current_inputs": {"files": approved}}))
    prior = build(
        snapshot(fixture(FIRST, PRE), event(), fixture(LAST, POST, neutral=True), rev=original),
        {**blobs, FIRST: body(summary(fixture(FIRST, PRE), high=17))},
    )
    Change.plan(prior, {}).install(stage)
    before = parse_generation_files(manifest(stage, "parent"), "parent")
    report = dict(
        source_revision=REV,
        sources={
            k: dict(revision=REV, sha256=digest(raw)) for k in ("schedule", "finder", "player_logs")
        },
        latest_complete_slate=str(POST),
        finals_by_date={str(PRE): 1, str(POST): 1},
        finals=2,
        added_game_ids=[],
        supplements=approved,
    )
    cache = SourceCache(tmp_path / "optional", daily=DailyTransport())

    def prepare(observation, **kw):
        return adapter.prepare(
            stage,
            before,
            SEASON,
            cache,
            schedule=raw,
            endpoint=endpoint,
            observation=observation,
            **kw,
        )

    for bad in (
        dict(report, added_game_ids=[LAST]),
        dict(report, supplements={}),
        dict(report, sources={"schedule": report["sources"]["schedule"]}),
        dict(report, sources=dict(report["sources"], finder=dict(revision=original))),
        dict(report, finals_by_date={str(POST): 2}),
        dict(report, latest_complete_slate=str(PRE)),
    ):
        with pytest.raises(ValueError, match="Unproven"):
            prepare(bad)
    assert not cache.daily.requests
    change, proof = prepare(report)
    assert calls == [FIRST] and change.changed
    assert proof["revision"] == REV and change.raw == build(source, blobs).encode()
    assert prepare(report, replay=proof) == (change, proof)
    assert cache.daily.requests == 3
    assert predecessor(stage, before, SEASON, REGULAR) == prior
    # No parent ZIP survives in the worker handoff. Verify again from just
    # the successor's files, the parent manifest and the private checkpoint.
    change.install(stage)
    restored = SourceCache(carry(cache, tmp_path / "restored", proof))

    def replay():
        return adapter.prepare(
            stage, before, SEASON, restored, schedule=raw, observation=report, replay=proof
        )

    assert replay() == (change, proof)
    (restored.objects / proof["parent"]["sha256"]).write_bytes(change.raw)
    with pytest.raises(ValueError, match="changed"):
        replay()


def test_manifest_only_object_store_rollover_and_rollback(public, tmp_path, monkeypatch):
    from nbatools.data import data_source
    from tests.integration.test_data_source import (
        FakeR2Client,
        _configure_managed_cache,
        published_generation_objects,
    )

    source, blobs, *_ = public
    earlier = snapshot(fixture(FIRST, PRE))
    path = index_path(SEASON, REGULAR)
    pointer = data_source.ACTIVE_GENERATION_PATH.as_posix()

    def objects(name, sample):
        entries = dict(zip(inputs(SEASON, REGULAR), sample[2:], strict=True))
        entries[path] = build(sample, blobs).encode()
        return published_generation_objects(name, entries)[0]

    a = objects("one", earlier)
    b = objects("two", source)
    client = FakeR2Client(b | a)
    monkeypatch.delenv(data_source.DATA_GENERATION_ENV, raising=False)
    _configure_managed_cache(monkeypatch, tmp_path, client)
    try:
        with data_generation_context() as generation:
            assert generation == "one"
            client.objects[pointer] = b[pointer]
            assert set(selected(SEASON).games) == {FIRST}
            assert SEASON not in research.break_calendar(SEASON)
        with data_generation_context() as generation:
            assert generation == "two"
            assert set(selected(SEASON).games) == {FIRST, LAST}
            assert selected(SEASON).boundary == (PRE, EVENT, POST)
        assert not client.head_calls
        assert [key for key in client.get_calls if key.endswith(path)] == [
            f"generations/one/{path}",
            f"generations/two/{path}",
        ]
        client.objects[pointer] = a[pointer]
        assert set(selected(SEASON).games) == {FIRST}
    finally:
        data_source.reset_data_source_cache()


def test_retired_links_bind_successor_pins_and_active_replay_still_requires_sources(
    public, tmp_path, monkeypatch
):
    from nbatools.pipeline.game_evidence_stage import verify_recorded

    (target, raw, *tables), _, endpoint, calls = public
    stage = tmp_path / "candidate"
    root = stage / directory(SEASON, REGULAR)
    install_inputs(root, (target, raw, *tables))
    clock = "2029-02-21T16:00:00+00:00"
    receipt = dict(
        season=SEASON,
        season_type=REGULAR,
        through=str(POST),
        source_as_of=clock,
        source_schedule_sha256=digest(raw),
    )
    (root / "receipt.json").write_bytes(body(receipt))
    old = manifest(stage, "earlier")
    before = parse_generation_files(old, "earlier")
    monkeypatch.setattr(adapter, "slice_target", lambda *_: replace(target, revision=None))
    core = dict(
        source_revision=REV,
        finals=2,
        added_game_ids=[FIRST, LAST],
        sources={
            k: dict(revision=REV, sha256=digest(raw), source_as_of=clock)
            for k in ("schedule", "finder", "player_logs")
        },
        latest_complete_slate=str(POST),
        finals_by_date={str(PRE): 1, str(POST): 1},
    )
    cache = SourceCache(tmp_path / "private", daily=DailyTransport())

    def prepare(report, **kw):
        return adapter.prepare(
            stage, before, SEASON, cache, schedule=raw, observation=report, endpoint=endpoint, **kw
        )

    with pytest.raises(ValueError, match="older slice"):
        prepare(dict(core, supplements={}))
    with pytest.raises(ValueError, match="older slice"):
        prepare(dict(core, added_game_ids=["0022800999"]))
    assert not calls
    change, p = prepare(core)
    change.install(stage)
    (stage / MANIFEST_PATH).unlink()
    planned, _ = plan_object_reuse(manifest(stage, "later"), old)
    after = parse_generation_files(json.loads(planned), "later")
    assert prepare(core, replay=p) == (change, p)

    def retired(proof):
        return verify_recorded(
            before, after, base="earlier", receipt=receipt, observation=dict(core, research=proof)
        )

    assert retired(p) == change.verify(before, after, base="earlier") == set()
    for bad in (
        dict(p, sha256="b" * 64),
        dict(p, revision="0" * 40),
        dict(p, parent={}),
        dict(p, through=str(PRE)),
        dict(p, team_sha256="c" * 64),
        dict(p, bytes=1),
    ):
        with pytest.raises(ValueError):
            retired(bad)
    # Archiving a link cannot make proof-only verification sufficient for
    # activation. Active replay must still open and verify the original.
    (cache.objects / p["used"][LAST]).unlink()
    assert retired(p) == set()
    with pytest.raises(FileNotFoundError):
        prepare(core, replay=p)


def test_private_originals_and_retained_generations_are_isolated(public, tmp_path):
    source, boxes, endpoint, calls = public
    output = tmp_path / "data" / "generations" / "retained"
    install_inputs(output / directory(SEASON, REGULAR), source)
    change = Change.plan(build(source, boxes), {})
    with pytest.raises(ValueError, match="disposable"):
        change.install(output)
    assert not (output / change.name).exists()
    cache = SourceCache(tmp_path / "candidate" / "cache", daily=DailyTransport())
    with pytest.raises(ValueError, match="private originals"):
        adapter.prepare(tmp_path / "candidate", {}, SEASON, cache, schedule=source[1])
    cache.data["mirror"]["x"] = {"path": "nba_stats/json/scheduleleaguev2/2029.json"}
    with pytest.raises(ValueError, match="private research path"):
        adapter.renew(source[0], None, source[1], cache, endpoint=endpoint)
    assert not calls and not cache.data["attempts"] and cache.daily.requests == 0
