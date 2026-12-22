"""Check original court evidence independently of the normalizers, including gaps."""

from __future__ import annotations

import csv
import json
import re

import pandas as pd
import pytest

from nbatools.data.court_evidence import (
    clutch_counts,
    matched_stints,
    validate_events,
    validate_units,
)
from nbatools.data.optional import clutch, lineups, on_off

SCOPE = ("2025-26", "Regular Season")
SUFFIX = "2025-26_regular_season"
GAME = "0022500003"
CLE, NYK = 1610612739, 1610612752


def test_clutch_uses_before_action_margin_and_distinguishes_uncredited_turnovers():
    # The first 3 brings the game within five at 5:00. A miss at six does not count.
    plays = pd.DataFrame(
        [
            (1, 301, 90, 98, "period", 0),
            (2, 300, 93, 98, "3pt", 7),
            (3, 299, 93, 98, "turnover", 7),
            (4, 293, 93, 98, "turnover", 0),
            (5, 290, 93, 99, "freethrow", 8),
            (6, 288, 93, 99, "2pt", 7),
        ],
        columns=[
            "action_number",
            "clock_seconds_remaining",
            "score_home",
            "score_away",
            "action_type",
            "player_id",
        ],
    ).assign(game_id=GAME, period=4, team_id=NYK)
    row = clutch_counts(plays, by_player=False).iloc[0]
    assert (row.pts, row.fga, row.fgm, row.fg3m, row.fta, row.tov) == (1, 0, 0, 0, 1, 1)
    assert row.clutch_events == 3
    assert clutch_counts(plays, by_player=True).clutch_events.sum() == 2
    assert clutch_counts(plays.assign(period=3), by_player=False).empty
    with pytest.raises(ValueError, match="Score change"):
        clutch_counts(plays.assign(action_type="turnover"), by_player=True)


def test_invalid_or_unbounded_scope_cannot_hit_sources():
    with pytest.raises(ValueError, match="explicit"):
        on_off(*SCOPE)
    with pytest.raises(ValueError, match="season"):
        lineups("../", "Playoffs")
    games = pd.DataFrame([dict(game_id=GAME, team_id=CLE, season=None, season_type=SCOPE[1])])
    with pytest.raises(ValueError, match="Missing game"):
        clutch(games)


def boxes(root, kind, *ids):
    frame = pd.read_csv(root / f"raw/{kind}/{SUFFIX}.csv", dtype={"game_id": str})
    return frame[frame.game_id.isin(ids or (GAME,))].copy()


