"""Real source repairs and versioned projections do not erase blocking evidence."""

import copy
import csv
import io
import json
import zipfile
from datetime import UTC, datetime
from fractions import Fraction

import pandas as pd
import pytest

from tools.period_event_evidence import clock_facts, period_facts, rotation_clock_facts
from tools.readiness_refresh import SourceCache, git_blob, observe_period_batch, period_clock_proof
from tools.stage_current_season import (
    PARTIAL,
    _whole_original,
    originals,
    project_season_basis,
    refine_period_clocks,
    repair_partial_context_margins,
    stage,
)


def facts_for(gid):
    bodies, _ = originals()
    whole = _whole_original(gid)
    box = json.loads(whole)["boxScoreTraditional"]
    raw = bodies[f"playbyplayv3-{gid}.json"]
    facts = period_facts(
        raw,
        game_id=gid,
        final_teams={
            box[s]["teamId"]: box[s]["statistics"]["points"] for s in ["homeTeam", "awayTeam"]
        },
    )
    return raw, whole, facts


def rotation_sources():
    from pathlib import Path

    proof = (
        Path(__file__).resolve().parents[1]
        / "working/nba-tools-completion-program/source-evidence"
        / "w9-current-281-20261129/period-0302-20261201"
    )
    evidence = json.loads((proof / "qualification.json").read_bytes())
    with zipfile.ZipFile(proof / evidence["archive"]["path"]) as archive:
        bodies = {
            name: archive.read(f"{name}.json")
            for name in (
                "gamerotation",
                "boxscoretraditionalv3",
                "boxscoresummaryv3",
                "playbyplayv3",
            )
        }
    return bodies, evidence


def test_rotation_proves_elapsed_clocks_without_reassigning_an_event():
    bodies, evidence = rotation_sources()
    result = rotation_clock_facts(
        bodies["gamerotation"], bodies["boxscoretraditionalv3"], bodies["boxscoresummaryv3"]
    )
    assert json.loads(json.dumps(result)) == evidence["scorer_clock_proof"]
    assert result["canonical_period_rows_accepted"] == 0
    assert (
        sum(
            len(players)
            for sides in result["period_deciseconds"].values()
            for players in sides.values()
        )
        == 76
    )
    assert all(
        sum(players.values()) == 36_000
        for sides in result["period_deciseconds"].values()
        for players in sides.values()
    )
    game = json.loads(bodies["boxscoretraditionalv3"])["boxScoreTraditional"]
    scores = {
        game[side]["teamId"]: game[side]["statistics"]["points"]
        for side in ("homeTeam", "awayTeam")
    }
    events = period_facts(bodies["playbyplayv3"], game_id=game["gameId"], final_teams=scores)
    with pytest.raises(ValueError, match="Event actor absent from lineup"):
        clock_facts(
            bodies["playbyplayv3"],
            bodies["boxscoretraditionalv3"],
            period_report=events,
            only_periods={2},
        )


@pytest.mark.parametrize(
    "game_id,pbp_revision,error",
    [
        ("0022600302", "a", None),
        ("0022600303", "a", "does not match the requested archive game"),
        ("0022600302", "b", "no binding to the selected revision"),
    ],
)
def test_archive_clock_proof_binds_requested_game_and_originals(
    tmp_path, game_id, pbp_revision, error
):
    bodies, evidence = rotation_sources()
    cache = SourceCache(tmp_path)
    revision = "a" * 40
    inventory = {"revision": revision, "entries": {}}
    for endpoint, raw in bodies.items():
        path = f"nba_stats/json/{endpoint}/2027/{game_id}.json"
        blob = git_blob(raw)
        cache.import_mirror(
            raw,
            path=path,
            blob=blob,
            revision=pbp_revision * 40 if endpoint == "playbyplayv3" else revision,
            provenance={},
        )
        inventory["entries"][endpoint] = [{"path": path, "sha": blob, "size": len(raw)}]
    if error:
        with pytest.raises(ValueError, match=error):
            period_clock_proof(cache, inventory, game_id)
    else:
        result = period_clock_proof(cache, inventory, game_id)
        assert result.pop("mirror_revision") == revision
        assert result.pop("production_writes") == 0
        assert json.loads(json.dumps(result)) == evidence["scorer_clock_proof"]
        observed = observe_period_batch(cache, inventory, [game_id])
        game = observed["games"][game_id]
        assert observed["canonical_period_rows_accepted"] == observed["production_writes"] == 0
        assert game["event_scores_match_summary"] is True
        assert game["whole_player_count_cells"] == 364
        assert game["whole_count_conflicts"] == []
        assert game["source_clock_agreement_periods"] == [1, 3, 4]
        assert "Event actor absent from lineup" in game["event_clock_errors"][2]
        assert game["native_advanced_period_source"] is False


