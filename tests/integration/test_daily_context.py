"""An optional snapshot may be retained without letting the stale table answer a question."""

import csv
import json
import shutil

import pytest

from nbatools.data import data_source as source
from nbatools.data import qualified_slices as slices
from nbatools.operations import daily_evidence as daily


@pytest.mark.needs_data
def test_current_maxey_embiid_split_against_both_final_scores_and_clocks(restored_data):
    """Recheck the old seven-game split from complete player boxes, including the Dec 10 return."""
    from nbatools.engine import PlayerGameRequest, execute

    root = restored_data / daily.SLICE / "raw"
    through = min("2026-12-10", json.loads((root.parent / daily.RECEIPT).read_bytes())["through"])

    def rows(dataset):
        with (root / dataset / f"{daily.SLICE.name}.csv").open() as source:
            yield from csv.DictReader(source)

    sides = {(r["game_id"], r["team_id"]): r for r in rows("team_game_stats")}
    appearances = {
        (r["game_id"], r["player_id"]): r
        for r in rows("player_game_stats")
        if r["team_abbr"] == "PHI" and r["game_date"] <= through
    }
    maxey = {gid: r for (gid, pid), r in appearances.items() if pid == "1630178"}
    embiid = {gid: r for (gid, pid), r in appearances.items() if pid == "203954"}
    assert all(float(r["minutes"]) > 0 for r in (*maxey.values(), *embiid.values()))
    # Philadelphia score, opponent score, Maxey points and elapsed tenths of a second.
    # The four additional Final Boxes in the earlier v3 packet report whole seconds.
    without = {
        "0022600117": (93, 106, 29, 20227),
        "0022600148": (109, 104, 38, 22710),
        "0022600236": (131, 124, 27, 21321),
        "0022600288": (111, 128, 22, 20850),
        "0022600055": (111, 104, 30, 22360),
        "0022600301": (93, 131, 17, 15310),
        "0022600328": (119, 103, 26, 19730),
    }
    assert maxey.keys() - embiid.keys() == without.keys()
    for gid, expected in without.items():
        row = maxey[gid]
        team = sides[gid, row["team_id"]]
        other = sides[gid, team["opponent_team_id"]]
        assert (
            int(team["pts"]),
            int(other["pts"]),
            int(row["pts"]),
            round(float(row["minutes"]) * 600),
        ) == expected

    def sample(state, end):
        result = execute(
            PlayerGameRequest(
                season=daily.SEASON,
                season_type=daily.KIND,
                team_ids=[1610612755],
                player_ids=[1630178],
                steps=[dict(player_id=203954, state=state)],
                calculation="total",
                metric="pts",
                end_date=end,
            )
        )
        assert result.complete and result.excluded == 0
        (row,) = result.rows
        return set(row.game_ids), result.matched

    for state in ("without", "missed"):
        games, matched = sample(state, through)
        assert games == without.keys()
        assert (matched.games, matched.wins, matched.losses) == (7, 4, 3)
        assert [matched.totals[k] for k in ("pts", "reb", "ast")] == [189, 32, 39]
        assert matched.totals["minutes"] == pytest.approx(sum(t[3] for t in without.values()) / 600)
    games, matched = sample("with", "2026-12-04")
    assert (matched.games, matched.total) == (16, 379)
    assert games == {
        g for g in maxey.keys() & embiid.keys() if maxey[g]["game_date"] <= "2026-12-04"
    }
    if through == "2026-12-10":
        returned, current = sample("with", through)
        assert returned == games | {"0022601227"}
        assert (current.games, current.total) == (17, 398)


def test_context_changes_only_when_its_population_moves():
    tables = daily.DAILY_DATASETS | slices.CONTEXT_TABLES
    records = {
        name: dict(name=name, path=f"raw/{name}/one.csv", file_sha256="1" * 64, row_count=36)
        for name in tables
    }
    availability = {"raw/availability.csv": "2" * 64}
    prior = dict(validation=dict(datasets=list(records.values())), supplemental_files=availability)
    inputs = {r["path"]: r["file_sha256"] for r in records.values()}

    def after(**options):
        return daily.context_after(prior, inputs, options.pop("players", 36), **options)

    inputs[records["schedule"]["path"]] = "3" * 64
    assert after()[1] == {}
    with pytest.raises(ValueError, match="unrelated"):
        after(drop_availability=True)
    inputs[records["player_game_stats"]["path"]] = "4" * 64
    assert after()[1] == {}
    assert after(drop_availability=True)[1] == availability
    inputs[records["team_game_stats"]["path"]] = "5" * 64
    assert set(after()[0]) == daily.DAILY_DATASETS | {"rosters"}
    active, inactive = after(players=50)
    assert set(active) == daily.DAILY_DATASETS
    assert inactive == {records[key]["path"]: "1" * 64 for key in slices.CONTEXT_TABLES}
    prior["validation"]["datasets"] = [records[key] for key in active]
    prior["withheld_files"] = inactive
    assert after()[1] == inactive