@pytest.mark.needs_data
def test_bounded_game_readers(restored_data):
    teams = boxes(restored_data, "team_game_stats")
    players = boxes(restored_data, "player_game_stats")
    directory = restored_data / f"raw/court_sources/{SUFFIX}"
    if not directory.exists():
        for query in (
            lambda: clutch(teams),
            lambda: on_off(*SCOPE, [GAME]),
            lambda: lineups(*SCOPE),
        ):
            with pytest.raises(ValueError, match="No qualified court evidence"):
                query()
        return

    # Directly enumerate the CDN game clock, pre-action score and credited shots.
    with (directory / f"{GAME}-cdn.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    actions = []
    rows.sort(key=lambda x: int(x["orderNumber"]))
    for prior, event in zip(rows[:-1], rows[1:], strict=True):
        minutes, seconds = re.fullmatch(r"PT(\d+)M([\d.]+)S", event["clock"]).groups()
        margin = abs(int(prior["scoreHome"]) - int(prior["scoreAway"]))
        if int(event["period"]) >= 4 and int(minutes) * 60 + float(seconds) <= 300 and margin <= 5:
            actions.append((int(event["actionNumber"]), event["actionType"], event["shotResult"]))
    assert len(rows) == 605 and actions == [
        (667, "2pt", "Missed"),
        (668, "rebound", ""),
        (669, "3pt", "Missed"),
        (670, "rebound", ""),
        (671, "3pt", "Made"),
    ]
    results = clutch(teams).set_index("team_id")
    assert results.loc[CLE, ["pts", "fgm", "fga", "fg3a", "tov"]].tolist() == [0, 0, 1, 1, 0]
    assert results.loc[NYK, ["pts", "fgm", "fga", "fg3a", "tov"]].tolist() == [3, 1, 2, 1, 0]
    assert clutch(players).set_index("player_id").pts.to_dict() == {
        1628384: 3,
        1630596: 0,
        1628969: 0,
        1628973: 0,
    }
    assert clutch(players[players.player_id.eq(1628378)]).empty  # Mitchell played 36 minutes.
    with pytest.raises(ValueError, match="Unmatched"):
        clutch(players.iloc[:1].assign(player_id=999))
    with pytest.raises(ValueError, match="Missing trusted"):
        clutch(pd.concat([teams, teams.assign(game_id="0022500004")]))
    events = boxes(restored_data, "play_by_play_events")
    with pytest.raises(ValueError):
        validate_events(events.assign(pbp_source_trusted=0), teams, players)
    with pytest.raises(ValueError, match="credits"):
        validate_events(events, teams, players.assign(tov=0))

    # Sum original deciseconds and stint differentials, compare to the reader.
    source = json.loads((directory / f"{GAME}-rotation.json").read_bytes())
    home = next(s for s in source["resultSets"] if s["name"] == "HomeTeam")
    stints = [row for row in home["rowSet"] if row[4] == 1628973]
    seconds = sum(row[8] - row[7] for row in stints) / 10
    differential = sum(row[10] for row in stints)
    assert (seconds, differential) == (2063.1, 6)
    rotation = on_off(*SCOPE, [GAME])
    assert len(rotation) == 2 * len(players) == 42
    brunson = rotation[rotation.player_id.eq(1628973)].set_index("presence_state")
    assert brunson.minutes.to_dict() == pytest.approx({"on": 34.385, "off": 13.615})
    assert brunson.plus_minus.to_dict() == {"on": 6, "off": 2}
    with pytest.raises(ValueError, match="Missing rotation evidence"):
        on_off(*SCOPE, [GAME, "0022500004"])
    home["rowSet"][0][10] += 1
    with pytest.raises(ValueError, match="disagree"):
        matched_stints(source, teams, players)
    home["rowSet"].pop()
    with pytest.raises(ValueError, match="five players"):
        matched_stints(source, teams, players)

    # Compare all unit identities and rates against the retained original response.
    source = json.loads((directory / "lineups.json").read_bytes())
    raw = source["resultSets"][0]["rowSet"]
    units = lineups(*SCOPE)
    assert len(units) == len(raw) == 2594 and units.team_id.nunique() == 30
    assert set(units.unit_size) == {5} and set(units.minute_minimum) == {10}
    columns = [
        "lineup_id",
        "team_id",
        "minutes",
        "off_rating",
        "def_rating",
        "net_rating",
        "pace",
        "ts_pct",
    ]
    assert set(units[columns].itertuples(index=False, name=None)) == {
        (r[0], r[2], *r[4:10]) for r in raw
    }
    players = pd.read_csv(
        restored_data / f"raw/player_game_stats/{SUFFIX}.csv", usecols=["team_id", "player_id"]
    )
    with pytest.raises(ValueError, match="Duplicate"):
        validate_units(pd.concat([units, units.iloc[:1]]), players)
    with pytest.raises(ValueError, match="inconsistent"):
        validate_units(units.assign(net_rating=100), players)


@pytest.mark.needs_data
def test_no_clutch_game_and_double_overtime_have_separate_rotation_coverage(restored_data):
    directory = restored_data / f"raw/court_sources/{SUFFIX}"
    blowout, overtime = "0022500622", "0022500726"
    games = boxes(restored_data, "team_game_stats", blowout, overtime)
    if not (directory / f"{blowout}-cdn.csv").is_file():
        with pytest.raises(ValueError):
            clutch(games)
        return
    # Reconstruct the complete qualifying interval directly from source clocks.
    with (directory / f"{blowout}-cdn.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda x: int(x["orderNumber"]))
    margins = [
        abs(int(p["scoreHome"]) - int(p["scoreAway"]))
        for p, r in zip(rows[:-1], rows[1:], strict=True)
        if int(r["period"]) >= 4
        and float(r["clock"][2:].split("M")[0]) * 60 + float(r["clock"].split("M")[1][:-1]) <= 300
    ]
    assert len(rows) == 499 and min(margins) == 45
    assert clutch(games[games.game_id.eq(blowout)]).empty
    assert clutch(boxes(restored_data, "player_game_stats", blowout)).empty
    results = clutch(games)
    assert set(results.game_id) == {overtime}
    columns = ["clutch_events", "pts", "fgm", "fga", "ftm", "fta", "tov"]
    assert results.set_index("team_id").loc[NYK, columns].tolist() == [89, 34, 13, 27, 4, 5, 1]
    assert results.set_index("team_id").loc[1610612743, columns].tolist() == [
        76,
        20,
        7,
        28,
        4,
        4,
        1,
    ]
    rotations = on_off(*SCOPE, [GAME, blowout])
    assert len(rotations) == 96
    brunson = rotations[rotations.player_id.eq(1628973)].groupby("presence_state")
    assert brunson.plus_minus.sum().to_dict() == {"on": 33, "off": 29}
    assert brunson.minutes.sum().sum() == pytest.approx(96)
    with pytest.raises(ValueError, match="Missing rotation evidence"):
        on_off(*SCOPE, [GAME, blowout, overtime])


def test_rotations_require_complete_binding_to_both_boxes_and_original(monkeypatch, tmp_path):
    from nbatools.data import optional

    source = tmp_path / "receipt.json"
    monkeypatch.setattr(optional, "data_exists", lambda name: True)
    monkeypatch.setattr(optional, "verify", lambda name: source)
    dependencies = {
        f"raw/court_sources/{SUFFIX}/{GAME}-rotation.json": "0" * 64,
        f"raw/team_game_stats/{SUFFIX}.csv": "0" * 64,
    }
    item = {"rotations": {"game_ids": [GAME], "dependencies": dependencies}}
    source.write_text(json.dumps(item))
    with pytest.raises(ValueError, match="Incomplete court evidence dependencies"):
        optional._proof(SUFFIX, "rotations")
    dependencies[f"raw/player_game_stats/{SUFFIX}.csv"] = "0" * 64
    source.write_text(json.dumps(item))
    with pytest.raises(ValueError, match="Stale court evidence"):
        optional._proof(SUFFIX, "rotations")
