"""Failure and recovery checks for the read-only daily lane."""

from datetime import date, timedelta

import pandas as pd
import pytest

from tests.data.test_official_schedule import normalized, specimen
from tools.daily_data_trial import (
    ADDITIVE,
    CONFIRMED_TURNOVERS,
    PLAYER,
    SIDE,
    check_slate,
    reconcile_boxes,
)


def test_partial_slate_and_lost_game_hold_until_complete():
    schedule = normalized()
    # Use one pending game with known teams and leave later fixtures out of the window.
    final = schedule.loc[schedule.status.eq("Final")].iloc[:1]
    pending = schedule.loc[schedule.status.eq("Scheduled") & schedule.team_a_id.notna()].iloc[:1]
    day = date.fromisoformat(pending.game_date.item()) + timedelta(days=1)
    partial = pd.concat([final, pending], ignore_index=True)
    observed = {"games_due": {"missing_due_game_ids": []}, "missing_team_or_player_sides": []}
    with pytest.raises(ValueError, match=str(pending.game_id.item())):
        check_slate(partial, partial, observed, day)
    with pytest.raises(ValueError, match="lost"):
        check_slate(final, partial, observed, day)
    recovered = partial.copy()
    pos = recovered.index[-1]
    recovered.loc[pos, ["status", "source_game_status", "home_score", "away_score"]] = [
        "Final",
        3,
        115,
        108,
    ]
    assert check_slate(recovered, partial, observed, day) == pending.game_date.item()
    day_off = day + timedelta(days=1)
    assert check_slate(recovered, recovered, observed, day_off) == pending.game_date.item()


def protected_boxes():
    stats = dict.fromkeys(ADDITIVE, 0)
    team, player, prior_team, prior_player = [], [], [], []
    for (game, team_id, person), (archive, confirmed) in CONFIRMED_TURNOVERS.items():
        box = dict(stats, GAME_ID=game, TEAM_ID=team_id, TOV=confirmed, MIN=240)
        line = dict(box, PLAYER_ID=person, MIN=30)
        team.append(box)
        player.append(dict(line, TOV=archive))
        prior_team.append(box)
        prior_player.append(line)
    team, player = pd.DataFrame(team), pd.DataFrame(player)
    prior_team = pd.DataFrame(prior_team).set_index(SIDE).rename(columns=str.lower)
    prior_player = pd.DataFrame(prior_player).set_index(PLAYER).rename(columns=str.lower)
    prior_team["minutes"] = prior_team["min"]
    prior_player["minutes"] = prior_player["min"]
    return team, player, prior_team, prior_player


@pytest.mark.parametrize(
    "damage", ["duplicate", "missing_side", "new_revision", "extra_person", None]
)
def test_box_score_failures_and_confirmed_correction(tmp_path, damage):
    team, player, prior_team, prior_player = protected_boxes()
    report = {}
    if damage == "duplicate":
        player = pd.concat([player, player.iloc[:1]], ignore_index=True)
        error = "Duplicate player"
    elif damage == "extra_person":
        extra = player.iloc[:1].assign(TOV=0, PLAYER_ID=9999999, MIN=99)
        player = pd.concat([player, extra], ignore_index=True)
        error = "Changed published player identities"
    elif damage == "missing_side":
        team = team.iloc[1:]
        error = "sides differ"
    elif damage == "new_revision":
        player.loc[0, "TOV"] = 4
        error = "New revision conflicts"
    if damage:
        with pytest.raises(ValueError, match=error):
            reconcile_boxes(team, player, prior_team, prior_player, "a" * 40, tmp_path, report)
        if damage == "new_revision":
            assert report["source_reconciliations"][0]["kept"] == 3
            assert report["source_reconciliations"][0]["archive"] == 4
    else:
        _, retained = reconcile_boxes(
            team, player, prior_team, prior_player, "a" * 40, tmp_path, report
        )
        assert retained.TOV.tolist() == [3, 2]
        assert player.TOV.tolist() == [2, 1]
        assert report["changed_prior_player_rows"] == []


