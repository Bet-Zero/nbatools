"""Qualify full team turnovers in a new immutable layer, never in the Finder files.

Offline replay: python -m tools.qualify_team_turnovers --base GENERATION_DIR
--manifest-sha256 SHA --work NEW_DIR --captures DIR. The four compact captures
must come from the same pinned archive revision as the current game context.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from pypdf import PdfReader

from nbatools.data.validation.source_invariants import validate_team_game_pair_invariants
from nbatools.pipeline.local_snapshot import digest
from nbatools.pipeline.season_context import SIDE, _keys, normalize_advanced, validate_advanced
from nbatools.pipeline.structured_participation import _table
from tools.cloud_nba_archive import MIRROR
from tools.qualify_optional import REVISION, qualify_layer, write
from tools.season_rollover_source_stats import _scoped

SEASON, KIND = "2026-27", "Regular Season"
SUFFIX = "2026-27_regular_season"
SLICE = f"qualified_slices/{SUFFIX}"
SOURCE = f"raw/team_turnover_sources/{SUFFIX}"
TABLE = f"raw/team_game_turnovers/{SUFFIX}.csv"
PROOF = f"metadata/team-turnovers/{SUFFIX}.json"
BASE_SHA256 = "5079408c5b2d7c04b8ab39edd5389646db450c24af020f538d7af6c03cc3e7ba"
RECEIPT_SHA256 = "57af3cbea681a3dc77fe3c1f10dfc4d83a4d4d9cea658e76de964b7e99fe5d8a"
CAPTURES = {
    "base": (
        "teamgamelogs/2027/regular-season_base_totals.json",
        "3a453aec51e5d5f46857dd76fecbce31dc0d80e86780bfda10c17585ee0ac1aa",
    ),
    "advanced": (
        "teamgamelogs/2027/regular-season_advanced_totals.json",
        "ee42f36b68e70dfbef83b7b26442131da9149603dbde725917cf01bd74040b86",
    ),
    "season": (
        "leaguedashteamstats/2027/regular-season_advanced_pergame.json",
        "fa870a5dd5a8aacb516a6c92fbeee3e44aade0fbef5e48d74de02a0c722d5cda",
    ),
    "traditional": (
        "boxscoretraditionalv3/2027/0022600299.json",
        "838b78b56808ed8dd8bd5346dcce3cfd3a09302cc092c41f8d5bc14a5b4f9ce5",
    ),
}
# Archived Dec 4 alternate TeamGameLogs Base. All 654 sorted GAME_ID,TEAM_ID,TOV
# tuples are an independent historical check, not a source for new side counts.
ALTERNATE = {
    "through": "2026-12-04",
    "rows": 654,
    "archive_sha256": "68689ef269922083069cd49ab6485febf3261245789426fdc7f85daf7be3e594",
    "member": "alternate/alternate-team-base.json.gz",
    "original_sha256": "340cd16c191d2410282e0255ba4ee4b4a554579ea6d9365731417f5cd8338f14",
    "counts_sha256": "db6291a2364294c5698b18d78a5cc1db02f4eebe4ffdf50814d69802d2bdce26",
}
BOOKS = Path(__file__).resolve().parents[1] / "data/reference/sources/w9-refresh-327"
CORRECTIONS = "103a34685e7f2d6f98e18b85218c7a4c516ba0d46f3e7e91c6ce93b3951ac4d0"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _ratios(source, tov, ast, poss, *, unique):
    """Verify published fractions at their precision. Never infer the served count."""
    pct = (1000 * source.tm_tov_pct).round()
    ratio = (100 * source.ast_to).round()

    def turnover_match(n):
        return (1000 * n - pct * poss).abs() * 2 <= poss

    def assist_match(n):
        return (100 * ast - ratio * n).abs() * 2 <= n

    _require(
        tov.gt(0).all()
        and tov.mod(1).eq(0).all()
        and poss.gt(0).all()
        and (1000 * source.tm_tov_pct - pct).abs().le(1e-8).all()
        and (100 * source.ast_to - ratio).abs().le(1e-8).all()
        and turnover_match(tov).all()
        and assist_match(tov).all(),
        "Direct turnovers disagree with possession or assist ratios",
    )
    if unique:
        for delta in (-1, 1):
            _require(
                not (turnover_match(tov + delta) | assist_match(tov + delta)).any(),
                "Rounded game ratios allow competing turnover counts",
            )


def _scorer_checks(teams, players):
    """Re-read the two approved scorer books, including both TO and TOT TO lines."""
    path = BOOKS / "player-turnover-corrections.json"
    _require(digest(path) == CORRECTIONS, "Unrecognized scorer corrections")
    correction = json.loads(path.read_bytes())
    path = BOOKS / correction["original_zip"]
    _require(digest(path) == correction["original_sha256"], "Changed official scorer books")
    with ZipFile(path) as originals:
        for row in correction["player_turnovers"]:
            gid = row["game_id"]
            pdf = originals.read(row["pdf_member"])
            _require(hashlib.sha256(pdf).hexdigest() == row["pdf_sha256"], "Scorer book changed")
            page = PdfReader(io.BytesIO(pdf)).pages[0].extract_text(extraction_mode="layout")
            lines = [" ".join(line.split()) for line in page.splitlines()]
            totals = [line.split() for line in lines if line.startswith("240:00 ")]
            inclusive = re.findall(r"TOT TO:\s*(\d+)", page)
            sides = teams.loc[gid].sort_values("is_home")
            _require(
                len(inclusive) == len(totals) == len(sides) == 2,
                "Incomplete official scorer totals",
            )
            for side, counts, full in zip(sides.itertuples(), totals, inclusive):
                _require(
                    (side.pts, side.player_tov, side.tov)
                    == (int(counts[-1]), int(counts[-4]), int(full)),
                    "Official scorer distinguishes credited and full team turnovers",
                )
            key = (gid, row["team_id"], row["player_id"])
            _require(players.at[key, "tov"] == row["new"], "Approved player correction differs")
    return dict(corrections_sha256=CORRECTIONS, books_sha256=correction["original_sha256"])


def _compare_base(base, teams, exact):
    # This one reviewed non-turnover discrepancy is corroborated by the retained
    # Traditional box. Never project Base rebounds into the existing team table.
    side = exact["boxScoreTraditional"]["homeTeam"]
    key = (exact["boxScoreTraditional"]["gameId"], side["teamId"])
    for field, source_key in (("dreb", "reboundsDefensive"), ("reb", "reboundsTotal")):
        bad = base[field].ne(teams[field])
        _require(
            list(base.index[bad]) == [key]
            and teams.at[key, field] == side["statistics"][source_key],
            "Unexpected Base rebound discrepancy",
        )
    fields = "pts fgm fga fg3m fg3a ftm fta oreb ast stl blk pf plus_minus wl".split()
    _require(
        base[fields].eq(teams[fields]).all().all()
        and base.team_abbreviation.eq(teams.team_abbr).all()
        and base.game_date.str[:10].eq(teams.game_date).all(),
        "Base disagrees with paired final boxes",
    )


def checked_counts(raw, teams, players, advanced, season):
    validate_team_game_pair_invariants(teams)
    logs = {}
    for name in ("base", "advanced"):
        _scoped(
            raw[name],
            dict(
                LeagueID="00",
                SeasonYear=SEASON,
                SeasonType=KIND,
                PerMode="Totals",
                MeasureType=name.title(),
            ),
        )
        frame = _table(raw[name], "TeamGameLogs")
        _require(frame.SEASON_YEAR.eq(SEASON).all(), "Wrong game-log season")
        logs[name] = _keys(frame.rename(columns=str.lower), SIDE)
    _scoped(
        raw["season"],
        dict(
            LeagueID="00", Season=SEASON, SeasonType=KIND, PerMode="PerGame", MeasureType="Advanced"
        ),
    )
    summary = _keys(
        _table(raw["season"], "LeagueDashTeamStats").rename(columns=str.lower), ["team_id"]
    )
    original = normalize_advanced(_table(raw["advanced"], "TeamGameLogs"), SEASON, KIND)
    _require(
        _keys(original, SIDE).equals(_keys(advanced, SIDE)), "Different qualified possession source"
    )
    validate_advanced(original, teams, season_totals=season)
    result = _keys(teams, SIDE).copy()
    base, game = logs["base"], logs["advanced"]
    _require(
        base.index.equals(result.index)
        and base["min"].eq(game["min"]).all()
        and base.matchup.eq(game.matchup).all(),
        "Missing or mismatched Base game sides",
    )
    _compare_base(base, result, raw["traditional"])
    people = _keys(players, [*SIDE, "player_id"])
    credited = people.groupby(level=SIDE)[["tov", "ast"]].sum()
    _require(
        credited.index.equals(result.index)
        and credited.eq(result[["tov", "ast"]]).all().all()
        and base.tov.ge(credited.tov).all(),
        "Invalid credited turnover or assist basis",
    )
    _ratios(game, base.tov, credited.ast, game.poss, unique=True)
    groups = base.groupby(level="team_id")
    _require(
        groups.size().index.equals(summary.index)
        and groups.size().eq(summary.gp).all()
        and game.poss.groupby(level="team_id").sum().eq(summary.poss).all(),
        "Different season possession population",
    )
    _ratios(summary, groups.tov.sum(), groups.ast.sum(), summary.poss, unique=False)
    result["player_tov"] = credited.tov
    result["tov"] = base.tov.astype(int)
    result["team_only_tov"] = result.tov - result.player_tov
    previous = result[result.game_date.le(ALTERNATE["through"])]
    body = "".join(f"{gid},{tid},{count}\n" for (gid, tid), count in previous.tov.items())
    _require(
        len(previous) == ALTERNATE["rows"]
        and hashlib.sha256(body.encode()).hexdigest() == ALTERNATE["counts_sha256"],
        "Previously corroborated inclusive team turnovers differ",
    )
    books = _scorer_checks(result, people)
    return result.reset_index()[
        [
            "season",
            "season_type",
            "game_id",
            "game_date",
            "team_id",
            "team_abbr",
            "opponent_team_id",
            "wl",
            "tov",
            "player_tov",
            "team_only_tov",
        ]
    ], books


def stage_inputs(stage, captures):
    path = f"{SLICE}/receipt.json"
    _require(digest(stage / path) == RECEIPT_SHA256, "The exact qualified receipt is required")
    receipt = json.loads((stage / path).read_bytes())
    _require(
        receipt["through"] == "2026-12-10"
        and receipt["unqualified_metrics"] == {"team_game_stats": ["tov"]},
        "The corrected credited-turnover predecessor is required",
    )
    dependencies = {path: RECEIPT_SHA256}
    raw = {}
    sources = {}
    for name, (remote, sha) in CAPTURES.items():
        file = captures / remote.replace("/", "-")
        _require(
            not file.is_symlink() and file.stat().st_size <= 300_000, "Invalid retained capture"
        )
        data = file.read_bytes()
        _require(hashlib.sha256(data).hexdigest() == sha, "Unrecognized team turnover capture")
        dest = f"{SOURCE}/{name}.json"
        write(stage, dest, data)
        dependencies[dest] = sha
        sources[name] = (
            f"https://raw.githubusercontent.com/{MIRROR}/{REVISION}/nba_stats/json/{remote}"
        )
        raw[name] = json.loads(data)

    def table(name):
        key = f"{SLICE}/raw/{name}/{SUFFIX}.csv"
        dependencies[key] = digest(stage / key)
        return pd.read_csv(stage / key, dtype={"game_id": str})

    rows, books = checked_counts(
        raw,
        table("team_game_stats"),
        table("player_game_stats"),
        table("team_game_advanced"),
        table("team_season_advanced"),
    )
    totals = [
        len(rows),
        rows.tov.sum(),
        rows.player_tov.sum(),
        rows.team_only_tov.sum(),
        rows.team_only_tov.gt(0).sum(),
    ]
    _require(totals == [710, 10729, 10170, 559, 392], "Unexpected full-team turnover totals")
    write(stage, TABLE, rows.to_csv(index=False).encode())
    dependencies[TABLE] = digest(stage / TABLE)
    proof = dict(
        schema_version=1,
        receipt_sha256=RECEIPT_SHA256,
        through=receipt["through"],
        source_as_of=receipt["source_as_of"],
        rows=len(rows),
        total_tov=int(rows.tov.sum()),
        player_tov=int(rows.player_tov.sum()),
        team_only_tov=int(rows.team_only_tov.sum()),
        basis="NBA TeamGameLogs Base Totals, including team-only turnovers",
        attribution="SportsDataverse, CC BY 4.0, from NBA Stats",
        sources=sources,
        dependencies=dependencies,
        alternate=ALTERNATE,
        scorer=books,
        other_source_differences=(
            "CHI 0022600299 Base DREB/REB 33/41. Preserved approved Traditional 34/42."
        ),
    )
    write(stage, PROOF, json.dumps(proof, sort_keys=True, indent=2).encode())
    return proof


def qualify(base: Path, manifest_sha256: str, work: Path, captures: Path) -> dict:
    _require(manifest_sha256 == BASE_SHA256, "Pinned ratings predecessor required")
    return qualify_layer(
        base, manifest_sha256, work, "turnovers", lambda stage: stage_inputs(stage, captures)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "work", "captures"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))
