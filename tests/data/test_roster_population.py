"""Independent season-specific position, rookie and service coverage checks."""

import csv
from collections import Counter
from contextlib import nullcontext

import pandas as pd
import pytest

from nbatools.data.dataframe_cache import BoundedDataFrameCache
from nbatools.data.participation import rosters

FIELDS = {"rookie", "position", "experience_years"}


@pytest.fixture
def records(monkeypatch):
    roster = pd.DataFrame(
        dict(
            season="2025-26",
            team_id=[10, 20, 20, 20, 10, 10],
            stint=1,
            player_id=[1, 1, 2, 3, 4, 5],
            position=["F", "G", "C-F", "C", "G", "F"],
            experience_years=["5", "5", "R", "0", None, "2"],
            is_rookie=[0, 0, 1, 1, 0, 0],
        )
    )
    index = pd.DataFrame(dict(season=["2024-25"] * 4 + ["2026-27"], player_id=[3, 6, 7, 8, 2]))
    prior = pd.DataFrame(
        dict(
            season="2024-25",
            season_type="Regular Season",
            as_of_date="2025-04-13",
            player_id=[3, 6, 7, 8, 9],
            games_played=[3, 1, 0, 1, 10],
            minutes_per_game=[1, 12, 20, 0, 25],
        )
    )
    reads = []

    def read(path, **kwargs):
        reads.append(path)
        return {
            "metadata/player_names.csv": index,
            "raw/rosters/2025-26.csv": roster,
            "raw/player_season_advanced/2024-25_regular_season.csv": prior,
        }[path].copy()

    monkeypatch.setattr(rosters, "data_generation_context", nullcontext)
    monkeypatch.setattr(rosters, "data_source_cache_key", lambda: "pinned")
    monkeypatch.setattr(rosters, "read_csv", read)
    monkeypatch.setattr(rosters, "data_exists", lambda _: True)
    monkeypatch.setattr(
        rosters, "FRAME_CACHE", BoundedDataFrameCache(max_entries=8, max_bytes=100000)
    )
    games = pd.DataFrame(
        dict(season="2025-26", team_id=40, player_id=range(1, 10)), index=range(1, 10)
    )
    return games, roster, prior, reads


def test_departures_prior_proof_and_conflicting_service(records, monkeypatch):
    games, _, prior, reads = records
    positions, _ = rosters.attach_population(games, "2025-26", {"position"})
    assert reads == ["raw/rosters/2025-26.csv"] and pd.isna(positions.loc[1, "position"])
    result, notes = rosters.attach_population(games, "2025-26", FIELDS)
    pd.testing.assert_frame_equal(result[games.columns], games)
    assert result.loc[2, "position"] == "C-F" and result.loc[2, "rookie"] == "yes"
    assert result.loc[3, "rookie"] == "no" and pd.isna(result.loc[3, "experience_years"])
    assert any("conflicting" in n for n in notes)
    assert result.loc[4, "rookie"] == "no" and pd.isna(result.loc[4, "experience_years"])
    assert result.loc[5, "position"] == "F" and result.loc[5, "experience_years"] == 2
    assert result.loc[6, "rookie"] == "no" and pd.isna(result.loc[6, "position"])
    assert result.loc[6:9, "experience_years"].isna().all()
    assert result.loc[7:9, "rookie"].isna().all()
    # A second generation cannot borrow cached positive evidence from the first.
    monkeypatch.setattr(rosters, "data_source_cache_key", lambda: "other-generation")
    prior.loc[prior.player_id.eq(6), "games_played"] = 0
    other, _ = rosters.attach_population(games, "2025-26", FIELDS)
    assert pd.isna(other.loc[6, "rookie"])


@pytest.mark.parametrize("bad", ["year", "competition", "date", "duplicate", "roster"])
def test_summary_and_season_identity(records, bad):
    games, roster, prior, _ = records
    if bad == "year":
        prior.loc[0, "season"] = "2025-26"
    elif bad == "competition":
        prior.loc[0, "season_type"] = "Playoffs"
    elif bad == "date":
        prior.loc[0, "as_of_date"] = "2026-11-30"
    elif bad == "duplicate":
        prior.loc[0, "player_id"] = 6
    else:
        roster.loc[0, "season"] = "2026-27"
    with pytest.raises(ValueError, match="roster|summary"):
        rosters.attach_population(games, "2025-26", FIELDS)


@pytest.mark.needs_data
def test_every_season_and_team_stint_against_raw_appearances(restored_data):
    # The production reader uses small season summaries. Check its veteran calls
    # against individual positive-clock regular-season boxes instead.
    paths = sorted((restored_data / "raw/rosters").glob("*.csv"))
    assert len(paths) == 30
    paths += sorted(restored_data.glob("qualified_slices/*/raw/rosters/*.csv"))
    totals = Counter()
    prior = set()
    for roster in paths:
        season = roster.stem
        logs = roster.parents[1] / "player_game_stats"
        regular = pd.read_csv(
            logs / f"{season}_regular_season.csv", usecols=["player_id", "team_id", "minutes"]
        )
        games = regular
        playoffs = logs / f"{season}_playoffs.csv"
        if playoffs.exists():
            games = pd.concat(
                [regular, pd.read_csv(playoffs, usecols=regular.columns)], ignore_index=True
            )
        games = games[["team_id", "player_id"]].drop_duplicates().assign(season=season)
        with roster.open() as stream:
            raw = list(csv.DictReader(stream))
        listed = {(int(r["team_id"]), int(r["player_id"])) for r in raw}
        by_id = {int(r["player_id"]): r for r in raw}
        result, _ = rosters.attach_population(games, season, FIELDS)
        pd.testing.assert_frame_equal(result[games.columns], games)
        totals["stints"] += len(result)
        totals["elsewhere"] += sum(
            (r.team_id, r.player_id) not in listed and r.player_id in by_id
            for r in result.itertuples()
        )
        for r in result.drop_duplicates("player_id").itertuples():
            pid = r.player_id
            record = by_id.get(pid, {})
            service = record.get("experience_years")
            years = int(float(service)) if service else None
            position = record.get("position")
            rookie = record.get("is_rookie")
            if pid in prior:
                assert r.rookie == "no"
                if years == 0:
                    years = None
                    totals["contradictions"] += 1
                if not record:
                    totals["departed_veterans"] += 1
            elif rookie is not None:
                assert r.rookie == ("yes" if int(rookie) else "no")
            elif years is not None:
                assert r.rookie == ("yes" if years == 0 else "no")
            else:
                assert pd.isna(r.rookie)
            assert (r.position if pd.notna(r.position) else None) == (position or None)
            assert (r.experience_years if pd.notna(r.experience_years) else None) == years
        prior.update(regular.loc[regular.minutes.gt(0), "player_id"])
        if season == "2025-26":
            assert totals == {
                "stints": 16487,
                "elsewhere": 1775,
                "contradictions": 2,
                "departed_veterans": 1108,
            }
        if season == "2026-27":
            population = result.drop_duplicates("player_id")
            assert population.rookie.notna().all() and population.position.notna().all()
            assert population.rookie.eq("yes").sum() == sum(
                int(by_id[pid]["is_rookie"]) for pid in population.player_id
            )
            assert population.experience_years.isna().sum() == sum(
                not by_id[pid]["experience_years"] for pid in population.player_id
            )