def test_replay_retained_core_through_all_daily_builders(tmp_path):
    """Build in isolation from exact archived NBA inputs with no remote reads."""
    import json
    from hashlib import sha256
    from pathlib import Path
    from zipfile import ZipFile

    from tools.daily_data_trial import build_candidate

    root = Path(__file__).resolve().parents[2]
    archive = root / "data/reference/sources/w9-current-281-20261129/current-core-286-originals.zip"
    assert sha256(archive.read_bytes()).hexdigest() == (
        "030dcd0fdc4658910c8656c0811d74db51edd02e92dc46ac8d5e863bacf8e428"
    )
    with ZipFile(archive) as captured:

        def rows(name):
            table = json.loads(captured.read(name))["resultSets"][0]
            return pd.DataFrame(table["rowSet"], columns=table["headers"])

        schedule = captured.read("scheduleleaguev2.json")
        team = rows("leaguegamefinder.json")
        players = rows("playergamelogs.json")
    assert len(team) == 572 and len(players) == 6373
    assert team.PTS.sum() == players.PTS.sum() == 64593
    stage = tmp_path / "snapshot"
    stage.mkdir()
    build_candidate(tmp_path, stage, schedule, team, players)
    assert not (tmp_path / "pipeline/data").is_symlink()

    def processed(name):
        return pd.read_csv(stage / "processed" / name / "2026-27_regular_season.csv")

    assert len(processed("game_features")) == 286
    assert len(processed("team_game_features")) == 572
    assert len(processed("player_game_features")) == 6373
    summary = processed("league_season_stats")
    assert summary.games.item() == 286
    assert summary.avg_pts.item() == pytest.approx(64593 / 572)
    assert summary.avg_fg3_pct.item() == pytest.approx(team.FG3M.sum() / team.FG3A.sum())


def test_protected_turnovers_match_official_gamebooks():
    import hashlib
    import io
    import json
    import zipfile
    from pathlib import Path

    from pypdf import PdfReader

    source = Path(__file__).resolve().parents[2] / "data/reference/sources/w9-refresh-327"
    evidence = json.loads((source / "player-turnover-corrections.json").read_bytes())
    archive = source / evidence["original_zip"]
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == evidence["original_sha256"]
    names = {1629660: "Ty Jerome", 1642383: "Walter Clayton Jr."}
    expected = {}
    with zipfile.ZipFile(archive) as files:
        for correction in evidence["player_turnovers"]:
            pdf = files.read(correction["pdf_member"])
            assert hashlib.sha256(pdf).hexdigest() == correction["pdf_sha256"]
            lines = (
                PdfReader(io.BytesIO(pdf))
                .pages[0]
                .extract_text(extraction_mode="layout")
                .splitlines()
            )
            header = next(line.split() for line in lines if "FGA" in line and "PTS" in line)
            player = correction["player_id"]
            (row,) = [line.split() for line in lines if names[player] in line]
            turnovers = int(row[header.index("TO") - len(header)])
            assert turnovers == correction["new"]
            expected[correction["game_id"], correction["team_id"], player] = (
                correction["old"],
                turnovers,
            )
    assert CONFIRMED_TURNOVERS == expected


def test_daily_scope_allows_only_existing_columns_and_core(tmp_path):
    from tools.daily_data_trial import DAILY_DATASETS, require_daily_schema

    (tmp_path / "schedule.csv").write_bytes(b"game_id,status\n1,Final\n")
    expected = {"schedule.csv": b"game_id,status"}
    require_daily_schema(DAILY_DATASETS, expected, tmp_path)
    for names in (
        DAILY_DATASETS - {"schedule"},
        DAILY_DATASETS | {"rosters"},
        (*DAILY_DATASETS, "games"),
    ):
        with pytest.raises(ValueError, match="approved current core"):
            require_daily_schema(names, expected, tmp_path)
    (tmp_path / "schedule.csv").write_bytes(b"game_id,status,source\n1,Final,other\n")
    with pytest.raises(ValueError, match="schema changed"):
        require_daily_schema(DAILY_DATASETS, expected, tmp_path)


def test_previous_day_postponement_cannot_silently_remove_a_due_game():
    schedule = normalized()
    final = schedule.loc[schedule.status.eq("Final")].iloc[:1]
    pending = schedule.loc[schedule.status.eq("Scheduled") & schedule.team_a_id.notna()].iloc[:1]
    day = date.fromisoformat(pending.game_date.item()) + timedelta(days=1)
    prior = pd.concat([final, pending], ignore_index=True)
    shifted = prior.copy()
    shifted.loc[1, "game_date"] = str(day + timedelta(days=1))
    shifted.loc[1, "game_datetime"] = (
        pd.Timestamp(shifted.at[1, "game_datetime"]) + pd.Timedelta(days=2)
    ).isoformat()
    observed = {"games_due": {"missing_due_game_ids": []}, "missing_team_or_player_sides": []}
    with pytest.raises(ValueError, match="moved out"):
        check_slate(shifted, prior, observed, day)


