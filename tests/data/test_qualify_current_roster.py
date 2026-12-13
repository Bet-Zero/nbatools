"""Roster qualification keeps service, appearances, role and clock sources distinct."""

import csv
import hashlib
import json
import re
import shutil

import pandas as pd
import pytest

from tools import qualify_current_roster as roster


def test_pins_checked_before_any_acquisition(tmp_path, monkeypatch):
    monkeypatch.setattr(roster, "fetch_capture", lambda *_a, **_kw: pytest.fail("unexpected fetch"))
    with pytest.raises(ValueError, match="predecessor"):
        roster.qualify(tmp_path, "0" * 64, tmp_path / "staging")
    receipt = tmp_path / roster.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_text("{}")
    with pytest.raises(ValueError, match="receipt"):
        roster.stage_inputs(tmp_path, tmp_path, collect=True)
    with pytest.raises(ValueError, match="scope"):
        roster._captures({"0022600309"}, tmp_path, collect=True)
    ids = {f"00226{i:05d}" for i in range(1, 54)}
    for gid in ids:
        (tmp_path / (gid + ".json")).write_text("{}")
    with pytest.raises(ValueError, match="differ"):
        roster._captures(ids, tmp_path, collect=False)


def test_authenticate_team_league_and_season_for_each_original():
    rows = [
        dict(
            name="CommonTeamRoster",
            headers=["PLAYER_ID", "TeamID", "SEASON", "LeagueID", "EXP"],
            rowSet=[[1, 20, "2026", "00", "R"]],
        )
    ]

    def source(team=20, year="2026"):
        raw = json.dumps(
            dict(parameters=dict(TeamID=team, LeagueID="00", Season=year), resultSets=rows)
        ).encode()
        return team, raw, hashlib.sha256(raw).hexdigest()

    with pytest.raises(ValueError, match="row"):
        roster._snapshot([source(team=21)])
    with pytest.raises(ValueError, match="parameters"):
        roster._snapshot([source(year="2025")])
    with pytest.raises(ValueError, match="duplicate"):
        roster._snapshot([source(), source()])
    with pytest.raises(ValueError, match="Changed"):
        roster._snapshot([(20, source()[1], "0" * 64)])
    with pytest.raises(ValueError, match="Incomplete"):
        roster._snapshot([source()])


def test_experience_survives_trades_but_requires_direct_consistent_evidence():
    players = pd.DataFrame(dict(player_id=[1, 2], team_id=[10, 20], is_rookie=[0, 1]))
    first = players.assign(experience_years=[4, "R"])
    later = players.assign(team_id=[20, 10], experience_years=["4", "0"])
    result = roster.service_years([("a", first), ("b", later)], players, players)
    assert result.experience_years.tolist() == [4, 0]
    assert result.source_team_id.tolist() == [20, 10]
    assert players.team_id.tolist() == [10, 20]

    for bad in (
        later.assign(experience_years=[5, 0]),
        later.assign(experience_years=[4.5, 0]),
        later.assign(experience_years=[-1, 0]),
        later.assign(experience_years=[None, 0]),
        later.assign(player_id=[1, 1]),
        later.assign(team_id=[20, 20]),
    ):
        with pytest.raises(ValueError):
            roster.service_years([("a", first), ("b", bad)], players, players)
    with pytest.raises(ValueError, match="lacks"):
        roster.service_years([("a", first.assign(player_id=[3, 2]))], players, players)
    with pytest.raises(ValueError, match="Rookie"):
        roster.service_years([("a", first)], players, players.assign(is_rookie=1))


