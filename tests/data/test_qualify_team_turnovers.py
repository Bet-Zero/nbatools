"""Independent full-team versus credited turnover evidence checks."""

import csv
import hashlib
import json
from collections import Counter
from fractions import Fraction

import pandas as pd
import pytest

from tools.qualify_team_turnovers import (
    CAPTURES,
    PROOF,
    RECEIPT_SHA256,
    SLICE,
    SOURCE,
    SUFFIX,
    TABLE,
    _ratios,
    checked_counts,
    qualify,
    stage_inputs,
)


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
    assert len(rows) == len(records) == 710
    return rows


@pytest.mark.needs_data
def test_full_counts_never_replace_the_credited_finder_or_corrected_players(restored_data):
    proof = restored_data / PROOF
    table = restored_data / TABLE
    if not proof.exists():
        assert not table.exists() and not (restored_data / SOURCE).exists()
        return
    metadata = json.loads(proof.read_text())
    assert metadata["receipt_sha256"] == RECEIPT_SHA256
    receipt = restored_data / SLICE / "receipt.json"
    if hashlib.sha256(receipt.read_bytes()).hexdigest() != RECEIPT_SHA256:
        # A later daily generation may retain inactive evidence. It cannot
        # satisfy the hash that authorized these rows.
        assert metadata["dependencies"][f"{SLICE}/receipt.json"] == RECEIPT_SHA256
        return
    assert json.loads(receipt.read_text())["unqualified_metrics"] == {"team_game_stats": ["tov"]}
    assert len(metadata["dependencies"]) == 10
    for name, sha in metadata["dependencies"].items():
        assert hashlib.sha256((restored_data / name).read_bytes()).hexdigest() == sha
    raw = {}
    for name, (_, sha) in CAPTURES.items():
        payload = (restored_data / SOURCE / f"{name}.json").read_bytes()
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
    assert len(result) == 710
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
    assert Counter(int(row["team_only_tov"]) for row in result) == {
        0: 318,
        1: 262,
        2: 99,
        3: 26,
        4: 4,
        5: 1,
    }
    assert sum(int(row["tov"]) for row in result) == 10729
    assert sum(player_counts.values()) == 10170
    mem = ("0022600302", 1610612763)
    assert (base[mem]["TOV"], player_counts[mem]) == (14, 13)
    chi = ("0022600299", 1610612741)
    assert (base[chi]["DREB"], base[chi]["REB"]) == (33, 41)
    assert (teams[chi]["dreb"], teams[chi]["reb"]) == ("34", "42")

    # Replay from unchanged originals, then challenge the protected identities
    # without changing any aggregate. The scorer receipts must still reject it.
    def frame(name):
        return pd.read_csv(data(name), dtype={"game_id": str})

    args = [
        raw,
        frame("team_game_stats"),
        frame("player_game_stats"),
        frame("team_game_advanced"),
        frame("team_season_advanced"),
    ]
    replay, _ = checked_counts(*args)
    assert replay.to_csv(index=False).encode() == table.read_bytes()
    players = args[2]
    side = players.game_id.eq(mem[0]) & players.team_id.eq(mem[1])
    players.loc[side & players.player_id.eq(1629660), "tov"] -= 1
    players.loc[players[side & players.player_id.ne(1629660)].index[0], "tov"] += 1
    with pytest.raises(ValueError, match="correction"):
        checked_counts(*args)