def test_verified_replacement_keeps_identical_participants_and_records_both_official_tips():
    from nbatools.operations.daily_evidence import source_fingerprint

    document = specimen()
    before = normalized(document)
    fixture = document["leagueSchedule"]["gameDates"][1]
    fixture["gameDate"] = "11/02/2026 00:00:00"
    fixture["games"][0].update(
        gameCode="20261102/PORUTA",
        gameDateEst="2026-11-02T00:00:00Z",
        gameDateTimeEst="2026-11-02T15:00:00Z",
        gameDateTimeUTC="2026-11-02T20:00:00Z",
    )
    after = normalized(document)
    day = date(2026, 11, 1)
    prior = dict(
        source_schedule_sha256=before.schedule_source_sha256.iloc[0],
        source_as_of="2026-10-31T09:00:00+00:00",
    )
    proof = dict(
        sha256=after.schedule_source_sha256.iloc[0],
        source_as_of="2026-11-01T08:00:00+00:00",
        checked_at="2026-11-01T14:10:00+00:00",
    )
    observed = dict(
        games_due=dict(missing_due_game_ids=[]),
        missing_team_or_player_sides=[],
        sources=dict(schedule=proof),
    )
    report = {}
    through = check_slate(after, before, observed, day, prior=prior, report=report)
    assert through == before.loc[before.status.eq("Final"), "game_date"].max()
    assert report["rescheduled_games"] == [
        dict(
            game_id="0022600147",
            home_team_id=1610612762,
            away_team_id=1610612757,
            prior_tip="2026-10-31T19:00:00+00:00",
            replacement_tip="2026-11-02T20:00:00+00:00",
        )
    ]
    assert source_fingerprint(observed) != source_fingerprint({**observed, **report})
    for field, wrong in (
        ("source_game_status_text", "TBD"),
        ("source_game_status_text", "4:00 pm ET"),
        ("source_home_team_id", 1610612737),
        ("source_is_neutral", 1),
        ("game_id", 22600333),
        ("home_score", 1),
        ("team_a_id", pd.NA),
    ):
        broken = after.copy()
        broken.loc[broken.game_id.eq(22600147), field] = wrong
        with pytest.raises(ValueError):
            check_slate(broken, before, observed, day, prior=prior, report={})
    for stale in (
        dict(prior, source_as_of=proof["source_as_of"]),
        dict(prior, source_schedule_sha256=proof["sha256"]),
    ):
        with pytest.raises(ValueError):
            check_slate(after, before, observed, day, prior=stale, report={})


@pytest.mark.parametrize(
    "damage",
    [
        None,
        "overtime",
        "nan",
        "infinity",
        "negative",
        "offset_minutes",
        "different_sides",
        "team_minutes",
        "rebounds",
        "threes",
        "attempts",
        "twos",
    ],
)
def test_new_box_minutes_and_offsetting_counts(damage):
    from tools.daily_data_trial import validate_reconciled_lines

    minutes = 53 if damage == "overtime" else 48
    sides = [
        dict(dict.fromkeys(ADDITIVE, 0), GAME_ID="0022601216", TEAM_ID=i, MIN=5 * minutes)
        for i in (1, 2)
    ]
    rows = [
        dict(side, PLAYER_ID=k + 10 * side["TEAM_ID"], MIN=float(minutes))
        for side in sides
        for k in range(5)
    ]
    if damage in {"nan", "infinity", "negative"}:
        rows[0]["MIN"] = -1 if damage == "negative" else float(damage)
    elif damage == "offset_minutes":
        rows[0]["MIN"], rows[1]["MIN"] = 49, 47
    elif damage == "different_sides":
        sides[0]["MIN"] = 265
        for row in rows[:5]:
            row["MIN"] = 53
    elif damage == "team_minutes":
        sides[1]["MIN"] = 244
    elif damage == "rebounds":
        rows[0].update(OREB=3, DREB=6, REB=10)
    elif damage == "threes":
        rows[0].update(FG3M=1, FG3A=1, FGA=1, PTS=1)
    elif damage == "attempts":
        rows[0].update(FG3A=1, FGA=0)
    elif damage == "twos":
        rows[0].update(FGM=1, FGA=1, FG3A=1, PTS=2)
    team = pd.DataFrame(sides).set_index(SIDE)
    player = pd.DataFrame(rows).set_index(PLAYER)
    if damage in (None, "overtime"):
        validate_reconciled_lines(team, player, team.iloc[:0])
    else:
        with pytest.raises(ValueError, match="minutes|rebound"):
            validate_reconciled_lines(team, player, team.iloc[:0])


