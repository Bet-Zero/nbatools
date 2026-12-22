"""Keep the successor disconnected from live writers and deployment."""

import json
from pathlib import Path

import pytest

from nbatools.pipeline import generation_publication as publication
from nbatools.pipeline.generation_refresh import prune_r2_generations
from nbatools.pipeline.sync_r2 import _iter_sync_files


def test_review_branch_has_no_automatic_deployments():
    root = Path(__file__).resolve().parents[2]
    assert json.loads((root / "vercel.json").read_text())["git"]["deploymentEnabled"] is False
    policy = json.loads((root / ".github/data-publication-packages.json").read_text())
    assert policy["packages"] == {}


def test_remote_writers_cannot_use_runtime_credentials():
    with pytest.raises(publication.GenerationPublicationError, match="publication is disabled"):
        publication.publish_r2_generation("example")
    with pytest.raises(publication.GenerationPublicationError, match="rollback is disabled"):
        publication.rollback_r2_generation(
            expected=publication.R2RollbackTarget("current", "previous", "a" * 64)
        )
    with pytest.raises(publication.GenerationPublicationError, match="pruning is disabled"):
        prune_r2_generations(keep=4)


def test_offline_reference_data_never_enters_generation(tmp_path):
    for folder in ("raw", "reference"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "games.csv").write_text("game_id\n1\n")
    expected = [tmp_path / "raw/games.csv"]
    assert publication._iter_source_files(tmp_path) == expected
    assert _iter_sync_files(tmp_path) == expected