def test_daily_service_keeps_departures_and_requires_a_snapshot_for_each_debut():
    appeared = pd.DataFrame(dict(player_id=[1, 2, 3], team_id=[10, 20, 20], is_rookie=[0, 1, 1]))
    prior = pd.DataFrame(
        dict(
            player_id=[1, 2],
            source_team_id=[10, 20],
            season=roster.SEASON,
            experience_years=[5, 0],
            revision="a" * 40,
        )
    )
    today = pd.DataFrame(dict(player_id=[1, 3], team_id=[20, 10], experience_years=[5, 0]))

    def qualify(current, previous):
        return roster.service_years([("b" * 40, current)], appeared, appeared, previous=previous)

    result = qualify(today, prior)
    assert result.source_team_id.tolist() == [10, 20, 10]
    assert result.revision.tolist() == ["a" * 40, "a" * 40, "b" * 40]
    assert result.experience_years.tolist() == [5, 0, 0]
    with pytest.raises(ValueError, match="Conflicting"):
        qualify(today.assign(experience_years=[6, 0]), prior)
    with pytest.raises(ValueError, match="lacks"):
        qualify(today.assign(player_id=[1, 4]), prior)
    for damaged in (
        prior.assign(season="2025-26"),
        prior.assign(source_team_id=99),
        prior.assign(revision="future"),
        prior.assign(player_id=1),
    ):
        with pytest.raises(ValueError, match="earlier"):
            qualify(today, damaged)


def test_traditional_only_supplies_roles_for_players_in_the_canonical_game():
    gid = "0022600309"
    players = pd.DataFrame(
        dict(
            game_id=gid,
            player_id=[1, 2],
            team_id=[10, 20],
            team_abbr=["A", "B"],
            is_home=[1, 0],
            pts=[8, 0],
        )
    )

    def entry(pid, position, minutes, pts):
        return dict(personId=pid, position=position, statistics=dict(minutes=minutes, points=pts))

    home = dict(
        teamId=10, teamTricode="A", statistics=dict(points=8), players=[entry(1, "F", "5:00", 8)]
    )
    away = dict(
        teamId=20,
        teamTricode="B",
        statistics=dict(points=0),
        players=[entry(2, "", "0:00", 0), entry(3, "", "", 0)],
    )
    box = dict(gameId=gid, homeTeamId=10, awayTeamId=20, homeTeam=home, awayTeam=away)

    def parse(**updates):
        return roster._traditional({"boxScoreTraditional": box | updates}, players)

    assert parse() == {1: ("F", roster.ROLE_SOURCE), 2: ("", roster.ROLE_SOURCE)}
    for change in (
        dict(gameId="0022600308"),
        dict(awayTeamId=10),
        dict(homeTeam=home | {"statistics": {"points": 7}}),
        dict(awayTeam=away | {"players": []}),
        dict(awayTeam=away | {"players": [entry(2, "", "", 0)]}),
        dict(awayTeam=away | {"players": [entry(2, "X", "0:00", 0)]}),
        dict(awayTeam=away | {"players": [entry(2, "", "0:00", 1)]}),
        dict(awayTeam=away | {"players": [entry(3, "", "0:00", 0)]}),
    ):
        with pytest.raises(ValueError):
            parse(**change)


def test_require_complete_paired_five_player_lineups():
    gid = "0022600001"
    players = pd.DataFrame(
        dict(
            game_id=gid,
            player_id=range(12),
            team_id=[10] * 6 + [20] * 6,
            season=roster.SEASON,
            season_type=roster.KIND,
            team_abbr=["A"] * 6 + ["B"] * 6,
            player_name="Name",
        )
    )
    roles = {
        (gid, r.team_id, r.player_id): ("G" if r.player_id % 6 < 5 else "", roster.ROLE_SOURCE)
        for r in players.itertuples()
    }
    assert roster._validate_roles(players, roles).starter_flag.sum() == 10
    for altered in (
        roles | {(gid, 10, 1): ("", roster.ROLE_SOURCE)},
        roles | {(gid, 10, 5): ("F", roster.ROLE_SOURCE)},
        roles | {(gid, 10, 1): ("F", "projected")},
        roles | {(gid, 10, 1): ("X", roster.SCORER)},
        {k: v for k, v in roles.items() if k[2] != 5},
    ):
        with pytest.raises(ValueError):
            roster._validate_roles(players, altered)
    with pytest.raises(ValueError, match="Duplicate"):
        roster._validate_roles(pd.concat([players, players]), roles)
    with pytest.raises(ValueError, match="Each team"):
        roster._validate_roles(players.iloc[:6], {k: v for k, v in roles.items() if k[1] == 10})


