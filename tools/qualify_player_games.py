"""Prepare lossless historical game arrays from the existing local generation."""

import argparse
import io
import json
import os
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

from nbatools.data.box_index import FORMAT, RECEIPT, decode, path_for, source_digest
from nbatools.data.data_source import data_generation_context, data_path
from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.data.player_games import original_rows
from nbatools.data.schemas import normalize_season_type
from nbatools.data.seasons import int_to_season
from nbatools.data.verified import inventory
from tools.qualify_optional import digest, qualify_layer, write


def encode(rows):
    arrays = {}
    for name, column in rows.items():
        if column.dtype.kind in "OUS":
            codes, labels = pd.factorize(column)
            if codes.min() < 0 or codes.max() > 32767:
                raise ValueError("Unknown or excessive labels in closed competition")
            arrays["label_" + name] = np.asarray(labels, dtype=str)
            arrays[name] = codes.astype(np.int16)
        elif column.dtype.kind in "Mif":
            arrays[name] = column.to_numpy()
        else:
            raise ValueError("Unexpected box data type")
    content = io.BytesIO()
    np.savez_compressed(content, **arrays)
    return content.getvalue()


@contextmanager
def _closed_source(base):
    # The local, single-process qualification command never selects a live pointer.
    environment = dict(
        DATA_SOURCE="local",
        NBATOOLS_DATA_ROOT=str(base.parents[2]),
        NBATOOLS_DATA_GENERATION=base.name,
    )
    previous = {k: os.environ.get(k) for k in environment}
    try:
        os.environ.update(environment)
        with data_generation_context() as generation:
            if (
                generation != base.name
                or data_path(MANIFEST_PATH).resolve() != base / MANIFEST_PATH
            ):
                raise ValueError("Qualification must read its verified local predecessor")
            yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _prepare(stage, base):
    partitions = {}
    with _closed_source(base):
        files = inventory()
        if RECEIPT in files:
            raise ValueError("Predecessor already has an index")
        for year in range(1996, 2026):
            season = int_to_season(year)
            for kind in ("Regular Season", "Playoffs"):
                suffix = f"{season}_{normalize_season_type(kind)}"
                inputs = source_digest(files, suffix)
                if not inputs:
                    raise ValueError("Missing historical inputs")
                frame = original_rows(season, kind)
                path = path_for(suffix)
                write(stage, path, encode(frame))
                decoded = decode(stage / path, len(frame))
                pd.testing.assert_frame_equal(frame, decoded, check_exact=True)
                partitions[suffix] = dict(
                    input_sha256=inputs, sha256=digest(stage / path), rows=len(frame)
                )
    receipt = dict(format=FORMAT, partitions=partitions)
    write(stage, RECEIPT, json.dumps(receipt, sort_keys=True, indent=2).encode())
    return dict(
        partitions=len(partitions),
        rows=sum(p["rows"] for p in partitions.values()),
        receipt_sha256=digest(stage / RECEIPT),
    )


def qualify(base, manifest_sha256, work):
    base = base.resolve()
    return qualify_layer(base, manifest_sha256, work, "boxes", lambda stage: _prepare(stage, base))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--work", type=Path, required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))
