"""Independent season-specific position, rookie and service coverage checks."""

import csv
import hashlib
import json
from collections import Counter
from contextlib import nullcontext

import pandas as pd
import pytest

from nbatools.data.dataframe_cache import BoundedDataFrameCache
from nbatools.data.participation import rosters

FIELDS = {"rookie", "position", "experience_years"}

# Direct 2026–27 CommonTeamRoster EXP. These players left the roster before
# the December snapshot. No service time is extrapolated from appearances.
DEPARTED = {
    1642400: 1,
    1642434: 2,
    1631104: 4,
    1643133: 1,
    203486: 13,
    1631207: 4,
    1628396: 8,
    1641736: 1,
}


def test_service_year_supplement_rejects_inconsistent_or_duplicate_ids():
    traits = pd.DataFrame(
        dict(player_id=[1, 2], experience_years=[4, pd.NA], rookie=[False, False])
    ).set_index("player_id")
    service = pd.DataFrame(dict(season=rosters.SEASON, player_id=[1, 2], experience_years=[4, 3]))
    assert rosters._with_service(traits, service).experience_years.tolist() == [4, 3]
    for damaged in (
        service.assign(season="2025-26"),
        service.assign(player_id=[1, 1]),
        service.assign(player_id=[1, 3]),
        service.assign(experience_years=[3, 3]),
        service.assign(experience_years=[4, 0]),
        service.assign(experience_years=[4, 1.5]),
        service.assign(experience_years=[4, -1]),
    ):
        with pytest.raises(ValueError):
            rosters._with_service(traits, damaged)


def test_new_receipt_cannot_use_prior_roles_or_service(tmp_path, monkeypatch):
    paths = (
        rosters.RECEIPT,
        rosters.ROSTER,
        rosters.BOXES,
        rosters.SERVICE,
        rosters.ROLES,
        rosters.ROLE_SOURCES,
    )
    files = {key: tmp_path / str(index) for index, key in enumerate((*paths, rosters.SOURCES))}
    for key in paths:
        files[key].write_text(key)
    pins = {key: hashlib.sha256(files[key].read_bytes()).hexdigest() for key in paths}
    files[rosters.SOURCES].write_text(
        json.dumps(
            dict(
                schema_version=1, season=rosters.SEASON, season_type=rosters.KIND, dependencies=pins
            )
        )
    )

    def verify(path, *, expected_sha256=None):
        if (
            expected_sha256 is not None
            and hashlib.sha256(files[path].read_bytes()).hexdigest() != expected_sha256
        ):
            raise ValueError("Changed dependency")
        return files[path]

    monkeypatch.setattr(rosters, "data_exists", lambda path: path in files)
    monkeypatch.setattr(rosters, "verify", verify)
    rosters.require_role_evidence(rosters.SEASON, rosters.KIND)
    files[rosters.ROLES].write_text("wrong roles")
    with pytest.raises(ValueError, match="dependency"):
        rosters.require_role_evidence(rosters.SEASON, rosters.KIND)
    assert rosters._matches_current(rosters.SERVICE)
    files[rosters.RECEIPT].write_text("changed receipt")
    with pytest.raises(ValueError, match="unavailable"):
        rosters.require_role_evidence(rosters.SEASON, rosters.KIND)
    assert not rosters._matches_current(rosters.SERVICE)
    rosters.require_role_evidence("2025-26", rosters.KIND)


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
    monkeypatch.setattr(rosters, "data_exists", lambda path: path != rosters.DIRECTORY_PROOF)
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
    prior, listed_before = set(), set()
    directory = {}
    if (restored_data / rosters.DIRECTORY_PROOF).exists():
        source = (restored_data / rosters.DIRECTORY_SOURCE).read_bytes()
        assert hashlib.sha256(source).hexdigest() == rosters.DIRECTORY_SHA256
        table = json.loads(source)["resultSets"][0]
        people = [dict(zip(table["headers"], r, strict=True)) for r in table["rowSet"]]
        directory = {p["PERSON_ID"]: p for p in people}
        assert len(people) == len(directory) == 5202
    additions = Counter()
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
        listed_now = set(games.player_id)
        games = games[["team_id", "player_id"]].drop_duplicates().assign(season=season)
        played = set()
        if directory and season in rosters.HISTORICAL:
            stats = logs.parent / "player_season_advanced" / f"{season}_regular_season.csv"
            with stats.open() as stream:
                played = {
                    int(s["player_id"])
                    for s in csv.DictReader(stream)
                    if int(s["games_played"]) > 0 and float(s["minutes_per_game"]) > 0
                } & set(regular.player_id)
        with roster.open() as stream:
            raw = list(csv.DictReader(stream))
        listed = {(int(r["team_id"]), int(r["player_id"])) for r in raw}
        by_id = {int(r["player_id"]): r for r in raw}
        supplement = {}
        if season == rosters.SEASON and rosters._matches_current(rosters.SERVICE):
            supplement = DEPARTED
            if "previous_proof_sha256" in json.loads(
                (restored_data / rosters.SOURCES).read_bytes()
            ):
                with (restored_data / rosters.SERVICE).open() as stream:
                    supplement = {
                        int(row["player_id"]): int(row["experience_years"])
                        for row in csv.DictReader(stream)
                    }
                assert DEPARTED.items() <= supplement.items()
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
            years = int(float(service)) if service else supplement.get(pid)
            position = record.get("position")
            rookie = record.get("is_rookie")
            entry = directory.get(pid) if season in rosters.HISTORICAL else None
            if entry and entry["TO_YEAR"] == season[:4] and entry["POSITION"]:
                if position:
                    assert position == entry["POSITION"]
                    additions["matched"] += 1
                else:
                    position = entry["POSITION"]
                    additions["positions"] += 1
            if (
                entry
                and entry["FROM_YEAR"] == season[:4]
                and pid not in listed_before
                and pid in played
            ):
                if years is None:
                    rookie = "1"
                    additions["rookies"] += 1
                elif years > 0:
                    additions["conflicts"] += 1
                    years = None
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
        listed_before.update(listed_now)
        if season == "2025-26":
            assert totals == {
                "stints": 16487,
                "elsewhere": 1775,
                "contradictions": 2,
                "departed_veterans": 1108,
            }
            if directory:
                assert additions == {
                    "matched": 1472,
                    "positions": 854,
                    "rookies": 352,
                    "conflicts": 2,
                }
        if season == "2026-27":
            population = result.drop_duplicates("player_id")
            assert population.rookie.notna().all() and population.position.notna().all()
            assert population.rookie.eq("yes").sum() == sum(
                int(by_id[pid]["is_rookie"]) for pid in population.player_id
            )
            assert population.experience_years.isna().sum() == sum(
                not by_id[pid]["experience_years"] and pid not in supplement
                for pid in population.player_id
            )


