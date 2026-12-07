"""Thirty structured games plus one official report qualify an isolated stage."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands.pipeline.pull_player_game_availability import backfill, validate_publication
from nbatools.data_source import data_path
from tools.availability_overlay import binding, preserve_cells, verify_append
from tools.stage_participation_collection import build_stage

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "working/nba-tools-completion-program"
REQUEST = PROGRAM / "collection-requests/lal-participation-remaining-2025-26.json"
SOURCES = PROGRAM / "source-evidence/k08-lal-remaining"
SUFFIX = "2025-26_regular_season.csv"
CSV = "raw/player_game_availability/" + SUFFIX
LAL = 1610612747
PEOPLE = {1629029: "Luka Doncic", 1630559: "Austin Reaves"}
FALLBACK_GAME = "0022500708"
SUPPLEMENT = PROGRAM / "collection-requests/lal-0708-report-fallback-2025-26.json"
REPORT_CACHE = SOURCES / "0708-official-report"
DNP = re.compile(
    r"^(DNP|DND|NWT|INACTIVE|DID NOT PLAY|DID NOT DRESS|NOT WITH TEAM|NOT PLAYING)\b", re.I
)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _original_fact(traditional, summary, *, player_id, team_id):
    """Independent listed-row oracle; neither omission nor zero proves absence."""
    facts, observations = set(), []
    for label, document, collection in [
        ("traditional", traditional, "players"),
        ("summary", summary, "inactives"),
    ]:
        found = [
            (int(document[side]["teamId"]), person)
            for side in ("homeTeam", "awayTeam")
            for person in document[side][collection]
            if int(person["personId"]) == player_id
        ]
        assert len(found) <= 1, "Duplicate source player identity"
        if not found:
            continue
        tid, person = found[0]
        assert tid == team_id, "Source player is associated with the opposite side"
        if label == "summary":
            state = "did_not_play"
        else:
            text = str(person["statistics"]["minutes"] or "").strip()
            # Actual retained Traditional originals use MM:SS. Accept an empty
            # clock only with an explicit nonparticipation comment below.
            if text:
                assert re.fullmatch(r"\d+:\d{2}(?:\.\d+)?", text), text
                minute, second = map(float, text.split(":"))
                assert 0 <= second < 60
                positive = minute * 60 + second > 0
            else:
                positive = False
            inactive = bool(DNP.match(str(person.get("comment", "")).strip()))
            assert not (positive and inactive), "Source clock and comment conflict"
            state = "played" if positive else "did_not_play" if inactive else "unknown"
        observations.append(dict(source=label, row=person, state=state))
        if state != "unknown":
            facts.add(state)
    assert len(facts) == 1, "Target has missing or conflicting explicit source facts"
    return dict(state=facts.pop(), observations=observations)


def _baseline_states(teams, players, ledger):
    dates = {int(r.game_id): pd.Timestamp(r.game_date).date() for r in teams.itertuples()}
    opponents = {int(r.game_id): int(r.opponent_team_id) for r in teams.itertuples()}
    facts = defaultdict(lambda: defaultdict(set))
    for rows, appearance in [(players, True), (ledger, False)]:
        for row in rows.loc[rows.player_id.isin(PEOPLE)].itertuples():
            gid, tid = int(row.game_id), int(row.team_id)
            if gid not in dates or appearance and not row.minutes > 0:
                continue
            assert pd.Timestamp(row.game_date).date() == dates[gid]
            assert tid in {LAL, opponents[gid]}
            facts[(int(row.player_id), gid)][tid].add(
                "played" if appearance else row.participation_state
            )
    result = {}
    for pid in PEOPLE:
        result[pid] = {}
        for gid in dates:
            sides = facts[(pid, gid)]
            assert len(sides) <= 1
            states = sides.get(LAL, set())
            assert not states or len(states) == 1 and states <= {"played", "did_not_play"}
            result[pid][gid] = (
                next(iter(states)) if states else "same_game_other_side" if sides else "unknown"
            )
    return result


def _combined_stage(tmp_path, request, *, candidate_sha):
    """Compose existing qualified structured and scoped-report importers only."""
    original = json.loads((SOURCES / "sources.json").read_bytes())
    supplement = json.loads(SUPPLEMENT.read_bytes())
    assert supplement["game_id"] == FALLBACK_GAME
    assert (supplement["target_team_id"], supplement["target_player_id"]) == (LAL, 1630559)
    assert supplement["base_generation"] == request["base_generation"]
    assert supplement["base_manifest_sha256"] == request["base_manifest_sha256"]
    valid = [row for row in request["requirements"] if row["game_id"] != FALLBACK_GAME]
    fallback = [row for row in request["requirements"] if row["game_id"] == FALLBACK_GAME]
    assert len(valid) == 35 and len(fallback) == 1
    assert fallback[0]["team_id"] == LAL and fallback[0]["player_id"] == 1630559
    assert supplement["game_date"] == fallback[0]["game_date"]
    filenames = {
        name for name in request["source_files"] if not name.endswith(f"_{FALLBACK_GAME}.json")
    }
    assert len(filenames) == 60
    derived = tmp_path / "structured-input"
    (derived / "sources").mkdir(parents=True)
    subset = {
        key: request[key]
        for key in (
            "schema_version",
            "dataset",
            "season",
            "season_type",
            "base_generation",
            "base_manifest_sha256",
            "revision",
            "repository",
        )
    }
    subset.update(
        requirements=valid,
        source_files={name: request["source_files"][name] for name in sorted(filenames)},
        classification="derived_30_game_staging_subset_not_acquisition_or_publication",
        parent_request_sha256=_sha(REQUEST.read_bytes()),
    )
    request_path = derived / "request.json"
    request_path.write_text(json.dumps(subset, indent=2) + "\n")
    (derived / "sources.json").write_text(
        json.dumps(
            dict(
                repository=original["repository"],
                revision=original["revision"],
                files={name: original["files"][name] for name in sorted(filenames)},
                parent_sources_sha256=_sha((SOURCES / "sources.json").read_bytes()),
            ),
            indent=2,
        )
        + "\n"
    )
    for name in sorted(filenames):
        path = SOURCES / "sources" / name
        assert not path.is_symlink()
        (derived / "sources" / name).write_bytes(path.read_bytes())
    ledger_path = CSV.removesuffix(".csv") + ".imports.json"
    baseline = {
        relative: data_path("data/" + relative).read_bytes() for relative in (CSV, ledger_path)
    }
    work, intermediate = tmp_path / "stage", tmp_path / "structured-overlay"
    partial = build_stage(request_path, derived, work, intermediate, candidate_sha=candidate_sha)
    assert partial["requested_target_count"] == 35 and partial["requested_game_count"] == 30
    root = work / "data"
    report_receipt_path = REPORT_CACHE / "20260201_LALNYK.json"
    report_receipt_raw = report_receipt_path.read_bytes()
    report_receipt = json.loads(report_receipt_raw)
    report_raw = (REPORT_CACHE / report_receipt["raw_file"]).read_bytes()
    assert report_receipt["source_url"] == supplement["source_url"]
    assert (
        _sha(report_raw) == report_receipt["sha256"]
        and len(report_raw) == report_receipt["size_bytes"]
    )
    backfill(
        "2025-26",
        root=root,
        source="report",
        game_ids=[int(FALLBACK_GAME)],
        cached_reports=REPORT_CACHE,
        imported_team_ids=[LAL],
    )
    after = pd.read_csv(root / CSV)
    report_rows = after.loc[after.game_id.eq(int(FALLBACK_GAME))]
    assert report_rows.team_id.eq(LAL).all() and not report_rows.empty
    assert report_rows.source.eq("nba_official_finalbox:20260201_LALNYK").all()
    target = report_rows.loc[report_rows.player_id.eq(fallback[0]["player_id"])]
    assert len(target) == 1 and target.game_date.item() == fallback[0]["game_date"]
    assert target.participation_state.item() == "did_not_play"
    games = sorted({row["game_id"] for row in request["requirements"]})
    append = {
        CSV: binding(baseline[CSV], games, added_records=len(after) - 804),
        ledger_path: binding(baseline[ledger_path], games, added_records=31),
    }
    (root / CSV).write_bytes(
        preserve_cells(CSV, baseline[CSV], (root / CSV).read_bytes(), append[CSV])
    )
    verify_append(
        ledger_path, baseline[ledger_path], (root / ledger_path).read_bytes(), append[ledger_path]
    )
    validate_publication(root)
    output = tmp_path / "overlay"
    output.mkdir()
    files = []
    for directory in ("raw/player_game_availability", "raw/player_game_availability_sources"):
        for path in sorted((root / directory).iterdir()):
            relative, raw = path.relative_to(root).as_posix(), path.read_bytes()
            if partial["base_file_hashes"].get(relative) == _sha(raw):
                continue
            assert relative not in partial["base_file_hashes"] or relative in append
            destination = output / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
            files.append(dict(path=relative, size_bytes=len(raw), sha256=_sha(raw)))
    quarantined = {
        name: original["files"][name]["sha256"]
        for name in request["source_files"]
        if name not in filenames
    }
    assert not set(quarantined.values()) & {row["sha256"] for row in files}
    assert {
        row["path"] for row in files if row["path"].startswith("raw/player_game_availability/")
    } == set(append)
    validation = {
        **partial,
        "input_hashes": {
            **partial["input_hashes"],
            "full_request": _sha(REQUEST.read_bytes()),
            "full_sources.json": _sha((SOURCES / "sources.json").read_bytes()),
            "source-qualification.json": _sha((SOURCES / "source-qualification.json").read_bytes()),
            "report_supplement_request": _sha(SUPPLEMENT.read_bytes()),
            "report_receipt": _sha(report_receipt_raw),
            "report_original_pdf": _sha(report_raw),
        },
        "append_only": append,
        "requested_target_count": 36,
        "requested_game_count": 31,
        "qualified_targets": [
            *partial["qualified_targets"],
            {
                **{
                    key: fallback[0][key]
                    for key in ("game_id", "game_date", "team_id", "player_id")
                },
                "state": target.participation_state.item(),
            },
        ],
        "overlay_files": files,
        "strategy": "30_structured_games_plus_one_LAL_only_official_report",
        "full_request_sha256": _sha(REQUEST.read_bytes()),
        "full_sources_manifest_sha256": _sha((SOURCES / "sources.json").read_bytes()),
        "quarantined_structured_originals_not_imported": quarantined,
        "report_game_id": FALLBACK_GAME,
        "report_imported_team_ids": [LAL],
        "full_required_slice_accepted": False,
    }
    (output / "validation.json").write_text(json.dumps(validation, indent=2, sort_keys=True) + "\n")
    return work, output, validation, len(report_rows)


def _assert_record(result, expected):
    assert result["sections"]["summary"][0]["games"] == len(expected)
    assert {int(row["game_id"]) for row in result["sections"]["game_log"]} == set(expected.game_id)
    row = result["sections"]["summary"][0]
    assert (row["wins"], row["losses"]) == (
        int(expected.wl.eq("W").sum()),
        int(expected.wl.eq("L").sum()),
    )
    assert row["pts_avg"] == pytest.approx(expected.pts.mean(), abs=0.001)
    return row


@pytest.mark.parametrize(
    "minutes,comment,summary,state",
    [
        ("01:00", "", False, "played"),
        ("00:00", "DNP - Coach", False, "did_not_play"),
        ("", "DND - Injury/Illness", False, "did_not_play"),
        ("", "NWT - League Suspension", False, "did_not_play"),
        ("", "", True, "did_not_play"),
    ],
)
def test_original_oracle_requires_explicit_clock_or_state(minutes, comment, summary, state):
    player = dict(personId=7, statistics=dict(minutes=minutes), comment=comment)
    traditional = dict(
        homeTeam=dict(teamId=1, players=[player]), awayTeam=dict(teamId=2, players=[])
    )
    envelope = dict(
        homeTeam=dict(teamId=1, inactives=[dict(personId=7)] if summary else []),
        awayTeam=dict(teamId=2, inactives=[]),
    )
    assert _original_fact(traditional, envelope, player_id=7, team_id=1)["state"] == state


@pytest.mark.parametrize(
    "minutes,comment,listed", [("00:00", "", False), ("01:00", "DNP", False), ("01:00", "", True)]
)
def test_original_oracle_rejects_unknown_or_conflicting_facts(minutes, comment, listed):
    player = dict(personId=7, statistics=dict(minutes=minutes), comment=comment)
    traditional = dict(
        homeTeam=dict(teamId=1, players=[player]), awayTeam=dict(teamId=2, players=[])
    )
    summary = dict(
        homeTeam=dict(teamId=1, inactives=[dict(personId=7)] if listed else []),
        awayTeam=dict(teamId=2, inactives=[]),
    )
    with pytest.raises(AssertionError):
        _original_fact(traditional, summary, player_id=7, team_id=1)


@pytest.mark.parametrize("case", ["omitted", "wrong_side", "duplicate"])
def test_original_oracle_never_fills_identity_or_membership_gaps(case):
    player = dict(personId=7, statistics=dict(minutes="01:00"), comment="")
    traditional = dict(homeTeam=dict(teamId=1, players=[]), awayTeam=dict(teamId=2, players=[]))
    summary = dict(homeTeam=dict(teamId=1, inactives=[]), awayTeam=dict(teamId=2, inactives=[]))
    if case == "wrong_side":
        traditional["awayTeam"]["players"] = [player]
    elif case == "duplicate":
        traditional["homeTeam"]["players"] = [player, player]
    with pytest.raises(AssertionError):
        _original_fact(traditional, summary, player_id=7, team_id=1)