def test_matching_short_clocks_identify_only_the_incomplete_game():
    from tools.daily_data_trial import validate_reconciled_lines

    sides = [
        dict(dict.fromkeys(ADDITIVE, 0), GAME_ID=game, TEAM_ID=team, MIN=240)
        for game in ("0022600431", "0022600432")
        for team in (1, 2)
    ]
    # The same missing 16 seconds of elapsed time on both sides still fails.
    lines = [
        dict(
            side,
            PLAYER_ID=10 * side["TEAM_ID"] + n,
            MIN=48 if side["GAME_ID"] == "0022600431" else 48 - 16 / 60,
        )
        for side in sides
        for n in range(5)
    ]
    team = pd.DataFrame(sides).set_index(SIDE)
    player = pd.DataFrame(lines).set_index(PLAYER)
    with pytest.raises(ValueError, match="minutes.*0022600432") as caught:
        validate_reconciled_lines(team, player, team.iloc[:0])
    assert "0022600431" not in str(caught.value)
    player.loc["0022600432", "MIN"] = 48
    validate_reconciled_lines(team, player, team.iloc[:0])


@pytest.mark.parametrize("counts_revised", [False, True])
@pytest.mark.parametrize("percentage", [0.615, 0.5, None, True])
def test_reconciled_shooting_needs_matching_exact_percentage(tmp_path, percentage, counts_revised):
    import json

    team, player, prior_team, prior_player = protected_boxes()
    game = "0022600432"
    sides = [dict(dict.fromkeys(ADDITIVE, 0), GAME_ID=game, TEAM_ID=k, MIN=240) for k in (1, 2)]
    lines = [
        dict(side, PLAYER_ID=side["TEAM_ID"] * 10 + n, MIN=48) for side in sides for n in range(5)
    ]
    sides[0].update(PTS=19, FGM=8, FGA=13, FG3M=1, FG3A=4, FTM=2, FTA=2)
    lines[0].update(PTS=10, FGM=5, FGA=10, FG3A=3, FG_PCT=0.5, FG3_PCT=0.0, FT_PCT=None)

    if counts_revised:
        # The provider revised every count but left all three old percentages.
        lines[0].update({field: sides[0][field] for field in ADDITIVE})
        for row in lines[1:]:
            row.update(FG_PCT=0.0, FG3_PCT=0.0, FT_PCT=0.0)
        player = player.assign(FG_PCT=0.0, FG3_PCT=0.0, FT_PCT=0.0)

    def capture(path, destination, revision, **options):
        stats = [{name: 0 for name in ADDITIVE.values()} for _ in range(5)]
        stats[0].update({name: sides[0][key] for key, name in ADDITIVE.items()})
        stats[0].update(
            fieldGoalsPercentage=percentage, threePointersPercentage=0.25, freeThrowsPercentage=1.0
        )
        players = [
            dict(personId=10 + n, statistics=dict(row, minutes="48:00"))
            for n, row in enumerate(stats)
        ]
        home = dict(teamId=1, statistics=stats[0], players=players)
        box = dict(gameId=game, homeTeam=home, awayTeam=dict(teamId=2))
        destination.write_text(json.dumps(dict(boxScoreTraditional=box)))
        return dict(sha256="b" * 64)

    report = {}
    args = (
        pd.concat([team, pd.DataFrame(sides)]),
        pd.concat([player, pd.DataFrame(lines)]),
        prior_team,
        prior_player,
        "a" * 40,
        tmp_path,
        report,
    )
    if percentage != 0.615:
        with pytest.raises(ValueError, match="FG_PCT"):
            reconcile_boxes(*args, capture=capture, check_rates=counts_revised)
        return
    _, result = reconcile_boxes(*args, capture=capture, check_rates=counts_revised)
    fields = ["FG_PCT", "FG3_PCT", "FT_PCT"]
    assert result.loc[result.PLAYER_ID.eq(10), fields].values.tolist() == [[0.615, 0.25, 1.0]]
    changes = {r["field"]: r for r in report["source_reconciliations"] if r.get("source")}
    assert changes.keys() >= set(fields)
    assert changes["FG_PCT"]["archive"] == 0.5
    assert changes["FT_PCT"]["archive"] is None
    json.dumps(report, allow_nan=False)