@pytest.mark.needs_data
def test_daily_role_refresh_reads_only_changed_games_and_refuses_a_conflict(
    restored_data, tmp_path
):
    if not (restored_data / roster.SOURCES).is_file():
        assert not (restored_data / roster.ROLES).exists()
        return
    games = pd.read_csv(restored_data / roster.BOXES, dtype={"game_id": str})
    roles = pd.read_csv(restored_data / roster.ROLES, dtype={"game_id": str}, keep_default_na=False)
    extras = json.loads((restored_data / roster.ROLE_SOURCES).read_bytes())
    originals = {box["boxScoreTraditional"]["gameId"]: box for box in extras}
    changed, added = "0022601218", "0022601228"
    # Simulate an earlier subset. Today's verified log corrects an assist and adds a game.
    prior = games.loc[games.game_id.ne(added)].copy()
    prior.loc[prior.game_id.eq(changed) & prior.player_id.eq(203076), "ast"] += 1
    for path in (roster.BOXES, roster.ROLES):
        (tmp_path / path).parent.mkdir(parents=True)
    prior.to_csv(tmp_path / roster.BOXES, index=False)
    roles.loc[roles.game_id.ne(added)].to_csv(tmp_path / roster.ROLES, index=False)
    requested = {}

    def read(path):
        gid = path.split("/")[-1].removesuffix(".json")
        assert path == f"boxscoretraditionalv3/2027/{gid}.json"
        requested[gid] = json.dumps(originals[gid]).encode()
        return requested[gid]

    revision = "a" * 40
    result, evidence = roster._renew_roles(tmp_path, games, read, revision)
    assert set(requested) == {changed, added}
    assert evidence == {
        gid: dict(revision=revision, sha256=hashlib.sha256(body).hexdigest())
        for gid, body in requested.items()
    }
    pd.testing.assert_frame_equal(result.reset_index(drop=True), roles)
    with pytest.raises(ValueError, match="identity"):
        roster._renew_roles(tmp_path, games.iloc[1:], read, revision)
    with pytest.raises(ValueError, match="outside"):
        roster._renew_roles(tmp_path, games, read, revision, changed_boxes={added})
    # A Traditional-only revision still needs checking against the existing roles.
    role_only = "0022601227"
    requested.clear()
    _, sources = roster._renew_roles(
        tmp_path, games, read, revision, changed_boxes={role_only, changed}
    )
    assert set(sources) == set(requested) == {changed, added, role_only}
    people = originals[role_only]["boxScoreTraditional"]["homeTeam"]["players"]
    starter = next(person for person in people if person["position"])
    starter["position"] = "F" if starter["position"] != "F" else "G"
    with pytest.raises(ValueError, match="Conflicting starting positions"):
        roster._renew_roles(tmp_path, games, read, revision, changed_boxes={role_only})


@pytest.mark.needs_data
def test_renew_daily_rebinds_only_verified_unchanged_evidence(tmp_path, restored_data):
    if not (restored_data / roster.SOURCES).is_file():
        assert not (restored_data / roster.SERVICE).exists()
        return
    proof = json.loads((restored_data / roster.SOURCES).read_bytes())
    if proof["dependencies"][roster.RECEIPT] != roster.digest(restored_data / roster.RECEIPT):
        return  # Legacy, unqualified daily successor.
    for path in (*roster.DEPENDENCIES, roster.SOURCES):
        (tmp_path / path).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(restored_data / path, tmp_path / path)

    def run():
        return roster.renew_daily(tmp_path, restored_data, pytest.fail, "b" * 40)

    summary = run()
    for key in ("players", "roles", "starts", "games", "rookies"):
        assert summary[key] == proof[key]
    assert summary["traditional_boxes"] == 0
    previous = roster.digest(restored_data / roster.SOURCES)
    assert roster.digest(tmp_path / roster.SOURCES) == previous
    receipt = tmp_path / roster.RECEIPT
    receipt.write_bytes(receipt.read_bytes() + b"\n")
    assert run() == summary
    new = json.loads((tmp_path / roster.SOURCES).read_bytes())
    assert new["previous_proof_sha256"] == previous
    assert new["original_capture_revision"] == roster.REVISION
    assert new["daily_boxes"] == proof.get("daily_boxes", {})
    assert new["dependencies"] == {**proof["dependencies"], roster.RECEIPT: roster.digest(receipt)}
    assert roster.digest(restored_data / roster.SOURCES) == previous
    with pytest.raises(ValueError, match="predecessor"):
        run()
    shutil.copy2(restored_data / roster.SOURCES, tmp_path / roster.SOURCES)
    (tmp_path / roster.ROSTER).write_bytes(b"stale\n")
    with pytest.raises(ValueError, match="qualified"):
        run()


