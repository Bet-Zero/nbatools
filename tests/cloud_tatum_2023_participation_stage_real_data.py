"""Qualify a new candidate before composition; no collection or publication.

Phase1 is independently source-reviewed and qualifies all278 canonical cells
before the composer may see its candidate ZIP. It is not a previously accepted
artifact. Both phase outputs remain pending final independent output acceptance.
Any phase failure persists diagnostics and retains already prepared artifacts.
"""

import hashlib
import json
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd
import pytest

from nbatools.commands._player_identity import player_name_key
from nbatools.commands.pipeline.pull_player_game_availability import COLUMNS
from tests.cloud_composed_participation_stage_real_data import (
    PACKAGES,
    _receipt_json_default,
)

pytestmark = [pytest.mark.needs_data, pytest.mark.engine]
ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "working/nba-tools-completion-program"
EVIDENCE = PROGRAM / "source-evidence/k08-tatum-2023"
REQUEST = PROGRAM / "collection-requests/bos-tatum-participation-remaining-2023-24.json"
ACCEPTED = PROGRAM / "source-evidence/k08-composition/staging-acceptance-source.zip"
ACCEPTED_SHA = "4ce53f28bd44230138f000927d3ffa43dbe618759e265ce65e095b505ecb92cf"
BASE = "availability-lebron-season-v1-20261031"
SEASON, BOS, TATUM = "2023-24", 1610612738, 1628369
CSV = "raw/player_game_availability/2023-24_regular_season.csv"
IMPORTS = CSV.replace(".csv", ".imports.json")
PINS = {
    "sources.json": "b262fa528acd053b94e3f573f6905fa69bd63cd4d9e92896b5a530c23b910065",
    "listed-fact-journal.json": "91dfa1ff88b1b6c3d2562d705b38b6fba3f3052ac1bbee0ca6dca8472a525dde",
    "source-qualification-review.json": "82d76d4f4277a5ccd0a7352c09c7ba8709615522324dba710228e37721bc3913",
    "independent-source-oracle.json": "d5d6120e6e5859dbd22f6028d949e760b8a3e923e43381b76b79e863b74b85ad",
}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _dump(path, receipt):
    path.write_text(json.dumps(receipt, indent=2, default=_receipt_json_default) + "\n")


@contextmanager
def _phase(receipt, path, name):
    receipt["phases"][name] = dict(status="running")
    _dump(path, receipt)
    try:
        yield
    except Exception as exc:
        receipt["phases"][name] = dict(
            status="failed", error_type=type(exc).__name__, error=str(exc)
        )
        raise
    else:
        receipt["phases"][name] = dict(status="passed")
    finally:
        _dump(path, receipt)


def _key(row):
    return tuple(int(row[k]) for k in ("game_id", "team_id", "player_id"))


def _compare_population(frame, facts, packets, canonical):
    """Compare every new cell to independent original facts, then canonical play."""
    assert list(frame.columns) == list(COLUMNS)
    actual = {_key(r): r for r in frame.to_dict("records")}
    expected = {_key(r): r for r in facts}
    assert len(actual) == len(frame) and len(expected) == len(facts)
    assert actual.keys() == expected.keys()
    for key, original in expected.items():
        row = actual[key]
        for field in ("game_date", "season", "season_type", "team_abbr", "participation_state"):
            assert row[field] == original[field], (key, field)
        assert row["player_name"] == original["player_name_raw"].strip(), key
        comment = (
            (original["comment_literal"] or "").strip()
            if original["traditional_row_literal"] is not None
            else "INACTIVE - BoxScoreSummaryV2 explicit listed row"
        )
        assert row["source_comment"] == comment, key
        if original["source_seconds"] is None:
            assert row["source_minutes"] == "", key
        else:
            assert float(row["source_minutes"]) == pytest.approx(
                original["source_seconds"] / 60, abs=1e-10
            ), key
        assert (
            row["source"]
            == f"nba_stats_structured_archive:2e44b7c039f104bc6b41a1de494411e83a03714e:{key[0]:010d}"
        )
        assert row["source_sha256"] == packets[key[0]]
        assert row["identity_source_sha256"] == ""
        assert row["coverage_scope"] == "listed_player_rows_only"
    positive = {k: f for k, f in expected.items() if f["participation_state"] == "played"}
    known = {_key(r): r for r in canonical.to_dict("records")}
    assert len(known) == len(canonical) and known.keys() == positive.keys()
    for key, row in known.items():
        assert player_name_key(row["player_name"]) == player_name_key(
            positive[key]["player_name_raw"]
        )
        assert float(row["pts"]) == positive[key]["source_points"], key


