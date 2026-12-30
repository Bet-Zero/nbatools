"""Independent full-team versus credited turnover evidence checks."""

import csv
import hashlib
import json
import shutil
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
from fractions import Fraction

import pandas as pd
import pytest

from tools.cloud_nba_archive import MIRROR
from tools.qualify_team_turnovers import (
    CAPTURES,
    PROOF,
    RECEIPT,
    RECEIPT_SHA256,
    REVISION,
    SLICE,
    SOURCE,
    SUFFIX,
    TABLE,
    _check_rebounds,
    _ratios,
    _rebound_evidence,
    checked_counts,
    qualify,
    renew_daily,
    stage_inputs,
)


@pytest.mark.parametrize("home", [True, False])
def test_stale_base_rebound_needs_the_same_exact_player_side_and_source(home):
    game, team, person = "0022600876", 11, 91
    stats = dict(reboundsDefensive=4, reboundsTotal=7, minutes="PT13M")
    side = dict(
        teamId=team,
        statistics=dict(reboundsDefensive=28, reboundsTotal=40, points=114),
        players=[dict(personId=person, statistics=stats)],
    )
    opponent = dict(teamId=12)
    first, second = (side, opponent) if home else (opponent, side)
    box = dict(
        gameId=game,
        homeTeam=first,
        awayTeam=second,
        homeTeamId=first["teamId"],
        awayTeamId=second["teamId"],
    )
    data = json.dumps(dict(boxScoreTraditional=box)).encode()
    path = f"boxscoretraditionalv3/2027/{game}.json"
    revision = "a" * 40
    source = dict(
        bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        url=f"https://raw.githubusercontent.com/{MIRROR}/{revision}/nba_stats/json/{path}",
    )
    changes = [
        dict(key=(game, team, person), field=field, kept=n, archive=n - 1, source=source)
        for field, n in [("DREB", 4), ("REB", 7)]
    ]
    report = dict(exact_boxes={game: source}, source_reconciliations=changes)
    read = {path: data}.__getitem__
    evidence = _rebound_evidence(report, read, revision)
    assert evidence[0]["box_sha256"] == source["sha256"]
    teams = pd.DataFrame(
        [dict(pts=114, opponent_team_id=12, is_home=home, dreb=28, reb=40)],
        index=pd.MultiIndex.from_tuples([(game, team)]),
    )
    players = pd.DataFrame(
        dict(dreb=[4, 24], reb=[7, 33]),
        index=pd.MultiIndex.from_tuples([(game, team, person), (game, team, 92)]),
    )
    base = teams.assign(dreb=27, reb=39)
    _check_rebounds(base, teams, players, evidence)
    _check_rebounds(teams, teams, players, [])
    for wrong in (
        [],
        evidence * 2,
        [dict(evidence[0], player_id=92)],
        [dict(evidence[0], pts=115)],
        [dict(evidence[0], is_home=not home)],
    ):
        with pytest.raises(ValueError, match="rebound discrepancy"):
            _check_rebounds(base, teams, players, wrong)
    for wrong in (base.assign(reb=38), base.assign(dreb=28), base.assign(dreb=29, reb=41)):
        with pytest.raises(ValueError, match="rebound discrepancy"):
            _check_rebounds(wrong, teams, players, evidence)
    with pytest.raises(ValueError, match="rebound discrepancy"):
        _check_rebounds(base, teams, players.assign(reb=[7, 32]), evidence)
    with pytest.raises(ValueError, match="Traditional evidence"):
        _rebound_evidence(report, read, "b" * 40)
    with pytest.raises(ValueError, match="Traditional evidence"):
        _rebound_evidence(report, lambda _: data + b" ", revision)
    for update in (dict(key=(game, team, 92)), dict(field="DREB"), dict(archive=4)):
        altered = deepcopy(report)
        altered["source_reconciliations"][1].update(update)
        assert not _rebound_evidence(altered, read, revision)
    changes[0].update(kept=5, archive=4)
    with pytest.raises(ValueError, match="different player"):
        _rebound_evidence(report, read, revision)


def test_both_published_ratios_must_identify_the_same_integer():
    row = pd.DataFrame([dict(tm_tov_pct=0.149, ast_to=1.57)])
    tov, ast, poss = map(pd.Series, ([14], [22], [94]))
    _ratios(row, tov, ast, poss, unique=True)
    for incompatible in (row.assign(ast_to=1.69), row.assign(tm_tov_pct=0.138)):
        with pytest.raises(ValueError, match="ratios"):
            _ratios(incompatible, tov, ast, poss, unique=True)
    with pytest.raises(ValueError, match="ratios"):
        _ratios(row, tov - 1, ast, poss, unique=True)
    with pytest.raises(ValueError, match="competing"):
        _ratios(row.assign(tm_tov_pct=0.007), tov, ast, poss * 0 + 2000, unique=True)


