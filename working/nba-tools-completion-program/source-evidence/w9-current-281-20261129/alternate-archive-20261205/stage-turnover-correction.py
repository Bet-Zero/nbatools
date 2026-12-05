"""Stage the two scorer-backed whole-game turnover corrections on fresh local copies."""

import argparse
import json
from contextlib import chdir
from hashlib import sha256
from pathlib import Path

import pandas as pd

from nbatools.commands.pipeline import (
    build_player_game_features,
    build_team_game_features,
    pull_games,
    pull_player_game_stats,
    pull_schedule,
    pull_team_game_stats,
)
from nbatools.commands.pipeline.validate_raw import validate_team_game_stats_df
from tools.cloud_refresh import _retained_core_frames
from tools.readiness_refresh import KIND, SEASON

FIELDS = "2026-27_regular_season.csv"
GAME = "0022600114"
TEAM, PLAYER = 1610612753, 1630591
APPROVED_ORIGINAL_HASHES = {
    "schedule": "21cbba80d3bc0ec584ec4f00feecd7ca77f29722d22a5869b878fd1bbbe1366b",
    "finder": "a579b816ebbe4316375a0715444977f4b283d9158337d4bf4c30320070c9db8b",
    "players": "fd58b9fafe56ad4ab0379872649ecbba4b810e1d31084c61a9135ed1d04cd043",
}
BOOK = "e8564b99f2458fa2867107dcf215f5d6b376a1557fed31090f140d91d3f55518"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stages(root, schedule, teams, players):
    root.mkdir(parents=True, exist_ok=False)
    with chdir(root):
        pull_games.run(SEASON, KIND, raw_frame=teams)
        pull_schedule.run(SEASON, KIND, official_original=schedule)
        pull_team_game_stats.run(SEASON, KIND, raw_frame=teams)
        pull_player_game_stats.run(SEASON, KIND, raw_frame=players)
        games = pd.read_csv(Path("data/raw/games", FIELDS))
        validate_team_game_stats_df(
            pd.read_csv(Path("data/raw/team_game_stats", FIELDS)), games=games
        )
        build_team_game_features.run(SEASON, KIND)
        build_player_game_features.run(SEASON, KIND)


def stage(root, work, proof_path):
    proof_raw = proof_path.read_bytes()
    proof = json.loads(proof_raw)
    game_proof = proof["qualified_games"][GAME]
    (book_row,) = game_proof["reconciled_fields"]
    require(
        game_proof["original_sha256"] == BOOK
        and (book_row["team_id"], book_row["player_id"], book_row["field"]) == (TEAM, PLAYER, "TOV")
        and book_row["official_scorer_box"] == 5
        and proof["linked_orlando_player_attributed_tov"] == 16,
        "Unqualified whole-game correction receipt",
    )
    originals = {}
    for name, digest in APPROVED_ORIGINAL_HASHES.items():
        content = (root / f"incumbent-{name}.json").read_bytes()
        require(sha256(content).hexdigest() == digest, "Exact original for correction has changed")
        originals[name] = content
    teams, players = _retained_core_frames(SEASON, originals["finder"], originals["players"])
    stages(work / "before", originals["schedule"], teams, players)
    pair = teams.GAME_ID.eq(GAME) & teams.TEAM_ID.eq(TEAM)
    side = players.GAME_ID.eq(GAME) & players.TEAM_ID.eq(TEAM)
    player = side & players.PLAYER_ID.eq(PLAYER)
    require(
        teams.loc[pair, "TOV"].item() == 15
        and players.loc[side, "TOV"].sum() == 15
        and players.loc[player, "TOV"].item() == 4,
        "Prior turnover values differ",
    )
    teams.loc[pair, "TOV"] = 16
    players.loc[player, "TOV"] = 5
    require(players.loc[side, "TOV"].sum() == 16, "Corrected team/player statistical bases differ")
    stages(work / "after", originals["schedule"], teams, players)
    outputs = {}
    for family, id_column, key, before, after in (
        ("team_game_stats", "team_id", TEAM, 15, 16),
        ("player_game_stats", "player_id", PLAYER, 4, 5),
    ):
        rel = Path("data/raw", family, FIELDS)
        start_path, finish_path = work / "before" / rel, work / "after" / rel
        start, finish = pd.read_csv(start_path), pd.read_csv(finish_path)
        target = start.game_id.eq(int(GAME)) & start[id_column].eq(key)
        require(
            start.loc[target, "tov"].item() == before and finish.loc[target, "tov"].item() == after,
            "Normalized turnover value differs",
        )
        start.loc[target, "tov"] = after
        pd.testing.assert_frame_equal(start, finish)
        outputs[family] = {
            "before": before,
            "after": after,
            "row_count": len(finish),
            "input_sha256": sha256(start_path.read_bytes()).hexdigest(),
            "corrected_sha256": sha256(finish_path.read_bytes()).hexdigest(),
        }
    for family in ("team_game_features", "player_game_features"):
        path = work / "after/data/processed" / family / FIELDS
        outputs[family] = {"rebuilt_sha256": sha256(path.read_bytes()).hexdigest()}
    return {
        "game_id": GAME,
        "team_id": TEAM,
        "player_id": PLAYER,
        "statistical_basis": "player-attributed turnovers, excluding team-only events",
        "original_gamebook_sha256": BOOK,
        "corroboration_receipt_sha256": sha256(proof_raw).hexdigest(),
        "exact_input_sha256": APPROVED_ORIGINAL_HASHES,
        "outputs": outputs,
        "dependent_period_windows_requiring_requalification": ["quarter:4", "half:second"],
        "canonical_period_rows_admitted": 0,
        "production_writes": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("cross_archive_receipt", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    receipt = stage(args.originals.resolve(), args.work.resolve(), args.cross_archive_receipt)
    args.output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