def _packet_bindings(root, rows, provenance):
    packets = {}
    for gid, group in rows.groupby(pd.to_numeric(rows.game_id)):
        values = set(group.source_sha256)
        assert len(values) == 1
        digest = values.pop()
        raw = (root / f"raw/player_game_availability_sources/{digest}.structured.json").read_bytes()
        assert _sha(raw) == digest
        packet = json.loads(raw)
        assert (
            packet["game_id"],
            packet["season"],
            packet["season_type"],
            packet["summary_version"],
        ) == (int(gid), SEASON, "Regular Season", 2)
        assert packet["revision"] == "2e44b7c039f104bc6b41a1de494411e83a03714e"
        captures = []
        for endpoint in ("boxscoretraditionalv3", "boxscoresummaryv2"):
            original = provenance["files"][f"{endpoint}_{gid:010d}.json"]
            item = packet["sources"][endpoint]
            assert (item["sha256"], item["size_bytes"], item["url"], item["file"]) == (
                original["sha256"],
                original["size_bytes"],
                original["url"],
                original["sha256"] + ".json",
            )
            retained = (root / "raw/player_game_availability_sources" / item["file"]).read_bytes()
            assert _sha(retained) == original["sha256"] and len(retained) == original["size_bytes"]
            captures.append(datetime.fromisoformat(original["retrieved_at"]))
        assert datetime.fromisoformat(packet["retrieved_at"]) == max(captures)
        packets[int(gid)] = digest
    return packets


def _candidate_zip(output, archive_path):
    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                archive.write(path, "candidate/" + path.relative_to(output).as_posix())
    return _sha(archive_path.read_bytes())


def _accepted_documents():
    # Metadata bindings only; old qualification, arithmetic and21queries are reused.
    docs = []
    for path, digest in PACKAGES:
        assert _sha(path.read_bytes()) == digest
        with ZipFile(path) as archive:
            name = next(n for n in archive.namelist() if n.endswith("/validation.json"))
            docs.append(json.loads(archive.read(name)))
    assert _sha(ACCEPTED.read_bytes()) == ACCEPTED_SHA
    with ZipFile(ACCEPTED) as archive:
        name = next(n for n in archive.namelist() if n.endswith("/validation.json"))
        accepted = json.loads(archive.read(name))
        assert len(accepted["overlay_files"]) == 407
        prefix = name.removesuffix("validation.json")
        bodies = {
            item["path"]: archive.read(prefix + item["path"]) for item in accepted["overlay_files"]
        }
    for item in accepted["overlay_files"]:
        assert (
            _sha(bodies[item["path"]]) == item["sha256"]
            and len(bodies[item["path"]]) == item["size_bytes"]
        )
    return docs, bodies


def _assert_record(result, ids, record):
    assert result.result_status == "ok" and result.route == "team_record", result.metadata
    sections = result.result.to_dict()["sections"]
    assert {int(r["game_id"]) for r in sections["game_log"]} == ids
    row = sections["summary"][0]
    assert (row["games"], row["wins"], row["losses"]) == (
        record["games"],
        record["wins"],
        record["losses"],
    )
    assert row["pts_avg"] == pytest.approx(record["points_average"], abs=0.001)