@pytest.mark.needs_data
def test_direct_service_filters_for_the_eight_departures(restored_data, monkeypatch, tmp_path):
    from nbatools.engine import PlayerGameRequest, execute

    if not (restored_data / rosters.SOURCES).is_file():
        assert not (restored_data / rosters.SERVICE).exists()
        return
    if not rosters._matches_current(rosters.SERVICE):
        assert not rosters._matches_current(rosters.ROLES)
        return

    with (restored_data / rosters.BOXES).open() as stream:
        games = list(csv.DictReader(stream))
    with (restored_data / rosters.SERVICE).open() as stream:
        services = list(csv.DictReader(stream))
    proof = json.loads((restored_data / rosters.SOURCES).read_bytes())
    renewed = "previous_proof_sha256" in proof
    assert len(services) == len({r["player_id"] for r in games}) == proof["players"]
    assert {r["player_id"] for r in games} == {r["player_id"] for r in services}
    assert sum(r["experience_years"] == "0" for r in services) == proof["rookies"]
    if renewed:
        assert proof["players"] >= 492 and proof["rookies"] >= 63
    else:
        assert proof["players"] == 492 and proof["rookies"] == 63
    with (restored_data / rosters.ROSTER).open() as stream:
        latest = {int(r["player_id"]): r for r in csv.DictReader(stream)}
    expected = {}
    for row in services:
        pid = int(row["player_id"])
        years = int(row["experience_years"])
        if latest[pid]["experience_years"]:
            assert years == int(float(latest[pid]["experience_years"]))
        else:
            expected[pid] = years
    if renewed:
        assert (
            DEPARTED.items()
            <= {int(r["player_id"]): int(r["experience_years"]) for r in services}.items()
        )
    else:
        assert expected == DEPARTED

    def request(pid, years):
        return PlayerGameRequest(
            season=rosters.SEASON,
            season_type=rosters.KIND,
            player_ids=[pid],
            end_date="2026-12-10",
            metric="pts",
            calculation="total",
            steps=[dict(stat="experience_years", min_value=years, max_value=years)],
        )

    recovered = 0
    for pid, years in DEPARTED.items():
        raw = {
            r["game_id"]: int(r["pts"])
            for r in games
            if int(r["player_id"]) == pid and r["game_date"] <= "2026-12-10"
        }
        result = execute(request(pid, years))
        assert result.complete and result.excluded == 0
        (row,) = result.rows
        assert row.player_id == pid and set(row.game_ids) == set(raw)
        assert row.value == sum(raw.values())
        recovered += len(raw)
        if pid == 1631207:
            assert set(raw) == {"0022600192", "0022600029"} and row.value == 2
    assert recovered == 30
    # A valid zero is distinct from missing evidence after the daily receipt changes.
    before = execute(request(1631207, 5))
    assert before.complete and not before.rows and before.excluded == 0
    verify = rosters.verify
    changed = tmp_path / "receipt.json"
    changed.write_text("{}")
    monkeypatch.setattr(
        rosters,
        "verify",
        lambda key, **options: changed if key == rosters.RECEIPT else verify(key, **options),
    )
    after = execute(request(1631207, 4))
    if latest[1631207]["experience_years"]:
        assert renewed and after.complete and after.excluded == 0
        assert len(after.rows) == 1 and after.rows[0].value == 2
    else:
        assert not after.complete and not after.rows and after.excluded == 2
    with pytest.raises(ValueError, match="unavailable"):
        rosters.require_role_evidence(rosters.SEASON, rosters.KIND)