def test_require_exact_predecessor_and_original_receipt(tmp_path):
    with pytest.raises(ValueError, match="predecessor"):
        qualify(tmp_path, "0" * 64, tmp_path / "destination", tmp_path)
    assert not (tmp_path / "destination").exists()
    (tmp_path / SLICE).mkdir(parents=True)
    (tmp_path / SLICE / "receipt.json").write_text("{}")
    with pytest.raises(ValueError, match="exact qualified receipt"):
        stage_inputs(tmp_path, tmp_path)


def original(raw, name):
    header = raw[name]["resultSets"][0]["headers"]
    records = [dict(zip(header, r)) for r in raw[name]["resultSets"][0]["rowSet"]]
    rows = {(r["GAME_ID"], r["TEAM_ID"]): r for r in records}
    assert len(rows) == len(records)
    return rows


def replay_tables(raw, metadata, receipt):
    """Independently reproduce the verified cross-check view. Never edit TOV or POSS."""
    if "recovery" not in receipt and "recovery" not in metadata:
        return raw
    ledger = metadata["recovery"]
    bound = receipt["recovery"]
    assert (
        hashlib.sha256(json.dumps(ledger, sort_keys=True, allow_nan=False).encode()).hexdigest()
        == bound["digest"]
    )
    assert (
        ledger["games"] == bound["games"]
        and ledger["revision"] == receipt["current_inputs"]["revision"]
    )
    result = deepcopy(raw)
    for change in ledger["changes"]:
        name, key, field = change["source"], change["key"], change["field"]
        if name in {"bio", "players"}:
            continue
        assert name in {"base", "advanced", "season"}
        assert (
            field
            in "MIN PTS FGM FGA FG3M FG3A FTM FTA OREB DREB REB AST STL BLK PF FG_PCT FG3_PCT FT_PCT".split()
            if name == "base"
            else field == "PACE"
        )
        keys = ["TEAM_ID"] if name == "season" else ["GAME_ID", "TEAM_ID"]
        if name != "season":
            assert key[0] in bound["games"]
        table = result[name]["resultSets"][0]
        headers = table["headers"]
        (row,) = [r for r in table["rowSet"] if [r[headers.index(c)] for c in keys] == key]
        assert row[headers.index(field)] == change["observed"]
        row[headers.index(field)] = change["corrected"]
    return result


