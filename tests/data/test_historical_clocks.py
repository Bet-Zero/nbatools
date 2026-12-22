"""Independent controlled packets and original-source checks for the clock supplement."""

import hashlib
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from nbatools.data.participation import historical_clocks as clocks
from nbatools.data.player_games import load_player_season
from tools.qualify_historical_clocks import (
    COUNTS,
    capture_hashes,
    capture_path,
    game_clocks,
    inconsistent_games,
    qualify,
)


def test_common_duration_accepts_truncation_but_not_incompatible_teams():
    boxes = []
    for game, totals in [
        ("regulation", [232, 234]),
        ("overtime", [261, 274]),
        ("different games", [316, 269]),
        ("too short", [69, 97]),
        ("extra time", [240, 252]),
    ]:
        for side, total in enumerate(totals):
            for i in range(10):
                boxes.append((game, side, total // 10 + (i < total % 10)))
    rows = pd.DataFrame(boxes, columns=["game_id", "team_id", "minutes"])
    assert inconsistent_games(rows) == {"different games", "too short", "extra time"}
    with pytest.raises(ValueError, match="Unpaired"):
        inconsistent_games(rows.loc[rows.team_id.eq(0)])


def packet():
    info = dict(game_id="0020500347", game_date="2005-12-19")
    game = SimpleNamespace(
        **info,
        is_final=True,
        season="2005-06",
        season_type="Regular Season",
        home_team_id=1,
        away_team_id=2,
        home_team_abbr="AAA",
        away_team_abbr="BBB",
    )
    original = dict(gameId=game.game_id, homeTeamId=1, awayTeamId=2)
    teams, people = [], []
    blank = dict.fromkeys(COUNTS, 0)
    for team_id, role, code in [(1, "home", "AAA"), (2, "away", "BBB")]:
        identity = dict(**info, team_id=team_id, opponent_team_id=3 - team_id, team_abbr=code)
        margin = -10 if team_id == 1 else 10

        def stats(multiplier, points=team_id):
            return dict(
                blank, pts=points * 2 * multiplier, fgm=points * multiplier, fga=points * multiplier
            )

        def source(multiplier, time, line=stats, plus=margin):
            return dict(
                {COUNTS[k]: v for k, v in line(multiplier).items()},
                minutes=time,
                plusMinusPoints=plus,
            )

        group = []
        for i in range(5):
            pid = 10 * team_id + i
            people.append(
                dict(
                    **identity,
                    **stats(1),
                    player_id=pid,
                    player_name=f"Name {pid}",
                    minutes=12,
                    plus_minus=margin,
                )
            )
            group.append(
                dict(
                    personId=pid,
                    firstName="Name",
                    familyName=str(pid),
                    statistics=source(1, "48:00"),
                    comment="",
                )
            )
        teams.append(dict(**identity, **stats(5), is_home=int(role == "home")))
        original[role + "Team"] = dict(
            teamId=team_id, teamTricode=code, statistics=source(5, "240:00"), players=group
        )
    document = dict(
        meta=dict(request=f"http://nba.cloud/games/{game.game_id}/boxscoretraditional?Format=json"),
        boxScoreTraditional=original,
    )
    return document, game, pd.DataFrame(teams), pd.DataFrame(people)


def test_corrections_require_matching_identities_counts_and_valid_seconds():
    document, game, sides, players = packet()
    corrected = game_clocks(document, game, sides, players)
    assert len(corrected) == 10 and all(r["player_seconds"] == 2880 for r in corrected)
    box = document["boxScoreTraditional"]
    first = box["homeTeam"]["players"][0]
    for field, name, value in [
        (box, "gameId", "0020500348"),
        (box["homeTeam"], "teamId", 2),
        (first, "personId", 11),
        (first, "firstName", "Unrelated"),
        (first["statistics"], "points", 4),
        (first["statistics"], "turnovers", 1),
        (first["statistics"], "plusMinusPoints", 1),
        (first["statistics"], "minutes", "47:60"),
        (first["statistics"], "minutes", "48:01"),
        (first["statistics"], "minutes", ""),
        (box["awayTeam"]["statistics"], "minutes", "265:00"),
        (box["awayTeam"]["statistics"], "plusMinusPoints", 12),
    ]:
        original = field[name]
        field[name] = value
        with pytest.raises(ValueError):
            game_clocks(document, game, sides, players)
        field[name] = original
    with pytest.raises(ValueError, match="date"):
        game_clocks(document, game, sides, players.assign(game_date="2005-12-20"))
    with pytest.raises(ValueError, match="team"):
        game_clocks(document, game, sides, players.assign(team_id=2))


def test_clock_conflict_withholds_whole_game_and_only_disputed_participation():
    document, game, sides, players = packet()
    person = document["boxScoreTraditional"]["homeTeam"]["players"][0]
    person["statistics"]["minutes"] = "47:58"
    assert {r["decision"] for r in game_clocks(document, game, sides, players)} == {"verified"}
    person["statistics"]["minutes"] = "47:57"
    withheld = game_clocks(document, game, sides, players)
    assert all(not r["player_seconds"] and not r["team_seconds"] for r in withheld)
    assert {r["decision"] for r in withheld} == {"withheld"}
    person["statistics"]["minutes"] = "48:00"
    person["comment"] = "DNP - Coach's Decision"
    conflict = game_clocks(document, game, sides, players)
    assert [r["player_id"] for r in conflict if r["decision"] == "comment_conflict"] == [10]
    assert all(not r["player_seconds"] for r in conflict)


def test_scope_checks_are_offline_and_fail_closed(tmp_path, monkeypatch):
    assert capture_path("0029600070") == "nba_stats/json/boxscoretraditionalv3/1997/0029600070.json"
    assert capture_path("0040500113") == "nba_stats/json/boxscoretraditionalv3/2006/0040500113.json"
    with pytest.raises(ValueError, match="bounded"):
        capture_path("0029600001")
    with pytest.raises(ValueError, match="predecessor"):
        qualify(tmp_path, "wrong", tmp_path / "stage", tmp_path)
    with pytest.raises(ValueError, match="exactly"):
        capture_hashes(tmp_path)
    for gid in clocks.GAME_IDS:
        (tmp_path / (gid + ".json")).write_text("{}")
    with pytest.raises(ValueError, match="checksums"):
        capture_hashes(tmp_path)
    rows = packet()[-1].assign(
        team_minutes=60, opp_minutes=60, minutes_resolution=1, exact_minutes=float("nan")
    )
    monkeypatch.setattr(clocks, "data_exists", lambda path: False)
    result, note = clocks.apply_historical_clocks(rows, "2005-06", "Regular Season")
    assert result[["minutes", "team_minutes", "opp_minutes"]].isna().all().all()
    assert rows.minutes.eq(12).all() and "unknown" in note
    assert clocks.apply_historical_clocks(rows, "1998-99", "Playoffs")[0] is rows


def test_changed_dependencies_fail_even_with_verified_derived_table(tmp_path, monkeypatch):
    proof = tmp_path / "proof"
    proof.write_text(json.dumps(dict(dependencies={"source": "approved"})))
    monkeypatch.setattr(clocks, "verify", lambda path, expected_sha256: proof)
    monkeypatch.setattr(clocks, "inventory", lambda: {"source": SimpleNamespace(sha256="changed")})
    with pytest.raises(ValueError, match="dependencies"):
        clocks._supplement()


@pytest.mark.needs_data
def test_every_corrected_clock_and_both_conflicts_against_the_original_packets(restored_data):
    proof = restored_data / clocks.PROOF
    if not proof.is_file():
        assert not (restored_data / clocks.TABLE).exists()
        return
    assert hashlib.sha256(proof.read_bytes()).hexdigest() == clocks.PROOF_SHA256
    metadata = json.loads(proof.read_bytes())
    for rel, expected in metadata["dependencies"].items():
        assert hashlib.sha256((restored_data / rel).read_bytes()).hexdigest() == expected
    corrected = unknown = disputed = side_conflicts = 0
    for season, kind in clocks.SCOPES:
        base = load_player_season(season, kind).rows
        snapshot = base.copy()
        applied, note = clocks.apply_historical_clocks(base, season, kind)
        pd.testing.assert_frame_equal(snapshot, base)
        pd.testing.assert_frame_equal(
            base[["pts", "tov", "plus_minus", "reported_minutes"]],
            applied[["pts", "tov", "plus_minus", "reported_minutes"]],
        )
        assert note
        sample = applied[applied.game_id.isin(clocks.GAME_IDS)]
        for gid, rows in sample.groupby("game_id"):
            if gid in {"0020400396", "0029600070"}:
                assert (
                    rows[["minutes", "exact_minutes", "team_minutes", "opp_minutes"]]
                    .isna()
                    .all()
                    .all()
                )
                unknown += len(rows)
                disputed += rows.participation.eq("unknown").sum()
                side_conflicts += rows.side_disputed.sum()
                assert rows.loc[rows.participation.eq("unknown"), "player_id"].tolist() == [
                    922 if gid == "0020400396" else 36
                ]
                continue
            packet = json.loads((restored_data / clocks.SOURCES / (gid + ".json")).read_bytes())
            raw = packet["boxScoreTraditional"]
            assert raw["gameId"] == gid
            for key in ("homeTeam", "awayTeam"):
                team = raw[key]
                side = rows[rows.team_id.eq(team["teamId"])].set_index("player_id")
                participants = [p for p in team["players"] if p["statistics"]["minutes"]]
                assert len(side) == len(participants)
                duration, remainder = map(int, team["statistics"]["minutes"].split(":"))
                total = 0
                for player in participants:
                    line = side.loc[player["personId"]]
                    minutes, seconds = map(int, player["statistics"]["minutes"].split(":"))
                    total += minutes * 60 + seconds
                    assert (
                        line.minutes == line.exact_minutes == pytest.approx(minutes + seconds / 60)
                    )
                    assert (
                        line.team_minutes
                        == line.opp_minutes
                        == pytest.approx(duration + remainder / 60)
                    )
                    assert line.participation == "played"
                    if line.reported_minutes == 0:
                        assert gid == "0020600111" and (minutes, seconds) == (0, 59)
                    corrected += 1
                assert abs(total - duration * 60 - remainder) <= 2
    assert (corrected, unknown, disputed, side_conflicts) == (800, 43, 2, 1)