@pytest.mark.parametrize(
    "failure,message",
    [
        ("game", "Rotation request differs"),
        ("interval", "does not track five"),
        ("box_clock", "whole-game player clocks disagree"),
        ("summary_side", "Rotation team scope differs"),
        ("duplicate_player", "Rotation player appears on both sides"),
    ],
)
def test_rotation_rejects_unreconciled_source_scope(failure, message):
    bodies, _ = rotation_sources()
    rotation, whole, summary = (
        json.loads(bodies[name])
        for name in ("gamerotation", "boxscoretraditionalv3", "boxscoresummaryv3")
    )
    if failure == "game":
        rotation["parameters"]["GameID"] = "0022600001"
    elif failure == "interval":
        table = rotation["resultSets"][0]
        table["rowSet"][0][table["headers"].index("OUT_TIME_REAL")] -= 1
    elif failure == "box_clock":
        whole["boxScoreTraditional"]["homeTeam"]["players"][0]["statistics"]["minutes"] = "01:00"
    elif failure == "summary_side":
        summary["boxScoreSummary"]["homeTeam"]["teamId"] = 1610612747
    else:
        home, away = (
            whole["boxScoreTraditional"][side]["players"][0] for side in ("homeTeam", "awayTeam")
        )
        original = away["personId"]
        away["personId"] = home["personId"]
        table = next(item for item in rotation["resultSets"] if item["name"] == "AwayTeam")
        player_column = table["headers"].index("PERSON_ID")
        for row in table["rowSet"]:
            if row[player_column] == original:
                row[player_column] = away["personId"]
    with pytest.raises(ValueError, match=message):
        rotation_clock_facts(*(json.dumps(body).encode() for body in (rotation, whole, summary)))


def test111_metadata_resolves_from_all_events_without_removing_duplicate():
    raw, _, facts = facts_for("0022600111")
    assert facts["period_count"] == 4
    assert facts["events"] == 527 and facts["repeated_terminal_markers"] == [527]
    assert facts["period_scores"][4] == {1610612756: 29, 1610612744: 30}
    assert len(json.loads(raw)["game"]["actions"]) == 527
    assert not facts["canonical_pbp_accepted"]


@pytest.mark.parametrize("bad", [None, "", "PT00M60.00S", 0, "0:00"])
def test_missing_or_malformed_event_clock_never_becomes_terminal_zero(bad):
    raw, whole, _ = facts_for("0022600111")
    doc = json.loads(raw)
    for row in doc["game"]["actions"][-2:]:
        row["clock"] = bad
    box = json.loads(whole)["boxScoreTraditional"]
    with pytest.raises(ValueError, match="clock"):
        period_facts(
            json.dumps(doc).encode(),
            game_id=box["gameId"],
            final_teams={
                box[s]["teamId"]: box[s]["statistics"]["points"] for s in ["homeTeam", "awayTeam"]
            },
        )


def test_conflicting_terminal_marker_rejected():
    raw, whole, _ = facts_for("0022600111")
    doc = json.loads(raw)
    doc["game"]["actions"][-1]["scoreHome"] = "130"
    box = json.loads(whole)["boxScoreTraditional"]
    with pytest.raises(ValueError):
        period_facts(
            json.dumps(doc).encode(),
            game_id=box["gameId"],
            final_teams={
                box[s]["teamId"]: box[s]["statistics"]["points"] for s in ["homeTeam", "awayTeam"]
            },
        )


