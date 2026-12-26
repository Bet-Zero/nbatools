"""Qualify full team turnovers in a new immutable layer, never in the Finder files.

Offline replay: python -m tools.qualify_team_turnovers --base GENERATION_DIR
--manifest-sha256 SHA --work NEW_DIR --captures DIR. The four compact captures
must come from the same pinned archive revision as the current game context.
Daily renewal rechecks that source family against the new qualified boxes,
advanced statistics and prior registered schemas before changing staging.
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

from nbatools.data.qualified_slices import _validate_receipt
from nbatools.data.validation.source_invariants import validate_team_game_pair_invariants
from nbatools.operations.daily_evidence import INITIAL_SLICE_SHA256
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
RECEIPT = f"{SLICE}/receipt.json"
BASE_SHA256 = "5079408c5b2d7c04b8ab39edd5389646db450c24af020f538d7af6c03cc3e7ba"
RECEIPT_SHA256 = INITIAL_SLICE_SHA256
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


def _rebound_evidence(report, read, revision):
    """Join the core's exact player corrections to the same pinned Traditional bytes."""
    changes = {}
    for row in report.get("source_reconciliations", ()):
        if row["field"] in {"DREB", "REB"}:
            changes.setdefault(tuple(row["key"][:2]), []).append(row)
    evidence = []
    for (game, team), rows in sorted(changes.items()):
        if (game, team) == ("0022600299", 1610612741):
            continue  # The original reviewed side has its own mandatory evidence below.
        if (
            len(rows) != 2
            or {r["field"] for r in rows} != {"DREB", "REB"}
            or rows[0]["key"] != rows[1]["key"]
            or any(r["kept"] != r["archive"] + 1 for r in rows)
        ):
            continue  # This cannot explain a Base discrepancy.
        path = f"boxscoretraditionalv3/2027/{game}.json"
        data = read(path)
        source = dict(
            url=f"https://raw.githubusercontent.com/{MIRROR}/{revision}/nba_stats/json/{path}",
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        _require(
            report.get("exact_boxes", {}).get(game) == source
            and all(row.get("source") == source for row in rows),
            "Rebound correction has different Traditional evidence",
        )
        box = json.loads(data)["boxScoreTraditional"]
        home = box["homeTeamId"] == team
        side = box["homeTeam" if home else "awayTeam"]
        other = box["awayTeam" if home else "homeTeam"]
        person = rows[0]["key"][2]
        lines = [p["statistics"] for p in side["players"] if p["personId"] == person]
        _require(
            box["gameId"] == game
            and box["homeTeam"]["teamId"] == box["homeTeamId"]
            and box["awayTeam"]["teamId"] == box["awayTeamId"]
            and side["teamId"] == team
            and len(lines) == 1
            and lines[0]["minutes"]
            and {r["field"]: r["kept"] for r in rows}
            == {"DREB": lines[0]["reboundsDefensive"], "REB": lines[0]["reboundsTotal"]},
            "Rebound correction has different player or side",
        )
        stats = side["statistics"]
        evidence.append(
            dict(
                game_id=game,
                team_id=team,
                player_id=person,
                box_sha256=source["sha256"],
                opponent_team_id=other["teamId"],
                is_home=home,
                pts=stats["points"],
                dreb=stats["reboundsDefensive"],
                reb=stats["reboundsTotal"],
                player_dreb=lines[0]["reboundsDefensive"],
                player_reb=lines[0]["reboundsTotal"],
            )
        )
    return evidence


def _check_rebounds(base, teams, players, evidence):
    bad = base[["dreb", "reb"]].ne(teams[["dreb", "reb"]]).any(axis=1)
    for side in base.index[bad]:
        if side == ("0022600299", 1610612741):
            continue
        matches = [row for row in evidence if (row["game_id"], row["team_id"]) == side]
        _require(len(matches) == 1, "Unexpected Base rebound discrepancy")
        row = matches[0]
        line = (*side, row["player_id"])
        _require(
            line in players.index
            and all(row[k] == teams.at[side, k] for k in ("opponent_team_id", "is_home", "pts"))
            and all(
                base.at[side, k] + 1 == row[k] == teams.at[side, k] == players.loc[side, k].sum()
                and row[f"player_{k}"] == players.at[line, k] > 0
                for k in ("dreb", "reb")
            ),
            "Uncorroborated Base rebound discrepancy",
        )


def _compare_base(base, teams, exact, players, evidence):
    # Preserve the separately reviewed predecessor. Never import Base rebounds.
    box = exact["boxScoreTraditional"]
    side = box["homeTeam"]
    key = ("0022600299", 1610612741)
    stats = side["statistics"]
    _require(
        (box["gameId"], side["teamId"]) == key
        and box["homeTeamId"] == side["teamId"]
        and box["awayTeamId"] == teams.at[key, "opponent_team_id"]
        and stats["points"] == teams.at[key, "pts"]
        and (stats["reboundsDefensive"], stats["reboundsTotal"])
        == (teams.at[key, "dreb"], teams.at[key, "reb"])
        == (34, 42)
        and (base.at[key, "dreb"], base.at[key, "reb"]) in {(33, 41), (34, 42)},
        "Unexpected Base rebound discrepancy",
    )
    _check_rebounds(base, teams, players, evidence)
    fields = "pts fgm fga fg3m fg3a ftm fta oreb ast stl blk pf plus_minus wl".split()
    _require(
        base[fields].eq(teams[fields]).all().all()
        and base.team_abbreviation.eq(teams.team_abbr).all()
        and base.game_date.str[:10].eq(teams.game_date).all(),
        "Base disagrees with paired final boxes",
    )


def checked_counts(raw, teams, players, advanced, season, *, rebounds=(), recovery=None):
    def table(key, name):
        frame = _table(raw[key], name)
        return recovery.normalized(key, frame) if recovery is not None else frame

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
        frame = table(name, "TeamGameLogs")
        _require(frame.SEASON_YEAR.eq(SEASON).all(), "Wrong game-log season")
        logs[name] = _keys(frame.rename(columns=str.lower), SIDE)
    _scoped(
        raw["season"],
        dict(
            LeagueID="00", Season=SEASON, SeasonType=KIND, PerMode="PerGame", MeasureType="Advanced"
        ),
    )
    summary = _keys(table("season", "LeagueDashTeamStats").rename(columns=str.lower), ["team_id"])
    original = normalize_advanced(table("advanced", "TeamGameLogs"), SEASON, KIND)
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
    people = _keys(players, [*SIDE, "player_id"])
    _compare_base(base, result, raw["traditional"], people, rebounds)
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


def _derive(stage, captures, revision, *, rebounds=(), recovery=None):
    """Build all six outputs in memory. Keep the credited boxes and their restriction intact."""
    receipt = json.loads((stage / RECEIPT).read_bytes())
    active = _validate_receipt(receipt, SEASON, KIND)
    _require(
        receipt["unqualified_metrics"] == {"team_game_stats": ["tov"]},
        "The corrected credited-turnover predecessor is required",
    )
    dependencies = {RECEIPT: digest(stage / RECEIPT)}
    raw = {}
    sources = {}
    outputs = {}
    for name, (remote, pin) in CAPTURES.items():
        data = captures[name]
        dest = f"{SOURCE}/{name}.json"
        outputs[dest] = data
        dependencies[dest] = hashlib.sha256(data).hexdigest()
        if revision == REVISION:
            _require(dependencies[dest] == pin, "Unrecognized team turnover capture")
        sources[name] = (
            f"https://raw.githubusercontent.com/{MIRROR}/{revision}/nba_stats/json/{remote}"
        )
        raw[name] = json.loads(data)

    def table(name):
        relative = f"raw/{name}/{SUFFIX}.csv"
        key = f"{SLICE}/{relative}"
        dependencies[key] = digest(stage / key)
        _require(active.get(relative) == dependencies[key], f"Inactive or changed {name} table")
        return pd.read_csv(stage / key, dtype={"game_id": str})

    rows, books = checked_counts(
        raw,
        table("team_game_stats"),
        table("player_game_stats"),
        table("team_game_advanced"),
        table("team_season_advanced"),
        rebounds=rebounds,
        recovery=recovery,
    )
    _require(rows.game_date.max() == receipt["through"], "Turnover cutoff differs")
    if revision == REVISION:
        totals = [
            len(rows),
            rows.tov.sum(),
            rows.player_tov.sum(),
            rows.team_only_tov.sum(),
            rows.team_only_tov.gt(0).sum(),
        ]
        _require(
            receipt["through"] == "2026-12-10" and totals == [710, 10729, 10170, 559, 392],
            "Unexpected full-team turnover totals",
        )
    outputs[TABLE] = rows.to_csv(index=False).encode()
    dependencies[TABLE] = hashlib.sha256(outputs[TABLE]).hexdigest()
    proof = dict(
        schema_version=1,
        receipt_sha256=dependencies[RECEIPT],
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
            if revision == REVISION
            else "CHI 0022600299 retains Traditional DREB/REB 34/42 even if Base shows 33/41."
        ),
    )
    if recovery is not None:
        _require(receipt.get("recovery") == recovery.binding, "Unbound recovery inputs")
        # The archive needs the exact transformation to replay the turnover
        # cross-check from the untouched source tables on a clean restore.
        proof["recovery"] = recovery.ledger
    if rebounds:
        proof["rebound_reconciliations"] = rebounds
    outputs[PROOF] = json.dumps(proof, sort_keys=True, indent=2).encode()
    return outputs, proof