@pytest.mark.needs_data
def test_full_counts_never_replace_the_credited_finder_or_corrected_players(restored_data):
    proof = restored_data / PROOF
    table = restored_data / TABLE
    if not proof.exists():
        assert not table.exists() and not (restored_data / SOURCE).exists()
        return
    metadata = json.loads(proof.read_text())
    receipt = restored_data / RECEIPT
    receipt_sha = hashlib.sha256(receipt.read_bytes()).hexdigest()
    assert metadata["receipt_sha256"] == metadata["dependencies"][RECEIPT]
    if receipt_sha != metadata["receipt_sha256"]:
        # Legacy daily runs retained the inactive original proof. Require it to
        # be exactly the original and incapable of serving this changed receipt.
        assert metadata["receipt_sha256"] == RECEIPT_SHA256 != receipt_sha
        return
    pinned = receipt_sha == RECEIPT_SHA256
    assert json.loads(receipt.read_text())["unqualified_metrics"] == {"team_game_stats": ["tov"]}
    assert len(metadata["dependencies"]) == 10
    for name, sha in metadata["dependencies"].items():
        assert hashlib.sha256((restored_data / name).read_bytes()).hexdigest() == sha
    raw = {}
    for name, (_, sha) in CAPTURES.items():
        payload = (restored_data / SOURCE / f"{name}.json").read_bytes()
        if pinned:
            assert hashlib.sha256(payload).hexdigest() == sha
        raw[name] = json.loads(payload)
    base = original(raw, "base")
    advanced = original(raw, "advanced")

    def key(item):
        return item["game_id"], int(item["team_id"])

    def data(name):
        return restored_data / SLICE / f"raw/{name}/{SUFFIX}.csv"

    with data("team_game_stats").open() as stream:
        teams = {key(row): row for row in csv.DictReader(stream)}
    with data("player_game_stats").open() as stream:
        people = list(csv.DictReader(stream))
    player_counts = Counter()
    credited = {}
    for player in people:
        player_counts[key(player)] += int(player["tov"])
        credited[player["game_id"], int(player["player_id"])] = int(player["tov"])
    assert credited["0022600302", 1629660] == 3
    assert credited["0022600330", 1642383] == 2
    with table.open() as stream:
        result = list(csv.DictReader(stream))
    assert len(result) == len(teams) == metadata["rows"]
    assert (
        {key(row) for row in result}
        == teams.keys()
        == player_counts.keys()
        == base.keys()
        == advanced.keys()
    )
    for row in result:
        side = key(row)
        count = int(row["tov"])
        assert count == base[side]["TOV"]
        assert int(row["player_tov"]) == player_counts[side] == int(teams[side]["tov"])
        assert count - player_counts[side] == int(row["team_only_tov"]) >= 0
        assert abs(
            Fraction(count, int(advanced[side]["POSS"]))
            - Fraction(str(advanced[side]["TM_TOV_PCT"]))
        ) <= Fraction(1, 2000)
        assert abs(
            Fraction(int(teams[side]["ast"]), count) - Fraction(str(advanced[side]["AST_TO"]))
        ) <= Fraction(1, 200)
    assert sum(int(row["tov"]) for row in result) == metadata["total_tov"]
    assert sum(player_counts.values()) == metadata["player_tov"]
    assert sum(int(row["team_only_tov"]) for row in result) == metadata["team_only_tov"]
    if pinned:
        assert len(result) == 710
        assert Counter(int(row["team_only_tov"]) for row in result) == {
            0: 318,
            1: 262,
            2: 99,
            3: 26,
            4: 4,
            5: 1,
        }
        assert metadata["total_tov"] == 10729
        assert metadata["player_tov"] == 10170
    mem = ("0022600302", 1610612763)
    assert (base[mem]["TOV"], player_counts[mem]) == (14, 13)
    chi = ("0022600299", 1610612741)
    if pinned:
        assert (base[chi]["DREB"], base[chi]["REB"]) == (33, 41)
    assert (teams[chi]["dreb"], teams[chi]["reb"]) == ("34", "42")

    # Replay from unchanged originals, then challenge the protected identities
    # without changing any aggregate. The scorer receipts must still reject it.
    def frame(name):
        return pd.read_csv(data(name), dtype={"game_id": str})

    args = [
        replay_tables(raw, metadata, json.loads(receipt.read_bytes())),
        frame("team_game_stats"),
        frame("player_game_stats"),
        frame("team_game_advanced"),
        frame("team_season_advanced"),
    ]
    rebounds = metadata.get("rebound_reconciliations", [])
    replay, _ = checked_counts(*args, rebounds=rebounds)
    assert replay.to_csv(index=False).encode() == table.read_bytes()
    players = args[2]
    side = players.game_id.eq(mem[0]) & players.team_id.eq(mem[1])
    players.loc[side & players.player_id.eq(1629660), "tov"] -= 1
    players.loc[players[side & players.player_id.ne(1629660)].index[0], "tov"] += 1
    with pytest.raises(ValueError, match="correction"):
        checked_counts(*args, rebounds=rebounds)


def test_turnover_renewal_rejects_an_unregistered_or_shared_target_before_reading(tmp_path):
    def unavailable(_):
        pytest.fail("Unexpected acquisition")

    with pytest.raises(ValueError, match="revision"):
        renew_daily(tmp_path, tmp_path, unavailable, "main")
    with pytest.raises(ValueError, match="private copy"):
        renew_daily(tmp_path, tmp_path, unavailable, "a" * 40)
    (tmp_path / TABLE).parent.mkdir(parents=True)
    (tmp_path / TABLE).write_bytes(b"untouched")
    with pytest.raises(ValueError, match="private copy"):
        renew_daily(tmp_path, tmp_path, unavailable, "a" * 40)
    assert (tmp_path / TABLE).read_bytes() == b"untouched"