def test97_exact_subsecond_clock_vector_and_unchanged_count_rate_cells():
    raw, whole, facts = facts_for("0022600097")
    clocks = clock_facts(raw, whole, period_report=facts)
    assert all(sum(team.values()) == 3600 for period in clocks.values() for team in period.values())
    assert clocks[4][1610612764][203076] == 496.5
    with zipfile.ZipFile(PARTIAL / "collection.zip") as z:
        targets = {
            ep: z.read(f"sources/{ep}_0022600097_q4.json")
            for ep in ["boxscoretraditionalv3", "boxscoreadvancedv3"]
        }
    before = copy.deepcopy(targets)
    derived, ledger = refine_period_clocks(targets, event_raw=raw, whole_raw=whole, start=4, end=4)
    assert targets == before
    assert len(ledger) > 6  # entire clock vector, not selected rounding cells
    for ep, key in [
        ("boxscoretraditionalv3", "boxScoreTraditional"),
        ("boxscoreadvancedv3", "boxScoreAdvanced"),
    ]:
        actual = json.loads(derived[ep])
        old = json.loads(before[ep])
        for side in ["homeTeam", "awayTeam"]:
            for a, b in zip(actual[key][side]["players"], old[key][side]["players"], strict=True):
                a["statistics"]["minutes"] = b["statistics"]["minutes"]
        assert actual == old


def test_invalid_substitution_and_forged_clock_report_fail():
    raw, whole, facts = facts_for("0022600097")
    fake = copy.deepcopy(facts)
    fake["period_count"] = 5
    with pytest.raises(ValueError):
        clock_facts(raw, whole, period_report=fake)
    doc = json.loads(raw)
    row = next(r for r in doc["game"]["actions"] if r["actionType"] == "Substitution")
    row["personId"] = 9999999
    box = json.loads(whole)["boxScoreTraditional"]
    mutated = json.dumps(doc).encode()
    valid = period_facts(
        mutated,
        game_id=box["gameId"],
        final_teams={
            box[s]["teamId"]: box[s]["statistics"]["points"] for s in ["homeTeam", "awayTeam"]
        },
    )
    with pytest.raises(ValueError):
        clock_facts(mutated, whole, period_report=valid)


def test_projection_has_exact_basis_and_preserves_reported_values():
    core = pd.DataFrame(
        [
            dict(game_id=1, player_id=10, pts=10, fga=8, fta=2, minutes=20.5),
            dict(game_id=2, player_id=10, pts=6, fga=4, fta=0, minutes=21.75),
        ]
    )
    reported = pd.DataFrame(
        [dict(player_id=10, games_played=2, ts_pct=0.9, minutes_per_game=20.0, usage_rate=0.3)]
    )
    old = reported.copy(deep=True)
    new, ledger = project_season_basis(core, reported)
    assert new.iloc[0].ts_pct == pytest.approx(16 / (2 * (12 + 0.44 * 2)))
    assert new.iloc[0].minutes_per_game == 21.125
    assert (new.iloc[0].reported_ts_pct, new.iloc[0].reported_minutes_per_game) == (0.9, 20.0)
    assert new.iloc[0].usage_rate == 0.3 and ledger[0]["games"] == 2
    pd.testing.assert_frame_equal(reported, old)
    precise = core.copy()
    precise["minutes"] = ["5.3499999999999996", "5.35"]
    _, exact = project_season_basis(precise, reported)
    assert exact[0]["derived_minutes"] == str(
        (Fraction("5.3499999999999996") + Fraction("5.35")) / 2
    )
    bad = core.copy()
    bad.loc[0, "fta"] = -1
    with pytest.raises(ValueError):
        project_season_basis(bad, reported)
    reported.loc[0, "games_played"] = 3
    with pytest.raises(ValueError):
        project_season_basis(core, reported)


