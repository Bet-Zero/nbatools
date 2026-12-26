"""Daily updates must carry the full qualified evidence or keep the verified parent."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from nbatools.operations import daily_evidence as daily
from tools import daily_probe as probe
from tools.daily_supplements import (
    PRIOR_BOX_REVISION,
    Renewal,
    _cached_boxes,
    _check,
    _index,
    missing_boxes,
    retained_inputs,
)
from tools.readiness_refresh import SourceCache, git_blob


def test_missing_traditional_uses_only_the_predecessors_intact_pinned_copy(tmp_path, monkeypatch):
    from tools import recovery_sources

    game = "0022600988"
    name = f"boxscoretraditionalv3/2027/{game}.json"
    original = b'{"retained":true}'
    prior = dict(
        current_inputs=dict(revision="a" * 40),
        recovery=dict(games={game: dict(traditional=daily.sha(original))}),
    )
    expected = ("a" * 40, daily.sha(original))
    assert missing_boxes({}, prior) == {name: expected}
    prior["current_inputs"]["revision"] = "b" * 40
    prior["recovery"]["games"][game]["traditional_revision"] = expected[0]
    assert missing_boxes({}, prior) == {name: expected}
    assert missing_boxes({name: dict(sha="c" * 40)}, prior) == {}
    assert missing_boxes({}, {}) == {}
    previous = tmp_path / "before" / "supplements" / name
    previous.parent.mkdir(parents=True)
    previous.write_bytes(original)
    calls = []

    def restore(repo, revision, path, limit, daily):
        calls.append((revision, path))
        return original

    monkeypatch.setattr(recovery_sources, "_blob", restore)

    def attempt(dest):
        stage = Renewal(
            tmp_path,
            tmp_path / dest,
            dict(revision="c" * 40),
            SourceCache(tmp_path / "cache"),
            replay=False,
            exact=None,
            previous_folder=tmp_path / "before" / "recovery",
        )
        stage.missing = missing_boxes({}, prior)
        return stage.read(name)

    assert attempt("intact") == original and not calls
    previous.write_bytes(b"{}")
    with pytest.raises(ValueError, match="Changed historical"):
        attempt("changed")
    assert not calls
    previous.unlink()
    assert attempt("absent") == original
    assert calls == [("a" * 40, "nba_stats/json/" + name)]
    monkeypatch.setattr(recovery_sources, "_blob", lambda *a: b"{}")
    with pytest.raises(ValueError, match="differs"):
        attempt("wrong")


def test_only_verified_cached_boxes_extend_the_first_live_input_set(tmp_path, monkeypatch):
    prior = {"seed": 355}
    monkeypatch.setattr(daily, "INITIAL_SLICE_SHA256", daily.sha(b'{"seed": 355}\n'))
    cache = SourceCache(tmp_path / "cache")
    retained = tmp_path / "retained"
    inventory = {"revision": "a" * 40, "entries": {"selected": []}}
    boxes = [f"boxscoretraditionalv3/2027/00226{i:05d}.json" for i in range(65)]
    keys = sorted(daily.CURRENT_INPUTS) + boxes
    for key in keys:
        item = retained / key
        item.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"original": key}).encode()
        item.write_bytes(data)
        inventory["entries"]["selected"].append(
            dict(path="nba_stats/json/" + key, sha=git_blob(data), size=len(data))
        )

    def reopen(previous=prior, replay=False):
        return retained_inputs(retained, inventory, replay=replay, cache=cache, prior=previous)

    with pytest.raises(ValueError, match="budget"):
        reopen()

    def remember(key, revision):
        data = (retained / key).read_bytes()
        cache.import_mirror(
            data,
            path="nba_stats/json/" + key,
            blob=git_blob(data),
            revision=revision,
            provenance={"basis": "controlled"},
        )

    remember(boxes[0], "b" * 40)
    with pytest.raises(ValueError, match="budget"):
        reopen()
    remember(boxes[0], PRIOR_BOX_REVISION)
    assert set(reopen()) == set(keys)
    for previous, replay in ((prior, True), ({"seed": 356}, False)):
        with pytest.raises(ValueError, match="budget"):
            reopen(previous, replay)
    changed = json.dumps({"different": True}).encode()
    (retained / boxes[0]).write_bytes(changed)
    inventory["entries"]["selected"][-65].update(sha=git_blob(changed), size=len(changed))
    with pytest.raises(ValueError, match="budget"):
        reopen()
    for key in boxes[1:]:
        remember(key, PRIOR_BOX_REVISION)
    reused = _cached_boxes(_index(inventory), cache, prior, False)
    assert len(reused) == daily.INITIAL_CACHED_BOXES == 59 and boxes[0] not in reused
    assert len(reopen()) == len(keys)
    (cache.objects / reused[boxes[1]]).write_bytes(b"damaged")
    with pytest.raises(ValueError):
        reopen()


def test_fresh_inputs_are_bound_to_one_complete_mirror_tree(tmp_path):
    data = b'{"resultSets": []}'
    inventory = {"entries": {"selected": []}}
    for key in daily.CURRENT_INPUTS:
        path = tmp_path / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        inventory["entries"]["selected"].append(
            {"path": "nba_stats/json/" + key, "sha": git_blob(data), "size": len(data)}
        )
    expected = {key: daily.sha(data) for key in daily.CURRENT_INPUTS}
    assert retained_inputs(tmp_path, inventory, replay=False) == expected
    key = daily.CONTEXT_SOURCES["bio"]
    (tmp_path / key).write_bytes(b"{}")
    with pytest.raises(ValueError, match="Git tree"):
        retained_inputs(tmp_path, inventory, replay=False)
    (tmp_path / key).rename(tmp_path / "outside.json")
    with pytest.raises(ValueError, match="Unapproved"):
        retained_inputs(tmp_path, inventory, replay=False)
    (tmp_path / "outside.json").rename(tmp_path.parent / (tmp_path.name + "-unrelated"))
    with pytest.raises(ValueError, match="Incomplete"):
        retained_inputs(tmp_path, inventory, replay=False)
    changed = json.dumps({"resultSets": [{"name": "Standings", "headers": ["added"]}]}).encode()
    with pytest.raises(ValueError, match="schema changed"):
        _check(daily.CONTEXT_SOURCES["standings"], changed, {})


def test_source_only_updates_are_visible_and_unchanged_inputs_are_a_noop(tmp_path):
    inputs = {key: daily.sha(b"{}") for key in daily.CURRENT_INPUTS}
    prior = {"current_inputs": {"files": inputs, "revision": "a" * 40}}
    exact = tmp_path / "exact"
    exact.mkdir()
    for key in inputs:
        (exact / key.replace("/", "-")).write_bytes(b"{}")

    def renewal(name, version="b"):
        return Renewal(
            tmp_path, tmp_path / name, {"revision": version * 40}, None, replay=True, exact=exact
        )

    assert not renewal("identical", "a").required(prior, core_changed=False)
    with pytest.raises(ValueError, match="unchanged immutable revision"):
        renewal("fake", "a").required(prior, core_changed=True)
    assert not renewal("same").required(prior, core_changed=False)
    game = "0022600999"
    box = f"boxscoretraditionalv3/2027/{game}.json"
    (exact / box.replace("/", "-")).write_bytes(b"{}")
    case = dict(
        traditional=daily.sha(b"{}"),
        inputs="c" * 64,
        solution="d" * 64,
        sources=dict(boxscoresummaryv3="1" * 64, playbyplayv3="2" * 64, identity="3" * 64),
    )
    earlier = dict(prior, recovery=dict(games={game: case}))
    for label, changes in [
        ("quiet", {}),
        ("revised", dict(investigated=True)),
        ("presentation", dict(sources=dict(case["sources"], boxscoresummaryv3="9" * 64))),
        ("retained", dict(original_revisions=dict(playbyplayv3="a" * 40))),
        ("partial", dict(inputs="f" * 64)),
    ]:
        stage = renewal(label)
        stage.read(box)
        step = dict(case, investigated=False)
        step.update(changes)
        stage.recovery = SimpleNamespace(binding=dict(games={game: step}))
        assert stage.required(earlier, core_changed=False) is bool(changes)
    (exact / "commonteamroster-2027-1610612737.json").write_bytes(b'{"resultSets":[]}')
    assert renewal("transfer").required(prior, core_changed=False)
    with pytest.raises(ValueError, match="Unexpected"):
        renewal("bad").read("../private.json")


def test_daily_current_scope_is_narrow_and_requires_renewed_sources_and_populations():
    files = {name: daily.sha(name.encode()) for name in daily.CURRENT_INPUTS}
    game = "0022600999"
    box = f"boxscoretraditionalv3/2027/{game}.json"
    observed = {
        "supplements": {**files, box: "a" * 64},
        "source_revision": "b" * 40,
        "added_game_ids": [game],
    }
    rows = dict.fromkeys(daily.DAILY_DATASETS | daily.CONTEXT_TABLES, 30)
    rows.update(team_game_advanced=712, team_game_stats=712, games=356, player_game_stats=7866)

    def scope(games):
        return {
            "validation": {
                "datasets": [
                    {"name": name, "row_count": count}
                    for name, count in {**rows, "games": games}.items()
                ]
            }
        }

    old, new = scope(355), scope(356)
    new["current_inputs"] = {"files": files, "revision": observed["source_revision"]}
    before = {key: SimpleNamespace(sha256="0" * 64) for key in daily.CURRENT_FILES}
    after = {key: SimpleNamespace(sha256="1" * 64) for key in before}
    for path, key in daily.TURNOVER_FILES.items():
        after[path].sha256 = files[key]
    assert set(daily._renewal(observed, old, new, before, after)) == daily.CURRENT_FILES
    assert all("2026-27" in name for name in daily.CURRENT_FILES)
    cases = {game: dict(state="recovered", traditional=observed["supplements"][box])}
    proof = dict(policy=1, revision=observed["source_revision"], games=cases, changes=[])
    bound = dict(
        new,
        recovery=dict(games=cases, digest=daily.sha(json.dumps(proof, sort_keys=True).encode())),
    )
    daily._renewal(dict(observed, recovery=proof), old, bound, before, after)
    for attempt in (observed, dict(observed, recovery=dict(proof, changes=[{}]))):
        with pytest.raises(ValueError, match="recovery"):
            daily._renewal(attempt, old, bound, before, after)
    with pytest.raises(ValueError, match="recovery"):
        daily._renewal(observed, dict(old, recovery=bound["recovery"]), new, before, after)
    for path in (
        daily.ROSTER_PROOF,
        daily.TURNOVER_PROOF,
        daily.ROLE_TABLE,
        daily.TURNOVER_TABLE,
        *daily.TURNOVER_FILES,
    ):
        with pytest.raises(ValueError):
            daily._renewal(observed, old, new, before, {**after, path: before[path]})
    for path in (
        box,
        daily.CONTEXT_SOURCES["standings"],
        next(iter(daily.TURNOVER_SOURCES.values())),
    ):
        bad = deepcopy(observed)
        del bad["supplements"][path]
        assert daily.source_fingerprint(observed) != daily.source_fingerprint(bad)
        with pytest.raises(ValueError):
            daily._renewal(bad, old, new, before, after)
    with pytest.raises(ValueError):
        daily._renewal(
            observed, old, dict(new, withheld_files={"rosters": "a" * 64}), before, after
        )


def test_pinned_sources_bind_exact_new_final_ids_and_operating_mode():
    game = "0022600999"
    old = dict(supplements={}, added_game_ids=[game], capture_mode="simulated")
    pin = daily.source_fingerprint(old)
    for change in (
        dict(added_game_ids=["0022600299"]),
        dict(capture_mode="live"),
        dict(capture_mode="replay"),
    ):
        assert daily.source_fingerprint(dict(old, **change)) != pin
    assert daily.capture_mode({"simulated": True}, True) == "simulated"
    assert daily.capture_mode({}, True) == "replay"
    assert daily.capture_mode({}, False) == "live"
    with pytest.raises(ValueError, match="simulated"):
        daily.capture_mode({"simulated": True}, False)


def test_probe_checks_new_team_turnovers_against_the_receipted_official_counts(tmp_path):
    original = json.dumps(
        {"resultSets": [{"headers": ["TEAM_ID", "GAME_ID", "TOV"], "rowSet": [[1, "a", 3]]}]}
    ).encode()
    path = f"raw/team_turnover_sources/{daily.SLICE.name}/base.json"
    receipt = json.dumps(
        {"current_inputs": {"files": {daily.TURNOVER_SOURCES["base"]: daily.sha(original)}}}
    ).encode()
    for name, data in (
        (path, original),
        (daily.SLICE / daily.RECEIPT, receipt),
        (daily.TURNOVER_PROOF, json.dumps({"receipt_sha256": daily.sha(receipt)}).encode()),
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    assert probe._team_turnovers(tmp_path, 1, ["a"]) == 3
    (tmp_path / path).write_bytes(b"{}")
    with pytest.raises(ValueError, match="Unverified"):
        probe._team_turnovers(tmp_path, 1, ["a"])


def test_prime_a_fresh_worker_from_checked_inputs_only(tmp_path):
    from tools.daily_supplements import reuse_qualified_inputs
    from tools.readiness_refresh import SourceCache

    parent = tmp_path / "candidate"
    inputs = tmp_path / "inputs"
    (parent / "metadata").mkdir(parents=True)
    (inputs / "context").mkdir(parents=True)
    data = b'{"resultSets":[]}'
    hashes = {
        name: daily.sha(data) for name in daily.CURRENT_INPUTS - set(daily.TURNOVER_FILES.values())
    }
    (parent / "metadata/context-sources.json").write_text(
        json.dumps(dict(revision="c" * 40, files=hashes))
    )
    for name in hashes:
        (inputs / "context" / name.replace("/", "-")).write_bytes(data)
    for name in daily.TURNOVER_FILES:
        path = parent / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    cache = SourceCache(tmp_path / "source")
    reuse_qualified_inputs(parent, inputs, cache)
    assert len(cache.data["mirror"]) == len(daily.CURRENT_INPUTS)
    (inputs / "context" / next(iter(hashes)).replace("/", "-")).write_bytes(b"{}")
    other = SourceCache(tmp_path / "other")
    with pytest.raises(ValueError, match="changed"):
        reuse_qualified_inputs(parent, inputs, other)
    assert not other.data["mirror"]
