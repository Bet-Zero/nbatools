"""Qualify three immutable historical NBA TeamGameLogs slices outside routine updates.

python -m tools.qualify_archived_ratings --base GENERATION_DIR --manifest-sha256 SHA
--work NEW_DIR [--captures DIR]. Only omitted captures use the public archive,
at most three requests of 1.2 MB each. Existing archive files are never rewritten.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from nbatools.data.schemas import PERIOD_DESCRIPTOR_LOOKUP, normalize_season_type
from nbatools.data.validation.source_invariants import validate_team_game_pair_invariants
from nbatools.pipeline.local_snapshot import digest
from nbatools.pipeline.season_context import (
    SIDE,
    _compare,
    _opponent,
    _paired_advanced,
    _validate_advanced_rates,
    normalize_advanced,
)
from nbatools.pipeline.structured_participation import _table
from tools.cloud_nba_archive import MIRROR, fetch_capture
from tools.qualify_optional import REVISION, qualify_layer, write
from tools.season_rollover_source_stats import _scoped

CAPTURES = {
    (
        "2024-25",
        "Regular Season",
    ): "cc63602c316f1f3b85b0077209a274dcf655fefd9565c9f8cb9ba4a616ce95aa",
    (
        "2025-26",
        "Regular Season",
    ): "47fa4d7a5857eeccab72020718caccc25996beb6a78df11651af3958ddc06783",
    ("2025-26", "Playoffs"): "b16cf40664e0589be782d6ee1b9f2fbebcef3b31e7226d4335d3b38c232306ca",
}


def period_elapsed(periods, games, boxes):
    """Require independent clocks from both teams, each half and the quarter boxes."""
    descriptors = periods.period_value.str.lower()
    windows = pd.Series(list(zip(periods.period_family, descriptors)), index=periods.index).map(
        PERIOD_DESCRIPTOR_LOOKUP
    )
    if (
        windows.isna().any()
        or not windows.str[0].eq(periods.source_start_period).all()
        or not windows.str[1].eq(periods.source_end_period).all()
    ):
        raise ValueError("Unexpected period window")
    sides = periods.set_index(SIDE)
    if not sides.index.isin(boxes.index).all() or not sides[["game_date", "team_abbr"]].equals(
        boxes.loc[sides.index, ["game_date", "team_abbr"]]
    ):
        raise ValueError("Unmatched archival period identity")
    piv = periods.assign(window=descriptors).pivot(index=SIDE, columns="window", values="minutes")
    base = ["1", "2", "3", "4", "first", "second"]
    if (
        not piv.index.equals(games.index)
        or not set(base) <= set(piv)
        or piv[base].isna().any().any()
    ):
        raise ValueError("Incomplete regulation period clocks")
    seconds = piv[base] * 60
    if (
        not (seconds - seconds.round()).abs().le(1e-6).all().all()
        or not seconds[["1", "2", "3"]].eq(3600).all().all()
        or not seconds["4"].between(1, 3600).all()
    ):
        raise ValueError("Invalid period clock")
    seconds = seconds.round()
    _compare(seconds["first"], seconds["1"] + seconds["2"], "first half")
    _compare(seconds["second"], seconds["3"] + seconds["4"], "second half")
    overtime = (games.minutes - 48) * 5
    ot = piv.get("ot", pd.Series(float("nan"), index=piv.index))
    if not ot.notna().eq(overtime.gt(0)).all():
        raise ValueError("Missing or spurious overtime clocks")
    _compare(ot.fillna(0), overtime, "overtime")
    elapsed = (seconds["first"] + seconds["second"]) / 300 + overtime / 5
    _compare(elapsed, _opponent(elapsed), "paired duration")
    _compare(elapsed.round(), games.minutes, "recorded game duration")
    scoring = periods[periods.period_family.ne("half")].groupby(SIDE).pts.sum()
    _compare(scoring, boxes.pts, "period score")
    return elapsed


def archive_rates(advanced, teams, players, periods, season_totals):
    validate_team_game_pair_invariants(teams)
    games, boxes = _paired_advanced(advanced, teams)
    # Historical Finder clocks sum rounded player minutes, including two legitimate
    # sides at 236/244. A player can differ by at most half a rounded minute.
    if (
        players.duplicated(["game_id", "player_id"]).any()
        or not players.minutes.ge(0).all()
        or not players.minutes.mod(1).eq(0).all()
    ):
        raise ValueError("Invalid rounded player boxes")
    clocks = players.groupby(SIDE).minutes
    _compare(boxes.minutes, clocks.sum(), "rounded team clock")
    games["minutes"] = period_elapsed(periods, games, boxes)
    if not boxes.minutes.sub(5 * games.minutes).abs().le(clocks.size() / 2).all():
        raise ValueError("Clock exceeds player rounding bound")
    # Older season snapshots contain games, W/L and rates but no possession totals.
    # Independently check each published season rate against summed possessions.
    _validate_advanced_rates(games, boxes, season_totals, None)
    return games.reset_index()[advanced.columns]


def stage_slice(stage, season, kind, file, path):
    if file.is_symlink() or digest(file) != CAPTURES[(season, kind)]:
        raise ValueError("Archived TeamGameLogs checksum mismatch")
    original = file.read_bytes()
    source = json.loads(original)
    _scoped(
        source,
        dict(
            LeagueID="00",
            SeasonYear=season,
            SeasonType=kind,
            MeasureType="Advanced",
            PerMode="Totals",
        ),
    )
    advanced = normalize_advanced(_table(source, "TeamGameLogs"), season, kind)
    suffix = f"{season}_{normalize_season_type(kind)}"
    dependencies = {}

    def data(name):
        rel = f"raw/{name}/{suffix}.csv"
        dependencies[rel] = digest(stage / rel)
        frame = pd.read_csv(stage / rel, dtype={"game_id": str})
        if not frame.season.eq(season).all() or not frame.season_type.eq(kind).all():
            raise ValueError("Mismatched archive scope")
        if "game_id" in frame:
            frame["game_id"] = frame.game_id.str.zfill(10)
        return frame

    rates = archive_rates(
        advanced,
        data("team_game_stats"),
        data("player_game_stats"),
        data("team_game_period_stats"),
        data("team_season_advanced"),
    )
    capture = f"raw/team_game_advanced_sources/{suffix}.json"
    table = f"raw/team_game_advanced/{suffix}.csv"
    write(stage, capture, original)
    write(stage, table, rates.to_csv(index=False).encode())
    receipt = dict(
        source=f"https://raw.githubusercontent.com/{MIRROR}/{REVISION}/{path}",
        attribution="SportsDataverse, CC BY 4.0, from NBA TeamGameLogs",
        clock="Paired quarter and overtime team time divided by five, matched to both half boxes",
        rows=len(rates),
        dependencies={
            **dependencies,
            capture: digest(stage / capture),
            table: digest(stage / table),
        },
    )
    write(
        stage,
        f"metadata/archived-ratings/{suffix}.json",
        json.dumps(receipt, indent=2, sort_keys=True).encode(),
    )
    return receipt


def qualify(base: Path, manifest_sha256: str, work: Path, captures: Path | None = None):
    def prepare(stage):
        archive = {}
        for season, kind in CAPTURES:
            key = f"{int(season[:4]) + 1}/{kind.lower().replace(' ', '-')}_advanced_totals.json"
            path = f"nba_stats/json/teamgamelogs/{key}"
            file = (captures or work / "captures") / key
            if captures is None:
                file.parent.mkdir(parents=True, exist_ok=True)
                fetch_capture(path, file, REVISION, direct_200=True, max_body_bytes=1_200_000)
            archive[key] = stage_slice(stage, season, kind, file, path)
        return archive

    return qualify_layer(base, manifest_sha256, work, "ratings", prepare)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "work", "captures"):
        parser.add_argument("--" + key, type=Path, required=key != "captures")
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))
