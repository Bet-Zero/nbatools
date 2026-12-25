"""Lossless column arrays for previously reconciled, closed competitions.

Only a projection of the verified box reader is stored. Conditions, ranks and
calculations are always evaluated on request. No executable serialization.
"""

import hashlib
import json
from functools import lru_cache
from zipfile import BadZipFile, ZipFile

import numpy as np
import pandas as pd

from nbatools.data.data_source import (
    data_prefetch,
    data_source_cache_key,
    verified_generation_files,
)
from nbatools.data.schemas import normalize_season_type
from nbatools.data.seasons import int_to_season
from nbatools.data.verified import inventory, verify

RECEIPT = "metadata/player-game-index.json"
FORMAT = 1


def path_for(suffix: str) -> str:
    return f"processed/verified_player_games/{suffix}.npz"


def source_digest(files, suffix):
    # Include the original validation receipt, raw, processed, period and
    # participation inputs. A newly supplied rotation also invalidates this view.
    inputs = {
        path: info.sha256
        for path, info in files.items()
        if path in {"metadata/backfill_manifest.csv", f"metadata/dataset_manifests/{suffix}.json"}
        or path.endswith(f"/{suffix}.csv")
        or path.startswith(f"raw/rotation_evidence/{suffix}/")
    }
    required = {
        f"raw/{key}/{suffix}.csv" for key in ("games", "team_game_stats", "player_game_stats")
    }
    if not required <= set(inputs):
        return None
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def decode(file, count):
    """Preserve integer IDs, exact floats, row order, dates and original labels."""
    if not 0 < count <= 50000:
        raise ValueError("Invalid indexed appearance count")
    with ZipFile(file) as archive:
        if len(archive.filelist) > 120 or sum(f.file_size for f in archive.filelist) > 48_000_000:
            raise ValueError("Oversized indexed partition")
    columns = {}
    with np.load(file, allow_pickle=False) as data:
        for name in data.files:
            if name.startswith("label_"):
                continue
            values = data[name]
            if values.shape != (count,) or values.dtype.kind not in "Mif":
                raise ValueError("Invalid indexed column")
            key = "label_" + name
            if key in data:
                labels = data[key]
                if (
                    labels.ndim != 1
                    or labels.dtype.kind != "U"
                    or values.dtype.kind != "i"
                    or not 0 <= values.min() <= values.max() < len(labels)
                ):
                    raise ValueError("Invalid indexed label")
                values = pd.array(labels.astype(object)[values], dtype="str")
            columns[name] = values
    return pd.DataFrame(columns, copy=False)


@lru_cache(maxsize=4)
def _proof(source_key: str):
    document = json.loads(verify(RECEIPT).read_bytes())
    if document["format"] != FORMAT:
        return {}
    return document["partitions"]


def _entry(files, suffix):
    if RECEIPT not in files:
        return None
    proof = _proof(data_source_cache_key()).get(suffix)
    path = path_for(suffix)
    if (
        not proof
        or path not in files
        or files[path].sha256 != proof["sha256"]
        or not proof["input_sha256"]
        or proof["input_sha256"] != source_digest(files, suffix)
    ):
        return None
    return path, proof["rows"]


def prefetch_seasons(start: int, end: int, kind: str, *, skip=()) -> None:
    """Overlap only authenticated index reads for the requested competition."""
    if start >= end:
        return
    files = verified_generation_files()
    if not files or RECEIPT not in files:
        return
    suffix = normalize_season_type(kind)
    paths = []
    for year in range(start, end + 1):
        if int_to_season(year) in skip:
            continue
        try:
            entry = _entry(files, f"{int_to_season(year)}_{suffix}")
        except TimeoutError:
            raise
        except (ValueError, KeyError, TypeError, OSError, EOFError):
            # An acceleration failure cannot change the original reader's result.
            continue
        if entry:
            paths.append(entry[0])
    if len(paths) > 1:
        data_prefetch(paths)


def indexed_rows(suffix):
    """Use a bound, verified projection or defer to the original loader."""
    try:
        entry = _entry(inventory(), suffix)
        if entry is not None:
            path, count = entry
            return decode(verify(path), count)
    except TimeoutError:
        raise
    except (BadZipFile, ValueError, KeyError, TypeError, OSError, EOFError):
        pass
    return None