@pytest.mark.needs_data
def test_official_role_packets_do_not_override_corrected_stats_or_dnp(restored_data):
    proof = restored_data / roster.SOURCES
    if not proof.exists():
        assert not (restored_data / roster.ROLE_SOURCES).exists()
        assert not (restored_data / roster.ROLES).exists()
        return
    evidence = json.loads(proof.read_text())
    pins = evidence["dependencies"]
    renewed = "previous_proof_sha256" in evidence
    if renewed:
        assert re.fullmatch("[a-f0-9]{64}", evidence["previous_proof_sha256"])
    else:
        assert pins[roster.RECEIPT] == roster.RECEIPT_SHA256
    if (
        hashlib.sha256((restored_data / roster.RECEIPT).read_bytes()).hexdigest()
        != pins[roster.RECEIPT]
    ):
        return
    for key, checksum in pins.items():
        assert hashlib.sha256((restored_data / key).read_bytes()).hexdigest() == checksum

    def by_game(name):
        with (restored_data / name).open() as stream:
            rows = list(csv.DictReader(stream))
        result = {(r["game_id"], int(r["player_id"])): r for r in rows}
        assert len(result) == len(rows) == evidence["roles"]
        assert len(rows) >= 7844
        if not renewed:
            assert len(rows) == 7844
        return result

    games, roles = by_game(roster.BOXES), by_game(roster.ROLES)
    assert games.keys() == roles.keys()
    if renewed:
        sides = {}
        for key, row in games.items():
            assert row["team_id"] == roles[key]["team_id"]
            side = row["game_id"], row["team_id"]
            sides[side] = sides.get(side, 0) + int(roles[key]["starter_flag"])
        assert len(sides) == 2 * evidence["games"] and set(sides.values()) == {5}
        assert evidence["starts"] == sum(sides.values())
        assert len(evidence["daily_boxes"]) >= evidence["games"] - 355
        for gid, source in evidence["daily_boxes"].items():
            assert gid in {game for game, _ in sides}
            assert re.fullmatch("[a-f0-9]{40}", source["revision"])
            assert re.fullmatch("[a-f0-9]{64}", source["sha256"])
    sources = json.loads((restored_data / roster.ROLE_SOURCES).read_bytes())
    assert len(sources) == len({r["boxScoreTraditional"]["gameId"] for r in sources}) == 53
    played = dnp = 0
    for item in sources:
        box = item["boxScoreTraditional"]
        game = box["gameId"]
        for side in ("awayTeam", "homeTeam"):
            starters = 0
            for p in box[side]["players"]:
                key = game, p["personId"]
                if not p["statistics"]["minutes"]:
                    dnp += 1
                    assert key not in roles
                    continue
                played += 1
                assert (
                    int(roles[key]["team_id"]) == int(games[key]["team_id"]) == box[side]["teamId"]
                )
                assert roles[key]["starter_position_raw"] == p["position"]
                assert int(roles[key]["starter_flag"]) == bool(p["position"])
                starters += bool(p["position"])
            assert starters == 5
    assert (played, dnp) == (1142, 221)

    # The Traditional role sources predate corrected assists in one game and
    # disagree on overtime allocations in another. Retain the player log values.
    assert games["0022601218", 203076]["ast"] == "6"
    assert games["0022601218", 1642273]["ast"] == "3"
    seconds = {1630530: 2031.3, 1642274: 1194.4, 1630570: 838.7, 1630224: 1882.6}
    for pid, actual in seconds.items():
        assert float(games["0022601219", pid]["minutes"]) * 60 == pytest.approx(actual)
