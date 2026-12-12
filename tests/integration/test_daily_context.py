"""An optional snapshot may be retained without letting the stale table answer a question."""

import json
import shutil

import pytest

from nbatools.data import data_source as source
from nbatools.data import qualified_slices as slices
from nbatools.operations import daily_evidence as daily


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