def test_current107_stage_preserves_history_and_exposes_missing_period_data(tmp_path, monkeypatch):
    # This retained107-game population was qualified at the recorded Nov5
    # cutoff. The production/default clock must continue to find newer due IDs.
    import tools.stage_current_season as staging

    class HistoricalClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 5, 6, 59, 31, 715470, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(staging, "datetime", HistoricalClock)
    report = stage(tmp_path / "qualified")
    assert (report["game_count"], report["player_rows"], report["team_rows"]) == (107, 2413, 214)
    assert report["prior88_core_cells_preserved"]
    assert not report["prior92_core_cells_preserved"]
    assert len(report["partial_context_margin_repairs"]) == 14
    assert {x["game_id"] for x in report["partial_context_margin_repairs"]} == {"0022600154"}
    from tools.stage_current_season import RECOVERY

    with zipfile.ZipFile(RECOVERY / "qualification-evidence.zip") as z:
        for dataset in [
            "games",
            "player_game_stats",
            "team_game_stats",
            "player_game_starter_roles",
            "player_game_period_stats",
            "team_game_period_stats",
        ]:
            name = f"data/raw/{dataset}/2026-27_regular_season.csv"
            prior = z.read("stage/" + name)
            current = (tmp_path / "qualified/stage" / name).read_bytes()
            if dataset == "player_game_stats":
                # Preserve all accepted88 original CSV bytes; the four later
                # partial contexts were explicitly unaccepted in the prior receipt.
                old = pd.read_csv(io.BytesIO(prior))
                accepted = old[old.game_id < 22600154]
                assert current.startswith(
                    b"".join(prior.splitlines(keepends=True)[: len(accepted) + 1])
                )
                now = pd.read_csv(io.BytesIO(current)).iloc[: len(old)]
                prior_tokens = list(csv.DictReader(io.StringIO(prior.decode())))
                current_tokens = list(csv.DictReader(io.StringIO(current.decode())))[: len(old)]
                for change in report["partial_context_margin_repairs"]:
                    mask = (old.game_id == int(change["game_id"])) & (
                        old.player_id == change["player_id"]
                    )
                    assert old.loc[mask, "plus_minus"].item() == change["before"]
                    old.loc[mask, "plus_minus"] = change["after"]
                    for row in prior_tokens:
                        if (int(row["game_id"]), int(row["team_id"]), int(row["player_id"])) == (
                            int(change["game_id"]),
                            change["team_id"],
                            change["player_id"],
                        ):
                            row["plus_minus"] = str(change["after"])
                assert current_tokens == prior_tokens
                pd.testing.assert_frame_equal(now, old, check_exact=True)
            else:
                assert current.startswith(prior)
    assert report["new_game_ids"] == [f"0022600{i}" for i in range(158, 173)]
    assert len(report["refined_period_clocks"]) == 2
    assert report["period_evidence"]["0022600111"]["period_count"] == 4
    assert report["exact_due_population"]["missing_due_game_ids"] == []
    pop = report["source_period_population"]
    assert (pop["known_expected_windows"], pop["qualified_windows"]) == (647, 551)
    assert len(pop["missing_known_windows"]) == 96
    assert pop["metadata_unresolved_game_ids"] == ["0022600161"]
    required = [r for r in report["dataset_assessment"]["datasets"] if r["required"]]
    assert len(required) == 16
    assert {r["name"] for r in required if r["validation"]["state"] == "failed"} == {
        "player_game_period_stats",
        "team_game_period_stats",
    }
    assert report["dataset_assessment"]["validation_state"] == "failed"
    assert len(report["reported_source_basis"]["ts_conflicts"]) == 12
    assert len(report["reported_record_checks"]["player_win_loss_conflicts"]) == 0
    assert report["consumer_status"] == "ok"
    assert report["consumer_rows"][0]["minutes"] == 8.275
    assert report["new_game_consumer_rows"][0]["game_id"] == 22600158
    assert (
        not report["reported_usage_independently_accepted"] and not report["full_snapshot_accepted"]
    )
    assert report["production_writes"] == 0
    coherence = report["period_count_coherence"]
    assert (coherence["integer_cell_conflicts"], len(coherence["conflict_game_ids"])) == (86, 19)
    assert "0022600154" not in coherence["conflict_game_ids"]