def stage_inputs(stage, captures):
    _require(digest(stage / RECEIPT) == RECEIPT_SHA256, "The exact qualified receipt is required")
    files = {}
    for name, (remote, _) in CAPTURES.items():
        file = captures / remote.replace("/", "-")
        _require(
            not file.is_symlink() and file.stat().st_size <= 300_000, "Invalid retained capture"
        )
        files[name] = file.read_bytes()
    outputs, proof = _derive(stage, files, REVISION)
    for path, data in outputs.items():
        write(stage, path, data)
    return proof


def _schema(name, raw):
    document = json.loads(raw)
    if name == "traditional":
        box = document["boxScoreTraditional"]
        return box.keys(), box["homeTeam"].keys(), box["homeTeam"]["statistics"].keys()
    return (
        document["resource"],
        document["parameters"],
        [(row["name"], row["headers"]) for row in document["resultSets"]],
    )


def renew_daily(stage, parent, read, revision, *, report=None, recovery=None):
    """Requalify on a disposable copy of the verified parent, using one fresh mirror revision."""
    _require(re.fullmatch("[a-f0-9]{40}", revision), "Invalid turnover revision")
    targets = [TABLE, PROOF, *(f"{SOURCE}/{name}.json" for name in CAPTURES)]
    for path in targets:
        target = stage / path
        _require(
            target.resolve() == stage.resolve() / path
            and target.is_file()
            and target.stat().st_nlink == 1
            and not target.samefile(parent / path)
            and digest(target) == digest(parent / path),
            "Expected a private copy of verified turnover evidence",
        )
    files = {}
    for name, (remote, _) in CAPTURES.items():
        raw = read(remote)
        limit = 1_200_000 if name in {"base", "advanced"} else 100_000
        _require(isinstance(raw, bytes) and 0 < len(raw) <= limit, "Invalid turnover capture")
        prior = (parent / SOURCE / f"{name}.json").read_bytes()
        _require(_schema(name, raw) == _schema(name, prior), f"Turnover schema changed for {name}")
        files[name] = raw
    rebounds = _rebound_evidence(report or {}, read, revision)
    outputs, proof = _derive(stage, files, revision, rebounds=rebounds, recovery=recovery)
    for path, data in outputs.items():
        (stage / path).write_bytes(data)
    return {key: proof[key] for key in ("rows", "total_tov", "player_tov", "team_only_tov")}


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
