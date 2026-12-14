"""Check each archived rating against original possessions and measured team clocks."""

import csv
import hashlib
import json
from collections import Counter

import pandas as pd
import pytest

from nbatools.pipeline.season_context import validate_advanced
from tools.qualify_archived_ratings import CAPTURES, archive_rates


def test_archived_clocks_cannot_relax_routine_validation():
    common = dict(
        game_id=[1, 1],
        team_id=[10, 20],
        team_abbr=["A", "B"],
        game_date="2026-02-07",
        wl=["W", "L"],
    )
    teams = pd.DataFrame(
        {
            **common,
            "minutes": [244, 240],
            "pts": [100, 80],
            "opponent_team_id": [20, 10],
            "plus_minus": [20, -20],
        }
    )
    players = pd.DataFrame(
        [
            dict(
                game_id=1,
                team_id=team,
                player_id=team * 100 + n,
                minutes=24 + int(team == 10 and n < 4),
            )
            for team in [10, 20]
            for n in range(10)
        ]
    )
    logs = pd.DataFrame(
        {
            **common,
            "minutes": 48,
            "possessions": 100,
            "off_rating": [100, 80],
            "def_rating": [80, 100],
            "net_rating": [20, -20],
            "pace": 100,
        }
    )
    totals = logs.drop(columns=["minutes", "possessions"]).assign(
        games_played=1, wins=[1, 0], losses=[0, 1], win_pct=[1, 0]
    )
    parts = []
    for label, start, end in [
        ("1", 1, 1),
        ("2", 2, 2),
        ("3", 3, 3),
        ("4", 4, 4),
        ("first", 1, 2),
        ("second", 3, 4),
    ]:
        count = end - start + 1
        parts.append(
            teams.assign(
                period_family="quarter" if start == end else "half",
                period_value=label,
                source_start_period=start,
                source_end_period=end,
                minutes=count * 60,
                pts=count * teams.pts / 4,
            )
        )
    periods = pd.concat(parts, ignore_index=True)
    assert archive_rates(logs, teams, players, periods, totals).minutes.tolist() == [48, 48]
    with pytest.raises(ValueError, match="plus_minus"):
        archive_rates(logs, teams.assign(plus_minus=0), players, periods, totals)
    with pytest.raises(ValueError, match="elapsed"):
        validate_advanced(logs, teams)
    with pytest.raises(ValueError, match="rounded team clock"):
        archive_rates(logs, teams, players.iloc[:-1], periods, totals)
    with pytest.raises(ValueError, match="period clock"):
        archive_rates(logs, teams, players, periods.assign(minutes=240), totals)
    with pytest.raises(ValueError, match="Incomplete"):
        archive_rates(logs, teams, players, periods.iloc[1:], totals)
    with pytest.raises(ValueError, match="rating"):
        archive_rates(logs.assign(possessions=99), teams, players, periods, totals)
    with pytest.raises(ValueError, match="pace"):
        archive_rates(logs, teams, players, periods, totals.assign(pace=91))
    periods.loc[periods.period_value.isin(["4", "second"]) & periods.team_id.eq(20), "minutes"] -= 1
    with pytest.raises(ValueError, match="paired duration"):
        archive_rates(logs, teams, players, periods, totals)


