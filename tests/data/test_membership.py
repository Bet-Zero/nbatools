"""Nearest confirmed appearances, including skipped seasons and postseason games."""

import csv
from pathlib import Path

import pandas as pd
import pytest

from nbatools.data.participation.membership import _on_dates, known_player, membership


def test_anchors_need_both_sides_and_leave_trade_boundaries_unknown():
    history = pd.DataFrame(
        dict(
            team_id=[1, 1, 2, 2, 1],
            game_date=pd.to_datetime(
                ["2024-01-03", "2024-01-07", "2024-01-10", "2024-01-15", "2024-01-11"]
            ),
            participation=["played"] * 4 + ["unknown"],
        )
    )
    dates = pd.DataFrame(
        dict(
            team_id=[1, 1, 1, 2, 2, 2, 2, 2, 1],
            game_date=pd.to_datetime(
                [
                    "2024-01-01",
                    "2024-01-03",
                    "2024-01-05",
                    "2024-01-05",
                    "2024-01-08",
                    "2024-01-10",
                    "2024-01-12",
                    "2024-01-16",
                    "2024-01-11",
                ]
            ),
        ),
        index=[5, 4, 1, 6, 7, 10, 9, 8, 2],
    )
    actual = _on_dates(history, dates)
    pd.testing.assert_series_equal(
        actual,
        pd.Series(
            [None, True, True, False, None, True, None, None, None],
            index=dates.index,
            dtype="boolean",
        ),
    )
    # If the possible appearance is for the same side, the inference cannot change.
    history.loc[4, "team_id"] = 2
    assert _on_dates(history, dates).loc[9]
    assert _on_dates(history.iloc[:0], dates).isna().all()


def raw_games(root: Path, season: str, team: str) -> pd.DataFrame:
    name = f"{season}_regular_season.csv"
    teams = pd.read_csv(
        root / "raw/team_game_stats" / name, dtype={"game_id": str}, parse_dates=["game_date"]
    )
    return teams[teams.team_abbr.eq(team)].copy()


@pytest.mark.needs_data
def test_full_year_without_appearances_between_playoffs_and_later_return(restored_data):
    # Thompson missed two consecutive seasons. The nearest appearance before
    # 2020-21 is in the 2019 playoffs, not the prior season or the last roster.
    games = raw_games(restored_data, "2020-21", "GSW")
    assert len(games) == 72
    assert known_player(202691) and not known_player(999999999)
    prior = []
    after = []
    for stem in (
        "2018-19_playoffs",
        "2019-20_regular_season",
        "2019-20_playoffs",
        "2020-21_regular_season",
        "2020-21_playoffs",
        "2021-22_regular_season",
    ):
        with (restored_data / "raw/player_game_stats" / f"{stem}.csv").open() as stream:
            for row in csv.DictReader(stream):
                if row["player_id"] == "202691":
                    assert float(row["minutes"]) > 0
                    date = pd.Timestamp(row["game_date"])
                    if date < games.game_date.min():
                        prior.append((date, row["team_abbr"]))
                    else:
                        assert date > games.game_date.max()
                        after.append((date, row["team_abbr"]))
    assert max(prior) == (pd.Timestamp("2019-06-13"), "GSW")
    assert min(after) == (pd.Timestamp("2022-01-09"), "GSW")
    result = membership(202691, games)
    assert result.notna().all() and result.all()


def raw_membership(restored_data, pid):
    """Find the nearest positive-minute boxes, independent of the engine's membership index."""
    dates = []
    for root in (restored_data, restored_data / "qualified_slices" / "2026-27_regular_season"):
        for file in sorted((root / "raw/player_game_stats").glob("202*.csv")):
            if file.name[:4] < "2023":
                continue
            with file.open() as stream:
                for row in csv.DictReader(stream):
                    if int(row["player_id"]) == pid:
                        assert float(row["minutes"]) > 0
                        dates.append((pd.Timestamp(row["game_date"]), int(row["team_id"])))

    def on_team(date, team_id):
        date = pd.Timestamp(date)
        before = max((item for item in dates if item[0] <= date), default=None)
        after = min((item for item in dates if item[0] >= date), default=None)
        if not before or not after or before[1] != after[1]:
            return None
        return before[1] == team_id

    return on_team


@pytest.mark.needs_data
def test_trade_intervals_and_current_membership_from_raw_appearances(restored_data):
    for season, team, pid in (("2024-25", "LAL", 1629029), ("2026-27", "PHI", 2544)):
        games = (
            raw_games(restored_data, season, team)
            if season == "2024-25"
            else raw_games(
                restored_data / "qualified_slices" / "2026-27_regular_season", season, team
            )
        )
        on_team = raw_membership(restored_data, pid)
        expected = [on_team(row.game_date, row.team_id) for row in games.itertuples()]
        actual = membership(pid, games)
        pd.testing.assert_series_equal(
            actual, pd.Series(expected, index=games.index, dtype="boolean")
        )
        if pid == 1629029:
            assert (actual.sum(), actual.isna().sum(), (~actual).sum()) == (32, 20, 30)


@pytest.mark.needs_data
def test_request_reuses_complete_seasons_for_all_missed_predicates(restored_data, monkeypatch):
    from dataclasses import replace

    from nbatools.data.participation import membership as roster
    from nbatools.data.player_games import EvidenceUnavailable, load_player_season

    season = "2025-26"
    teams = raw_games(restored_data, season, "LAL")
    ids = {2544, 1629029}
    evidence = roster.MembershipEvidence(ids)
    part = load_player_season(season, "Regular Season")
    with pytest.raises(EvidenceUnavailable, match="generation"):
        evidence.add(replace(part, generation="unrelated"))
    evidence.add(part)
    expected = {player: membership(player, teams) for player in ids}
    reads = []

    def spy(year, kind):
        reads.append((year, kind))
        return load_player_season(year, kind)

    monkeypatch.setattr(roster, "load_player_season", spy)
    for player in ids:
        result = membership(player, teams, evidence=evidence)
        pd.testing.assert_series_equal(result, expected[player])
    assert (season, "Regular Season") not in reads
    assert (season, "Playoffs") in reads and len(set(reads)) == len(reads)
    with pytest.raises(EvidenceUnavailable, match="scope"):
        membership(1630559, teams, evidence=evidence)
    monkeypatch.setattr(roster, "data_source_cache_key", lambda: "unrelated source")
    with pytest.raises(EvidenceUnavailable, match="scope"):
        membership(2544, teams, evidence=evidence)
