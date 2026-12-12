"""Check exact indexed cells, source binding, invalidation and the raw fallback."""

import hashlib
import io
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from nbatools.data import box_index
from nbatools.data.generation_manifest import GenerationFile
from nbatools.data.participation.historical_clocks import apply_historical_clocks
from nbatools.data.player_games import load_player_season, original_rows
from nbatools.data.schemas import normalize_season_type
from nbatools.data.seasons import int_to_season
from tools.qualify_player_games import encode


def test_lossless_index_and_untrusted_encodings():
    frame = pd.DataFrame(
        dict(
            game_id=["0022500056", "0022500057"],
            player_name=["Dončić", "Dončić"],
            participation=["played", "unknown"],
            team_id=[1610612747] * 2,
            game_date=pd.to_datetime(["2025-10-24", "2025-10-25"]),
            minutes=[1 / 600, 0],
            exact_minutes=[1 / 600, np.nan],
        )
    )
    data = encode(frame)
    assert data == encode(frame)
    pd.testing.assert_frame_equal(frame, box_index.decode(io.BytesIO(data), 2), check_exact=True)
    for size in (0, 1, 3, 100000):
        with pytest.raises(ValueError):
            box_index.decode(io.BytesIO(data), size)
    with pytest.raises(ValueError, match="labels"):
        encode(frame.assign(participation=[None, "unknown"]))
    for columns in (
        {"player_id": np.array([None], dtype=object)},
        {"game_id": np.array([-1]), "label_game_id": np.array(["000000001"])},
    ):
        broken = io.BytesIO()
        np.savez_compressed(broken, **columns)
        broken.seek(0)
        with pytest.raises(ValueError):
            box_index.decode(broken, 1)


def test_index_inactive_after_clock_or_box_change(monkeypatch, tmp_path):
    suffix = "2025-26_regular_season"
    target = box_index.path_for(suffix)
    path = tmp_path / "games.npz"
    path.write_bytes(encode(pd.DataFrame(dict(pts=[2, 1]))))
    info = GenerationFile(132, "f" * 64)
    files = {
        f"raw/{key}/{suffix}.csv": info
        for key in ("team_game_stats", "player_game_stats", "games", "player_game_period_stats")
    }
    files[box_index.RECEIPT] = info
    files[target] = GenerationFile(
        path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest()
    )
    proof = dict(
        sha256=files[target].sha256, rows=2, input_sha256=box_index.source_digest(files, suffix)
    )
    monkeypatch.setattr(box_index, "inventory", lambda: files)
    monkeypatch.setattr(box_index, "_proof", lambda key: {suffix: proof})
    monkeypatch.setattr(box_index, "verify", lambda name: path)
    assert list(box_index.indexed_rows(suffix).pts) == [2, 1]
    # Unrelated daily data never invalidates a checked historical partition.
    files["qualified_slices/2026-27_regular_season/receipt.json"] = info
    assert len(box_index.indexed_rows(suffix)) == 2
    for name in [target, *(k for k in files if k.startswith("raw/"))]:
        original = files[name]
        files[name] = replace(original, sha256="0" * 64)
        assert box_index.indexed_rows(suffix) is None
        files[name] = original
    files[f"raw/rotation_evidence/{suffix}/0022500001-gamerotation.json"] = info
    assert box_index.indexed_rows(suffix) is None


@pytest.mark.needs_data
def test_historical_projection_matches_verified_originals(restored_data):
    indexed = (restored_data / box_index.RECEIPT).exists()
    # Always prove old and modern restorations even without the acceleration files.
    years = range(1996, 2026) if indexed else (1996, 2025)
    for year in years:
        season = int_to_season(year)
        for kind in ("Regular Season", "Playoffs"):
            suffix = f"{season}_{normalize_season_type(kind)}"
            original = original_rows(season, kind)
            if indexed:
                selected = box_index.indexed_rows(suffix)
                assert selected is not None
                actual = load_player_season(season, kind).rows
                corrected, _ = apply_historical_clocks(original, season, kind)
                pd.testing.assert_frame_equal(corrected, actual, check_exact=True)
            else:
                assert box_index.indexed_rows(suffix) is None
                selected = box_index.decode(io.BytesIO(encode(original)), len(original))
            pd.testing.assert_frame_equal(original, selected, check_exact=True)
    assert box_index.indexed_rows("2026-27_regular_season") is None