@pytest.mark.needs_data
@pytest.mark.parametrize(
    "season,kind,count",
    [
        ("2024-25", "Regular Season", 2460),
        ("2025-26", "Regular Season", 2460),
        ("2025-26", "Playoffs", 170),
    ],
)
def test_historical_ratings_from_original_logs(restored_data, season, kind, count):
    slug = season + "_" + kind.lower().replace(" ", "_")
    raw = restored_data / "raw"
    table = raw / f"team_game_advanced/{slug}.csv"
    proof = restored_data / f"metadata/archived-ratings/{slug}.json"
    original = raw / f"team_game_advanced_sources/{slug}.json"
    if not proof.is_file():
        assert not table.exists() and not original.exists()
        return
    for path, expected in json.loads(proof.read_text())["dependencies"].items():
        assert hashlib.sha256((restored_data / path).read_bytes()).hexdigest() == expected
    assert hashlib.sha256(original.read_bytes()).hexdigest() == CAPTURES[(season, kind)]
    logs = json.loads(original.read_bytes())["resultSets"][0]
    source = {}
    for values in logs["rowSet"]:
        data = dict(zip(logs["headers"], values))
        source[data["GAME_ID"], str(data["TEAM_ID"])] = data
    with table.open() as stream:
        normalized = list(csv.DictReader(stream))
    assert len(source) == len(normalized) == count

    def key(row):
        return row["game_id"].zfill(10), row["team_id"]

    seconds = Counter()
    with (raw / f"team_game_period_stats/{slug}.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["period_family"] != "half":
                seconds[key(row)] += round(float(row["minutes"]) * 60)
    with (raw / f"team_game_stats/{slug}.csv").open() as stream:
        boxes = {key(row): row for row in csv.DictReader(stream)}
    assert set(source) == set(seconds) == set(boxes) == {key(row) for row in normalized}
    for row in normalized:
        side = key(row)
        box = boxes[side]
        other = (side[0], box["opponent_team_id"])
        own, opp = source[side]["POSS"], source[other]["POSS"]
        assert seconds[side] == seconds[other]
        elapsed = seconds[side] / 300
        assert float(row["minutes"]) == pytest.approx(elapsed)
        assert int(row["possessions"]) == own
        offense = 100 * int(box["pts"]) / own
        defense = 100 * int(boxes[other]["pts"]) / opp
        assert float(row["off_rating"]) == pytest.approx(offense, abs=0.050000001)
        assert float(row["def_rating"]) == pytest.approx(defense, abs=0.050000001)
        assert float(row["net_rating"]) == pytest.approx(offense - defense, abs=0.050000001)
        assert float(row["pace"]) == pytest.approx(24 * (own + opp) / elapsed, abs=0.005000001)
    if slug == "2025-26_regular_season":
        assert seconds["0022500050", "1610612761"] == 14395
        assert seconds["0022500784", "1610612740"] == 14392
        assert boxes["0022500285", "1610612752"]["minutes"] == "244"
        assert seconds["0022500285", "1610612752"] == 14400


def test_completed_ratings_check_scope_ledger_and_full_field(monkeypatch):
    from nbatools.data import freshness, qualified_slices, ratings
    from nbatools.data.player_games import CoverageGap

    scope = dict(season="2023-24", season_type="Regular Season")
    day = "2024-04-05"
    game = dict(**scope, game_id="0022300001", game_date=day)
    teams = dict(team_id=[10, 20], team_abbr=["X", "Y"])
    snapshot = pd.DataFrame(
        dict(
            **scope,
            **teams,
            as_of_date=day,
            games_played=1,
            wins=[1, 0],
            losses=[0, 1],
            def_rating=[101.1, 106.3],
            off_rating=[106.3, 101.1],
        )
    )
    games = pd.DataFrame([dict(**game, home_team_id=10, away_team_id=20, is_final=1)])
    data = {
        "games": games,
        "team_game_stats": pd.DataFrame(
            dict(
                **game,
                **teams,
                opponent_team_id=[20, 10],
                wl=["W", "L"],
                pts=[105, 100],
                plus_minus=[5, -5],
            )
        ),
        "team_season_advanced": snapshot.iloc[:1],
    }
    monkeypatch.setattr(
        freshness, "manifest_entry", lambda *_: dict(raw_complete=True, validation_state="verified")
    )
    active = {}
    monkeypatch.setattr(qualified_slices, "served_slices", lambda: active)
    monkeypatch.setattr(ratings, "read_csv", lambda path, **_: data[path.split("/")[1]].copy())

    def read():
        return ratings.completed_ratings("2023-24", "Regular Season")

    # An omitted club still competes, and a missing optional score does
    # not erase a verified score or a team identity.
    rows, cutoff = read()
    assert str(cutoff) == day and list(rows.team_id) == [10, 20]
    assert rows.def_rating.iat[0] == 101.1 and pd.isna(rows.def_rating.iat[1])
    assert rows.pace.isna().all()
    data["team_season_advanced"] = snapshot.iloc[::-1]
    assert read()[0].def_rating.tolist() == [101.1, 106.3]
    for invalid in (
        snapshot.drop(columns=["as_of_date"]),
        snapshot.assign(as_of_date="2024-03-01"),
        snapshot.assign(season_type="Playoffs"),
        snapshot.assign(wins=[0, 1]),
        snapshot.assign(team_id=[10, 30]),
        snapshot.assign(team_id=[10, 10]),
    ):
        data["team_season_advanced"] = invalid
        with pytest.raises(CoverageGap):
            read()
    data["team_season_advanced"] = snapshot
    data["games"] = games.assign(is_final=0)
    with pytest.raises(CoverageGap):
        read()
    data["games"] = games
    active[("2023-24", "Regular Season")] = {}
    with pytest.raises(CoverageGap, match="completed season"):
        read()
