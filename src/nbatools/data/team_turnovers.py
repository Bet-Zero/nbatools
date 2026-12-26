"""Read separately qualified whole-team turnovers without changing player credits."""

import hashlib
import json

import pandas as pd

from nbatools.data.data_source import DataSourceError, data_exists
from nbatools.data.qualified_slices import directory
from nbatools.data.verified import verify


def _counts(receipt, teams, players, table, proof):
    keys = ["game_id", "team_id"]
    fields = [*keys, "season", "season_type", "game_date", "team_abbr", "opponent_team_id", "wl"]
    if (
        proof["through"] != receipt["through"]
        or proof["source_as_of"] != receipt["source_as_of"]
        or len(table) != proof["rows"]
        or len(teams) != len(table)
        or table.duplicated(keys).any()
        or players.tov.isna().any()
    ):
        raise ValueError("Unmatched turnover coverage")
    ordered = table.set_index(fields).reindex(pd.MultiIndex.from_frame(teams[fields]))
    ordered.index = teams.index
    columns = ["tov", "player_tov", "team_only_tov"]
    counts = ordered[columns]
    credits = players.groupby(keys).tov.sum().reindex(pd.MultiIndex.from_frame(teams[keys]))
    if (
        not (counts.ge(0) & counts.mod(1).eq(0)).all().all()
        or not (counts.tov == counts.player_tov + counts.team_only_tov).all()
        or not counts.player_tov.eq(teams.tov).all()
        or not (counts.player_tov.to_numpy() == credits.to_numpy()).all()
        or list(counts.sum()) != [proof["total_tov"], proof["player_tov"], proof["team_only_tov"]]
    ):
        raise ValueError("Unreconciled turnover counts")
    return counts.tov.astype(int)


def approved_turnovers(season, kind, receipt, teams, players):
    """A new receipt invalidates this layer even if only the schedule changed."""
    folder = directory(season, kind)
    suffix = folder.name
    path = f"metadata/team-turnovers/{suffix}.json"
    table = f"raw/team_game_turnovers/{suffix}.csv"
    receipt_path = f"{folder}/receipt.json"
    source = f"raw/team_turnover_sources/{suffix}"
    required = {
        receipt_path,
        table,
        *(f"{source}/{name}.json" for name in ("base", "advanced", "season", "traditional")),
        *(
            f"{folder}/raw/{name}/{suffix}.csv"
            for name in (
                "team_game_stats",
                "player_game_stats",
                "team_game_advanced",
                "team_season_advanced",
            )
        ),
    }
    try:
        if not data_exists(path):
            return None
        proof = json.loads(verify(path).read_bytes())
        if "recovery" in receipt or "recovery" in proof:
            ledger = json.dumps(proof["recovery"], sort_keys=True, allow_nan=False).encode()
            if hashlib.sha256(ledger).hexdigest() != receipt["recovery"]["digest"]:
                return None
        dependencies = proof["dependencies"]
        if (
            proof["schema_version"] != 1
            or not isinstance(dependencies, dict)
            or set(dependencies) != required
            or not all(isinstance(sha, str) and len(sha) == 64 for sha in dependencies.values())
            or proof["receipt_sha256"] != dependencies[receipt_path]
        ):
            return None
        # The logical observations and their source bytes must coexist in this
        # exact generation. Check once per player-season cache fill.
        bound = {k: verify(k, expected_sha256=dependencies[k]) for k in required}
        if json.loads(bound[receipt_path].read_bytes()) != receipt:
            return None
        evidence = pd.read_csv(bound[table], dtype={"game_id": str}, parse_dates=["game_date"])
        return _counts(receipt, teams, players, evidence, proof)
    except (DataSourceError, OSError, KeyError, ValueError, TypeError):
        # The original restriction remains. Independent box scores stay usable.
        return None