def test_separate_renewal_binds_only_the_verified_successor_and_its_sources(tmp_path, monkeypatch):
    from tools import daily_store as store
    from tools import qualify_current_context as context

    root = tmp_path / "store"
    root.mkdir()
    code = "c" * 40
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setattr(store, "code_revision", lambda: code)
    (root / store.MARKER).write_bytes(store.encode(dict(root=str(root), isolated=True, code=code)))
    receipt = dict(
        observation=dict(source_revision="e" * 40),
        verified_pointer=dict(generation_id="next", manifest_sha256="d" * 64),
    )
    active = store.publication_pointer(receipt)
    calls = []
    monkeypatch.setattr(store, "verified_active", lambda folder, revision: active)
    monkeypatch.setattr(context, "qualify", lambda *a, **kw: calls.append((a, kw)))
    base = root / store.TREES / "next"
    work, inputs = tmp_path / "new", tmp_path / "captures"
    path = root / "receipts" / f"{active['receipt_sha256']}.json"
    path.parent.mkdir()
    path.write_bytes(store.encode(receipt))
    with pytest.raises(ValueError, match="separate"):
        context.renew(root, root / "nested", inputs)
    with pytest.raises(ValueError, match="first qualification"):
        context.renew(root, work, inputs)
    (base / "metadata").mkdir(parents=True)
    (base / "metadata/context-sources.json").write_bytes(b"{}")
    context.renew(root, work, inputs, source_pin="f" * 64)
    path.write_bytes(store.encode(dict(receipt, observation=dict(source_revision="a" * 40))))
    with pytest.raises(ValueError, match="receipt changed"):
        context.renew(root, work, inputs)
    assert calls == [
        (
            (base, "d" * 64, work, inputs, "e" * 40),
            dict(source_pin="f" * 64, renewal=active["receipt_sha256"]),
        )
    ]
    active["receipt_sha256"] = store.SEED_RECEIPT
    with pytest.raises(ValueError, match="transition"):
        context.renew(root, work, inputs)
    assert not work.exists() and not (root / store.POINTER).exists()


@pytest.mark.needs_data
def test_verified_inactive_context_cannot_fall_back_to_arbitrary_ordinary_bytes(
    tmp_path,
    restored_data,
    monkeypatch,
):
    generation = "withheld"
    target = tmp_path / "data/generations" / generation
    folder = target / daily.SLICE
    shutil.copytree(restored_data / daily.SLICE, folder)
    receipt = folder / daily.RECEIPT
    doc = json.loads(receipt.read_bytes())
    name = f"raw/team_game_advanced/{daily.SLICE.name}.csv"
    path = folder / name
    if path.exists():
        doc = slices.build_receipt(
            folder,
            season=daily.SEASON,
            kind=daily.KIND,
            through=doc["through"],
            observed_at=doc["observed_at"],
            source_as_of=doc["source_as_of"],
            source_schedule_sha256=doc["source_schedule_sha256"],
            datasets=tuple(daily.DAILY_DATASETS),
            unqualified_metrics=doc["unqualified_metrics"],
            withheld_files={
                row["path"]: row["file_sha256"]
                for row in doc["validation"]["datasets"]
                if row["name"] in slices.CONTEXT_TABLES
            },
        )
    else:
        path.parent.mkdir(parents=True)
        path.write_bytes(b"stale data\n")
        doc["withheld_files"] = {name: daily.sha(path.read_bytes())}
    receipt.write_text(json.dumps(doc))
    slices.validate_staged_slices(target)
    with pytest.raises(ValueError, match="inactive"):
        slices._validate_receipt(
            dict(doc, withheld_files={next(iter(daily.FILES)): "1" * 64}), daily.SEASON, daily.KIND
        )
    # Even a subsequently planted, non-inventory fallback cannot satisfy the read.
    ordinary = target / name
    ordinary.parent.mkdir(parents=True)
    ordinary.write_text("shadow data\n")
    with pytest.raises(ValueError, match="shadows"):
        slices.validate_staged_slices(target)
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("NBATOOLS_DATA_GENERATION", generation)
    source.reset_data_source_cache()
    try:
        with source.data_generation_context():
            assert name not in slices.served_paths()
            assert not source.data_exists(name)
            assert not source.data_glob("raw/team_game_advanced/*.csv")
            with pytest.raises(FileNotFoundError):
                source.data_read_text(name)
            assert source.data_exists(f"raw/games/{daily.SLICE.name}.csv")
    finally:
        source.reset_data_source_cache()