@pytest.mark.needs_data
def test_daily_turnovers_use_fresh_ratios_and_keep_player_credits(restored_data, tmp_path):
    """Simulate a late correction of a team-only turnover in an isolated copy."""
    if not (restored_data / PROOF).exists():
        assert not (restored_data / TABLE).exists()
        return
    old = json.loads((restored_data / PROOF).read_bytes())
    stage = tmp_path / "stage"
    tables = ["team_game_stats", "player_game_stats", "team_game_advanced", "team_season_advanced"]
    for path in [
        PROOF,
        RECEIPT,
        TABLE,
        *(f"{SLICE}/raw/{name}/{SUFFIX}.csv" for name in tables),
        *(f"{SOURCE}/{name}.json" for name in CAPTURES),
    ]:
        (stage / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(restored_data / path, stage / path)
    if old["receipt_sha256"] == RECEIPT_SHA256:
        originals = {
            remote: (stage / SOURCE / f"{name}.json").read_bytes()
            for name, (remote, _) in CAPTURES.items()
        }
        renew_daily(stage, restored_data, originals.__getitem__, REVISION)
        assert (stage / PROOF).read_bytes() == (restored_data / PROOF).read_bytes()
    receipt = json.loads((stage / RECEIPT).read_bytes())
    later = datetime.fromisoformat(receipt["observed_at"]) + timedelta(minutes=1)
    receipt["observed_at"] = receipt["source_as_of"] = later.isoformat()
    (stage / RECEIPT).write_text(json.dumps(receipt))
    raw = {name: json.loads((stage / SOURCE / f"{name}.json").read_bytes()) for name in CAPTURES}
    revision = "a" * 40

    def read(remote):
        name = next(key for key, (path, _) in CAPTURES.items() if path == remote)
        return json.dumps(raw[name], separators=(",", ":")).encode()

    # Simulate the later official feed catching up before changing team-only credit.
    raw = replay_tables(raw, old, receipt)
    base, game, summary = (raw[name]["resultSets"][0] for name in ("base", "advanced", "season"))
    headers = base["headers"]
    # This simulated revision has no new Traditional captures. Require a stop
    # before simulating a Base feed which has caught up to the credited players.
    for credit in old.get("rebound_reconciliations", []):
        row = next(
            r
            for r in base["rowSet"]
            if r[headers.index("GAME_ID")] == credit["game_id"]
            and r[headers.index("TEAM_ID")] == credit["team_id"]
        )
        if row[headers.index("REB")] != credit["reb"]:
            with pytest.raises(ValueError, match="rebound discrepancy"):
                renew_daily(stage, restored_data, read, revision)
        for field in ("DREB", "REB"):
            row[headers.index(field)] = credit[field.lower()]
    headers.append("SCHEMA_DRIFT")
    with pytest.raises(ValueError, match="schema"):
        renew_daily(stage, restored_data, read, revision)
    headers.pop()
    missing = base["rowSet"].pop()
    with pytest.raises(ValueError, match="sides"):
        renew_daily(stage, restored_data, read, revision)
    base["rowSet"].append(missing)

    # Add one team-only turnover outside the independently corroborated Dec 4 subset.
    side = next(r for r in base["rowSet"] if r[headers.index("GAME_DATE")][:10] > "2026-12-04")
    side[headers.index("TOV")] += 1
    with pytest.raises(ValueError, match="Unrecognized"):
        renew_daily(stage, restored_data, read, REVISION)
    with pytest.raises(ValueError, match="ratios"):
        renew_daily(stage, restored_data, read, revision)
    for path in (PROOF, TABLE, f"{SOURCE}/base.json"):
        assert (stage / path).read_bytes() == (restored_data / path).read_bytes()

    # Independently update the game and season rate evidence for the same side.
    team_id = side[headers.index("TEAM_ID")]
    game_id = side[headers.index("GAME_ID")]
    team = [r for r in base["rowSet"] if r[headers.index("TEAM_ID")] == team_id]
    for source, rows in [(game, [side]), (summary, team)]:
        keys = source["headers"]
        row = next(
            r
            for r in source["rowSet"]
            if r[keys.index("TEAM_ID")] == team_id
            and ("GAME_ID" not in keys or r[keys.index("GAME_ID")] == game_id)
        )
        count = sum(r[headers.index("TOV")] for r in rows)
        assists = sum(r[headers.index("AST")] for r in rows)
        row[keys.index("TM_TOV_PCT")] = round(count / row[keys.index("POSS")], 3)
        row[keys.index("AST_TO")] = round(assists / count, 2)

    assert renew_daily(stage, restored_data, read, revision) == dict(
        rows=old["rows"],
        total_tov=old["total_tov"] + 1,
        player_tov=old["player_tov"],
        team_only_tov=old["team_only_tov"] + 1,
    )
    with (stage / TABLE).open("rb") as current, (restored_data / TABLE).open("rb") as previous:
        assert current.readline() == previous.readline()
    new = json.loads((stage / PROOF).read_bytes())
    assert new["receipt_sha256"] != old["receipt_sha256"]
    assert new["source_as_of"] == later.isoformat()
    assert all(f"/{revision}/" in url for url in new["sources"].values())
    assert new["scorer"] == old["scorer"]
    for key, expected in new["dependencies"].items():
        assert hashlib.sha256((stage / key).read_bytes()).hexdigest() == expected
        assert (
            hashlib.sha256((restored_data / key).read_bytes()).hexdigest()
            == old["dependencies"][key]
        )