def test_partial_context_margin_repair_requires_all_qualified_quarters():
    from tools.stage_current_season import RECOVERY, SUFFIX, repair_margin_tokens

    with zipfile.ZipFile(RECOVERY / "qualification-evidence.zip") as z:
        raw_core = z.read(f"stage/data/raw/player_game_stats/{SUFFIX}")
        core = pd.read_csv(io.BytesIO(raw_core))
        periods = pd.read_csv(
            io.BytesIO(z.read(f"stage/data/raw/player_game_period_stats/{SUFFIX}"))
        )
    old = core.copy(deep=True)
    repaired, changes = repair_partial_context_margins(core, periods)
    assert len(changes) == 14
    assert repair_margin_tokens(raw_core, []) == raw_core
    with pytest.raises(ValueError, match="Duplicate margin token"):
        repair_margin_tokens(raw_core, [changes[0], changes[0]])
    with pytest.raises(ValueError, match="differs from the qualified ledger"):
        repair_margin_tokens(raw_core, [{**changes[0], "before": changes[0]["before"] + 1}])
    with pytest.raises(ValueError, match="Only unaccepted154"):
        repair_margin_tokens(raw_core, [{**changes[0], "game_id": "0022600001"}])
    pd.testing.assert_frame_equal(core, old)
    assert repaired.loc[repaired.game_id != 22600154].equals(core.loc[core.game_id != 22600154])
    bad = periods.drop(
        periods[(periods.game_id == 22600154) & (periods.period_value.astype(str) == "4")].index
    )
    with pytest.raises(ValueError, match="Four qualified quarters"):
        repair_partial_context_margins(core, bad)
    bad = periods.copy()
    bad.loc[
        bad[(bad.game_id == 22600154) & (bad.period_family == "quarter")].index[0], "plus_minus"
    ] += 1
    with pytest.raises(ValueError, match="disagree"):
        repair_partial_context_margins(core, bad)


def test_independent_usage_evidence_does_not_hide_credit_semantics():
    from tools.period_event_evidence import usage_event_evidence

    bodies, _ = originals()
    with zipfile.ZipFile(PARTIAL / "collection.zip") as z:
        t = z.read("sources/boxscoretraditionalv3_0022600116_q1.json")
    from tools.stage_current_season import RECOVERY

    with zipfile.ZipFile(RECOVERY / "collection.zip") as z:
        a = z.read("sources/boxscoreadvancedv3_0022600116_q1.json")
    whole = _whole_original("0022600116")
    r = usage_event_evidence(bodies["playbyplayv3-0022600116.json"], whole, t, a)
    assert (r["exact_ratio_matches"], r["unresolved_credit_semantics"]) == (4, 6)
    matched = {
        x["player_id"]: (x["independent_numerator"], x["end_action_denominator"])
        for x in r["cases"]
        if x["matches_reported_rounding"]
    }
    assert matched == {1627884: (2, 19), 1630543: (2, 14), 1629636: (4, 21), 1642394: (2, 5)}
    assert not r["reported_values_rewritten"] and not r["full_independent_NBA_usage_accepted"]
    doc = json.loads(whole)
    cloned = copy.deepcopy(doc["boxScoreTraditional"]["homeTeam"]["players"][7])
    cloned.update(personId=9999999, firstName="Jayden", familyName="Williams", position="")
    doc["boxScoreTraditional"]["homeTeam"]["players"].append(cloned)
    with pytest.raises(ValueError, match="Ambiguous"):
        usage_event_evidence(bodies["playbyplayv3-0022600116.json"], json.dumps(doc).encode(), t, a)
