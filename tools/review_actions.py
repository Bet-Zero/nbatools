"""Build a local action-only review layer over the pinned held generation, offline.

Optional --archive verifies all retained cells against an existing upstream archive.
This command has no downloader, publication step or active pointer.
"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

from tools.cloud_cdn_archive import ARCHIVE_SHA256, ARCHIVE_URL, selected_sources
from tools.qualify_optional import (
    EVENT_ROWS,
    SUFFIX,
    event_boxes,
    qualify_layer,
    stage_events,
    write,
)

HELD = "e7197ef1ff629a101af686b2d70618d1cf8f70c7a41de89823e01c1d739b4957"
FACTS = Path(__file__).resolve().parents[1] / "tests/fixtures/verified/actions"
# Original single-game bytes and the projection of the 17 required fact fields.
PINS = {
    "0022500003": (
        "1f52949f833fe85929ff0a0654158a41a17d711f1cd92b8f78f1666bce3978d0",
        "c6e9f889d94912e3b9ad5fde87cc6f43875f36ee578e16661acc6f57ef478f05",
    ),
    "0022500622": (
        "3d5f64dab44a5e558150fd99e8ac658cc0f2c1dc0ae0a9fe991da602e80d0e22",
        "78b290be16169267f02f7587b7e2214c3f9dbb33f9d3db547a5b9587d02b7752",
    ),
    "0022500726": (
        "72f12d45bf679961c5e7c565aca5c78efd8a07d212b6158f898b75563a782b42",
        "4f193b99c7ef4a6473651839d824f56a0fcbef75785129d8eb3657644a364e76",
    ),
}
FIELDS = (
    "gameId actionNumber orderNumber period clock teamId personId actionType scoreHome "
    "scoreAway isFieldGoal shotResult xLegacy yLegacy shotDistance area assistPersonId"
).split()


def _csv(content, fields):
    rows = csv.DictReader(io.StringIO(content.decode(), newline=""))
    if not set(FIELDS) <= set(rows.fieldnames or ()):
        raise ValueError("Missing action evidence")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fields, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


def checked_inputs(archive=None):
    # Preserve provenance without requiring the optional development
    # bundles or access to the historical Git objects used to restore them.
    receipt = dict(
        archive_url=ARCHIVE_URL,
        attribution="shufinskiy/nba_data, Apache-2.0; original NBA CDN liveData playbyplay",
        collected_at="2026-10-18",  # first retained capture, 0022500003
        schema="cdn_live_pbp.v1",
    )
    full = {}
    if archive is not None:
        if archive.is_symlink() or archive.stat().st_size > 20_000_000:
            raise ValueError("Unexpected source archive")
        full = selected_sources(archive.read_bytes(), EVENT_ROWS)
    inputs = {}
    for game, (source, projection) in PINS.items():
        path = FACTS / f"{game}-cdn.csv"
        if path.is_symlink() or path.stat().st_size > 100_000:
            raise ValueError("Unexpected review input")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != projection:
            raise ValueError(f"Changed action facts for {game}")
        if game in full and (
            hashlib.sha256(full[game]).hexdigest() != source or _csv(full[game], FIELDS) != raw
        ):
            raise ValueError(f"Action facts differ from upstream for {game}")
        # Supply blank display fields required by the normalizer. No scores,
        # participants, attempts, locations or other observations are filled.
        inputs[game] = _csv(raw, [*FIELDS, "description", "subType", "playerName", "teamTricode"])
    return inputs, receipt


def replay(base, work, archive=None):
    inputs, receipt = checked_inputs(archive)

    def prepare(stage):
        events = stage_events(stage, inputs, receipt, *event_boxes(stage))
        events.update(
            archive_sha256=ARCHIVE_SHA256,
            review_fields=FIELDS,
            source_hashes=PINS,
            archive_checked=archive is not None,
        )
        proof = {"events": events}
        write(
            stage,
            f"metadata/court-sources/{SUFFIX}.json",
            json.dumps(proof, sort_keys=True, indent=2).encode(),
        )
        return proof

    qualify_layer(base, HELD, work, "review-actions", prepare)
    (result,) = (work / "data/generations").iterdir()
    return result.name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    print(replay(**vars(parser.parse_args())))
