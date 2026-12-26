"""Build and check a local current-season candidate from the public NBA archive."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import isfinite
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from nbatools.data.generation_manifest import (
    MANIFEST_PATH,
    parse_generation_files,
    plan_object_reuse,
)
from nbatools.data.qualified_slices import RECEIPT, build_receipt, directory
from nbatools.operations.daily_evidence import (
    CURRENT_FILES,
    DAILY_DATASETS,
    ROSTER_PROOF,
    candidate_name,
    capture_mode,
    context_after,
)
from nbatools.pipeline import (
    build_game_features,
    build_league_season_stats,
    build_player_game_features,
    build_schedule_context_features,
    build_team_game_features,
    pull_games,
    pull_player_game_stats,
    pull_schedule,
    pull_team_game_stats,
)
from nbatools.pipeline.generation_publication import (
    _write_generation_manifest,
    validate_staged_generation,
)
from nbatools.pipeline.local_snapshot import check_tree
from nbatools.pipeline.official_schedule import (
    official_final_rows,
    validate_schedule_game_coverage,
    validate_schedule_team_coverage,
)
from tools.cloud_backup import restore_backup
from tools.cloud_nba_archive import fetch_capture
from tools.cloud_refresh import _inspect_mirror_core, _read_retained_original, acquire_mirror_core
from tools.readiness_refresh import KIND, MIRROR_CORE_PATHS, SEASON, SourceCache, _write

ROOT = Path(__file__).resolve().parents[1]
BACKUP_RECEIPT = ROOT / "data/reference/sources" / "w9-refresh-327/production/backup-receipt.json"
BASE_URL = "https://nbatools.vercel.app"
REPLAY = "39448cada4a15d324a64f787062d0a17f399ee4a"
REPLAY_AT = datetime(2026, 12, 11, 15, tzinfo=UTC)
EASTERN = ZoneInfo("America/Detroit")
SUFFIX = directory(SEASON, KIND).name
SIDE = ["GAME_ID", "TEAM_ID"]
PLAYER = [*SIDE, "PLAYER_ID"]
ADDITIVE = {
    "PTS": "points",
    "FGM": "fieldGoalsMade",
    "FGA": "fieldGoalsAttempted",
    "FG3M": "threePointersMade",
    "FG3A": "threePointersAttempted",
    "FTM": "freeThrowsMade",
    "FTA": "freeThrowsAttempted",
    "OREB": "reboundsOffensive",
    "DREB": "reboundsDefensive",
    "REB": "reboundsTotal",
    "AST": "assists",
    "STL": "steals",
    "BLK": "blocks",
    "TOV": "turnovers",
    "PF": "foulsPersonal",
}
# Official scorer books, independently retained and checked in the base publication.
CONFIRMED_TURNOVERS = {
    ("0022600302", 1610612763, 1629660): (2, 3),
    ("0022600330", 1610612742, 1642383): (1, 2),
}


def _timed_replacements(schedule, prior_schedule, observed, day, prior, shifted):
    """A new official tip is evidence only for the same previously unplayed game."""
    source = observed["sources"]["schedule"]
    captured = datetime.fromisoformat(source["source_as_of"])
    checked = datetime.fromisoformat(source["checked_at"])
    if (
        not datetime.fromisoformat(prior["source_as_of"]) < captured <= checked
        or checked.astimezone(EASTERN).date() != day
        or source["sha256"] == prior["source_schedule_sha256"]
        or not prior_schedule.schedule_source_sha256.eq(prior["source_schedule_sha256"]).all()
        or not schedule.schedule_source_sha256.eq(source["sha256"]).all()
    ):
        raise ValueError("Unverified replacement schedule or observation time")
    official_final_rows(prior_schedule)
    # official_final_rows already rejected duplicates and mixed schedule scopes.
    before = prior_schedule.set_index("game_id")
    after = schedule.set_index("game_id")
    replacements = []
    for key in sorted(shifted):
        old, new = before.loc[key], after.loc[key]
        home, away = int(old.source_home_team_id), int(old.source_away_team_id)
        tip = datetime.fromisoformat(new.game_datetime)
        local = tip.astimezone(EASTERN)
        label = f"{local.hour % 12 or 12}:{local.minute:02} {'am' if local.hour < 12 else 'pm'} et"
        if (
            not datetime.fromisoformat(old.game_datetime) < checked < tip
            or str(new.source_game_status_text).strip().casefold() != label
            or old.source_is_neutral != new.source_is_neutral
            or home == away
            or not {home, away} <= set(range(1610612737, 1610612767))
            or any(
                row.season != SEASON
                or row.season_type != KIND
                or row.status != "Scheduled"
                or row.home_score != 0
                or row.away_score != 0
                or (row.source_home_team_id, row.source_away_team_id) != (home, away)
                or {row.team_a_id, row.team_b_id} != {home, away}
                for row in (old, new)
            )
        ):
            raise ValueError(f"Unverified replacement tip or sides for {key}")
        replacements.append(
            dict(
                game_id=str(key).zfill(10),
                home_team_id=home,
                away_team_id=away,
                prior_tip=old.game_datetime,
                replacement_tip=new.game_datetime,
            )
        )
    return replacements


def unfinished_before(schedule, day):
    """The release and updater require every earlier Detroit game date to be final."""
    return schedule.loc[schedule.game_date.lt(str(day)) & schedule.status.ne("Final")]


def check_slate(schedule, prior_schedule, observed, day, *, prior=None, report=None):
    finals = official_final_rows(schedule)
    pending = unfinished_before(schedule, day)
    lost = set(prior_schedule.game_id) - set(schedule.game_id)
    shifted = set(prior_schedule.loc[prior_schedule.game_date.lt(str(day)), "game_id"]) & set(
        schedule.loc[schedule.game_date.ge(str(day)), "game_id"]
    )
    missing = sorted(
        {
            *observed["games_due"]["missing_due_game_ids"],
            *pending.game_id.astype(str).str.zfill(10),
            *observed["missing_team_or_player_sides"],
        }
    )
    if shifted and prior is not None and report is not None:
        report["rescheduled_games"] = _timed_replacements(
            schedule, prior_schedule, observed, day, prior, shifted
        )
        shifted = set()
    if lost or missing or shifted or finals.empty:
        if prior is not None and report is not None:
            games = {str(g).zfill(10) for g in (*lost, *missing, *shifted)}
            if games and all(re.fullmatch("00226[0-9]{5}", g) for g in games):
                raise GameRecoveryError(games, "schedule")
            raise DailyEvidenceError("schedule")
        raise ValueError(
            f"Incomplete slate: missing or unfinished {missing}, lost {sorted(lost)}, "
            f"moved out of the due window {sorted(shifted)}"
        )
    return str(finals.game_date.max())


def read_table(root, family):
    return pd.read_csv(
        root / f"raw/{family}/{SUFFIX}.csv", dtype={"game_id": str}, float_precision="round_trip"
    )


def box_disagreements(team, player):
    sums = player[list(ADDITIVE)].groupby(level=SIDE).sum()
    if not team.index.sort_values().equals(sums.index.sort_values()):
        raise ValueError("Player/team sides differ")
    return team[list(ADDITIVE)].compare(sums.reindex(team.index), result_names=("team", "players"))


class DailyEvidenceError(ValueError):
    """Only known reason codes may leave the private acquisition process."""

    REASONS = {
        "balance": "Player credits or minutes conflict with the paired box and season totals.",
        "identity": "A played identity or a designated side differs from the verified game.",
        "totals": "Player season evidence is incomplete or ambiguous.",
        "service": "Official roster or player service evidence is missing or inconsistent.",
        "schedule": "Official schedule, final status or source time is incomplete.",
        "source": "Required game evidence is missing or could not be verified.",
        "tls": "Archive TLS verification failed. Check the secure connection if this persists.",
        "denied": "Archive access was denied. Check provider access if this persists.",
        "integrity": "Archive verification is blocked. Inspect the pinned source and cache.",
        "transport": "Archive access was interrupted. Retry with the retained verified downloads.",
        "schema": "The archived response format or source identity needs verification.",
        "qualification": "The rebuilt datasets or their retained proofs failed verification.",
        "clock": "The substitution or game clock evidence is inconsistent.",
        "counts": "Scoring credits or player counts disagree.",
        "advanced": "Possession or pace evidence is inconsistent.",
        "revision": "A source revision conflicts with the retained correction.",
        "aggregate": "Changes do not explain the season totals.",
        "budget": "The investigation budget was exhausted. Check the next scheduled retry.",
    }

    def __init__(self, reason):
        self.reason = reason
        super().__init__(self.REASONS[reason])


class GameRecoveryError(DailyEvidenceError):
    def __init__(self, game_id, reason):
        games = (game_id,) if isinstance(game_id, str) else tuple(game_id)
        if (
            not games
            or any(not re.fullmatch(r"00226[0-9]{5}", g) for g in games)
            or reason not in self.REASONS
        ):
            raise ValueError("Invalid recovery diagnostic")
        self.games = tuple(sorted(set(games)))
        self.game_id, self.reason = self.games[0], reason
        ValueError.__init__(self, f"Game {', '.join(self.games)}. {self.REASONS[reason]}")


def diagnostic(exc, fallback):
    if isinstance(exc, DailyEvidenceError):
        return exc.reason
    if isinstance(exc, (requests.RequestException, TimeoutError)):
        if isinstance(exc, requests.exceptions.SSLError):
            return "tls"
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (401, 403):
            return "denied"
        if status == 404:
            return "source"
        return "transport"
    # Never emit provider text, even when a local validator included it.
    message = str(exc).lower()
    for code, words in {
        "integrity": (
            "requires explicit cloud diagnosis",
            "pinned current-season archive identity differs",
            "differs from pinned inventory size",
        ),
        "budget": ("budget", "limit"),
        "schedule": ("schedule", "predates", "source capture clocks"),
        "service": ("roster", "service year", "rookie"),
        "schema": ("schema", "column", "source filter"),
        "identity": ("identity", "population", "side differs", "disappeared"),
        "source": ("missing or oversized", "no such file"),
        "revision": ("revision", "retained", "previous"),
        "advanced": ("possession", "pace", "advanced"),
        "aggregate": ("season", "aggregate"),
        "clock": ("clock", "minute", "period", "rotation", "substitution", "lineup"),
        "counts": ("turnover", "box", "score", "rebound", "credit", "rate", "count"),
    }.items():
        if any(word in message for word in words):
            return code
    return fallback


class GameMinutesMismatch(ValueError):
    def __init__(self, game_id):
        self.game_id = game_id
        super().__init__(f"New game minutes disagree with regulation or overtime: {game_id}")


def validate_reconciled_lines(team, player, prior_team):
    # Recheck exact-box substitutions too. Sums alone miss two offsetting bad lines.
    for frame in (team, player):
        counts = frame[list(ADDITIVE)]
        if not (counts.notna() & counts.ge(0) & counts.mod(1).eq(0)).all().all():
            raise ValueError("Invalid counting statistic after box reconciliation")
        if not (
            frame.REB.eq(frame.OREB + frame.DREB)
            & frame.FG3M.le(frame.FGM)
            & frame.FG3A.le(frame.FGA)
            & frame.FG3M.le(frame.FG3A)
            & (frame.FGM - frame.FG3M).le(frame.FGA - frame.FG3A)
            & frame.FTM.le(frame.FTA)
            & frame.PTS.eq(2 * frame.FGM + frame.FG3M + frame.FTM)
        ).all():
            raise ValueError("Inconsistent rebound, field goal or point totals")
        if not (frame.MIN.map(isfinite) & frame.MIN.ge(0)).all():
            raise ValueError("Invalid archived minutes")
    # Prior minutes have their own checks against verified scorer precision.
    old = prior_team.index.get_level_values(0)
    new = team.loc[~team.index.get_level_values(0).isin(old)]
    if new.empty:
        return
    lines = player.loc[~player.index.get_level_values(0).isin(old), "MIN"]
    totals = lines.groupby(level=SIDE).sum().reindex(new.index)
    overtime = ((totals - 240) / 25).round()
    expected = 240 + 25 * overtime
    inconsistent = ~totals.sub(expected).abs().le(1e-7)
    if inconsistent.any():
        raise GameMinutesMismatch(totals[inconsistent].index.get_level_values("GAME_ID")[0])
    if (
        not overtime.ge(0).all()
        or not overtime.groupby(level=0).nunique().eq(1).all()
        or not new.groupby(level=0).size().eq(2).all()
        or not new.MIN.sub(expected).abs().le(3).all()
        or not lines.groupby(level=SIDE).max().reindex(new.index).le(expected / 5 + 1e-7).all()
    ):
        raise ValueError("New game minutes disagree across players, sides or overtime")


def _reconcile_shooting(player, key, line, corrected, source, changes):
    """Keep each revised shooting line and its displayed rate on the same evidence."""
    for prefix, stat in (("FG", "fieldGoals"), ("FG3", "threePointers"), ("FT", "freeThrows")):
        made, attempted, field = prefix + "M", prefix + "A", prefix + "_PCT"
        if made not in corrected and attempted not in corrected:
            continue
        hits, shots = player.at[key, made], player.at[key, attempted]
        rate = line.get(stat + "Percentage")
        if (
            hits != line.get(stat + "Made")
            or shots != line.get(stat + "Attempted")
            or type(rate) not in (int, float)
            or not 0 <= rate <= 1
            or (shots == 0 and rate != 0)
            or abs(rate * shots - hits) > 0.0005 * shots + 1e-9
        ):
            raise ValueError(f"Exact box does not reconcile {field}: {key}")
        old = player.at[key, field]
        if pd.isna(old) or old != rate:
            archived = None if pd.isna(old) else float(old)
            changes.append(dict(key=key, field=field, archive=archived, kept=rate, source=source))
            player.at[key, field] = rate


def reconcile_boxes(
    teams,
    players,
    prior_team,
    prior_player,
    revision,
    work,
    report,
    *,
    capture=fetch_capture,
    check_rates=False,
    review=None,
):
    # Reject a duplicate player across opposing sides before the pipeline can deduplicate it.
    if players.duplicated(["GAME_ID", "PLAYER_ID"]).any():
        raise ValueError("Duplicate player in a game")
    for frame in (teams, players):
        counts = frame[list(ADDITIVE)]
        if not (counts.notna() & counts.ge(0) & counts.mod(1).eq(0)).all().all():
            raise ValueError("Invalid counting statistic in archived box scores")
        for made, attempted in (("FGM", "FGA"), ("FG3M", "FG3A"), ("FTM", "FTA")):
            if frame[made].gt(frame[attempted]).any():
                raise ValueError(f"Archive box has {made} greater than {attempted}")
        if not frame.PTS.eq(2 * frame.FGM + frame.FG3M + frame.FTM).all():
            raise ValueError("Archive box points disagree with made shots")

    team, player = teams.set_index(SIDE).sort_index(), players.set_index(PLAYER).sort_index()
    changes = report.setdefault("source_reconciliations", [])
    for key, (stale, verified) in CONFIRMED_TURNOVERS.items():
        if key not in player.index or prior_player.at[key, "tov"] != verified:
            raise ValueError(f"Missing protected scorer correction {key}")
        count = player.at[key, "TOV"]
        if count != verified:
            changes.append({"key": key, "field": "TOV", "archive": int(count), "kept": verified})
            if count != stale:
                raise ValueError(f"New revision conflicts with protected scorer correction {key}")
            player.at[key, "TOV"] = verified

    gaps = box_disagreements(team, player)
    rates = {}
    if check_rates:
        # A later revision may repair counts before it refreshes displayed percentages.
        for prefix in ("FG", "FG3", "FT"):
            hits, shots, rate = (player[prefix + field] for field in ("M", "A", "_PCT"))
            bad = (
                rate.isna()
                | ~rate.between(0, 1)
                | (shots.eq(0) & rate.ne(0))
                | (rate * shots - hits).abs().gt(0.0005 * shots + 1e-9)
            )
            for gid, tid, pid in player.index[bad]:
                rates.setdefault((gid, tid), {}).setdefault(pid, set()).add(prefix + "M")
    affected = sorted(set(gaps.index.get_level_values("GAME_ID")) | {gid for gid, _ in rates})
    if len(affected) > 10:
        if review is not None:
            raise GameRecoveryError(affected, "budget")
        raise ValueError(f"Too many mismatched boxes for bounded reconciliation: {list(affected)}")
    for game_id in affected:
        path = f"nba_stats/json/boxscoretraditionalv3/{SEASON[:2]}{SEASON[-2:]}/{game_id}.json"
        original = work / f"box-{game_id}.json"
        source = capture(path, original, revision, direct_200=True, max_body_bytes=100_000)
        report.setdefault("exact_boxes", {})[game_id] = source
        box = json.loads(original.read_bytes())["boxScoreTraditional"]
        sides = [box["homeTeam"], box["awayTeam"]]
        if box["gameId"] != game_id or {x["teamId"] for x in sides} != set(team.loc[game_id].index):
            raise ValueError(f"Exact box disagrees on game or side identity: {game_id}")
        for side in sides:
            side_key = (game_id, side["teamId"])
            if side_key not in gaps.index and side_key not in rates:
                continue
            fields = (
                gaps.loc[side_key].dropna().index.get_level_values(0).unique()
                if side_key in gaps.index
                else ()
            )
            exact = [row for row in side["players"] if row["statistics"]["minutes"]]
            indexed = {row["personId"]: row["statistics"] for row in exact}
            if len(exact) != len(indexed) or set(indexed) != set(player.loc[side_key].index):
                raise ValueError(f"Exact box disagrees on player population: {side_key}")
            corrected = rates.get(side_key, {})
            for field in fields:
                stat = ADDITIVE[field]
                total = side["statistics"][stat]
                if (
                    total != team.at[side_key, field]
                    or sum(p[stat] for p in indexed.values()) != total
                ):
                    raise ValueError(f"Exact box does not reconcile {field}: {side_key}")
                for person, line in indexed.items():
                    key = (*side_key, person)
                    old = player.at[key, field]
                    new = line[stat]
                    if old != new:
                        if field == "TOV" and key in CONFIRMED_TURNOVERS:
                            raise ValueError(f"Exact box conflicts with protected correction {key}")
                        changes.append(
                            {
                                "key": key,
                                "field": field,
                                "archive": int(old),
                                "kept": new,
                                "source": source,
                            }
                        )
                        player.at[key, field] = new
                        corrected.setdefault(person, set()).add(field)
            for person, revised in corrected.items():
                _reconcile_shooting(
                    player, (*side_key, person), indexed[person], revised, source, changes
                )
    if not box_disagreements(team, player).empty:
        raise ValueError("Player counts do not sum to the team box")

    validate_reconciled_lines(team, player, prior_team)
    for label, current, prior in (("team", team, prior_team), ("player", player, prior_player)):
        lost = prior.index.difference(current.index)
        if len(lost):
            raise ValueError(f"Published {label} rows disappeared: {lost.tolist()[:20]}")
        old_games = prior.index.get_level_values(0)
        old_keys = current.index[current.index.get_level_values(0).isin(old_games)]
        added = old_keys.difference(prior.index)
        if len(added) or old_keys.has_duplicates:
            raise ValueError(
                f"Changed published {label} identities require separate qualification: "
                f"{added.tolist()[:20]}"
            )
        fields = list(ADDITIVE)
        if label == "player" and review is not None:
            fields.append("PLUS_MINUS")
        before = prior[[field.lower() for field in fields]].set_axis(fields, axis=1)
        after = current.loc[before.index, fields]
        changeset = before.compare(after, result_names=("published", "candidate"))
        report[f"changed_prior_{label}_rows"] = [
            {"key": key, "fields": json.loads(row.dropna().unstack().to_json(orient="index"))}
            for key, row in changeset.iterrows()
        ]
        # Finder team minutes are rounded differently from the held totals. Keep
        # held minute values when the source agrees within its own precision.
        minutes = current.loc[prior.index, "MIN"]
        tolerance = 3 if label == "team" else 1 / 60
        consistent = minutes.sub(prior.minutes).abs().le(tolerance + 1e-9)
        if label == "player" and review is not None:
            # Reassess the whole game, including the other four players' minutes
            # and both sides' margins, before adopting any revised playing time.
            changed = minutes.sub(prior.minutes).abs().gt(1e-7)
            changed_margins = current.loc[prior.index, "PLUS_MINUS"].ne(prior.plus_minus)
            revised = set(minutes[changed | changed_margins].index.get_level_values(0))
            if revised:
                if not revised.issubset(review.checked):
                    raise GameRecoveryError(revised, "clock")
                check = player.loc[player.index.get_level_values(0).isin(revised)]
                paired = team.loc[team.index.get_level_values(0).isin(revised)]
                validate_reconciled_lines(paired, check, prior_team.iloc[:0])
                scored = paired.groupby(level=0).PTS.transform("sum")
                margins = check.PLUS_MINUS.groupby(level=SIDE).sum().reindex(paired.index)
                if not margins.eq((2 * paired.PTS - scored) * 5).all():
                    raise GameRecoveryError(revised, "clock")
                report["changed_prior_player_minutes"] = [
                    dict(key=k, published=float(prior.at[k, "minutes"]), archive=float(minutes[k]))
                    for k in minutes[changed].index
                ]
            continue
        if not consistent.all():
            report[f"changed_prior_{label}_minutes"] = [
                {
                    "key": key,
                    "published": float(prior.at[key, "minutes"]),
                    "archive": float(minutes[key]),
                }
                for key in consistent.index[~consistent]
            ]
            raise ValueError(f"Unresolved prior {label} minute revisions")
        current["MIN"] = current["MIN"].astype(float)
        current.loc[prior.index, "MIN"] = prior.minutes
    return team.reset_index(), player.reset_index()


def live_base_matches(receipt, through):
    # Readiness intentionally returns 503 for the held data cutoff.
    response = requests.get(f"{BASE_URL}/readiness", timeout=30)
    if response.status_code not in (200, 503):
        response.raise_for_status()
    live = response.json()
    if (
        live["active_generation"] != receipt["generation_id"]
        or live["immutable_generation"] is not True
        or not any(
            row["season"] == SEASON
            and row["season_type"] == KIND
            and row["trusted"]
            and row["current_through"] == through
            for row in live["slices"]
        )
    ):
        raise ValueError("Public backup does not match the active immutable generation and cutoff")


def build_candidate(work, stage, schedule_raw, teams, players):
    pipeline = work / "pipeline"
    pipeline.mkdir()
    (pipeline / "data").symlink_to(stage, target_is_directory=True)
    previous = Path.cwd()
    try:
        os.chdir(pipeline)
        pull_games.run(SEASON, KIND, raw_frame=teams)
        pull_schedule.run(SEASON, KIND, official_original=schedule_raw)
        pull_team_game_stats.run(SEASON, KIND, raw_frame=teams)
        pull_player_game_stats.run(SEASON, KIND, raw_frame=players)
        games = read_table(stage, "games")
        schedule = read_table(stage, "schedule")
        team = read_table(stage, "team_game_stats")
        player = read_table(stage, "player_game_stats")
        validate_schedule_game_coverage(schedule, games)
        validate_schedule_team_coverage(schedule, team)
        joined = player.merge(
            team[["game_id", "team_id", "game_date"]],
            on=["game_id", "team_id"],
            how="left",
            validate="many_to_one",
            suffixes=("", "_team"),
        )
        if not joined.game_date.eq(joined.game_date_team).all():
            raise ValueError("Player box date differs from the official game")
        for builder in (
            build_team_game_features,
            build_game_features,
            build_schedule_context_features,
            build_player_game_features,
            build_league_season_stats,
        ):
            builder.run(SEASON, KIND)
    finally:
        os.chdir(previous)
        # A later process interruption must not leave a dangling staging link
        # that prevents the next isolated recovery from opening its store.
        (pipeline / "data").unlink()


def _header(path):
    with path.open("rb") as stream:
        return stream.readline().rstrip(b"\r\n")


def require_daily_schema(datasets, expected_headers, root):
    if len(datasets) != len(DAILY_DATASETS) or set(datasets) != DAILY_DATASETS:
        raise ValueError("Only the approved current core may advance on the daily path")
    for name, columns in expected_headers.items():
        if _header(root / name) != columns:
            raise ValueError(f"Daily schema changed for {name}")


def prepare_candidate(
    work,
    stage,
    receipt,
    checked_at,
    cache,
    inventory,
    report,
    *,
    capture=fetch_capture,
    renewal=None,
):
    """Rebuild a disposable copy from retained official inputs and its actual parent."""
    observed, schedule, _, teams, players = _inspect_mirror_core(
        cache, inventory, checked_at=checked_at
    )
    if {s["path"] for s in observed["sources"].values()} != MIRROR_CORE_PATHS:
        raise ValueError("Daily inputs require the approved NBA schedule, team and player sources")
    revision = inventory["revision"]
    commit_time = datetime.fromisoformat(inventory["revision_committed_at"])
    report.update(
        source_revision=revision,
        source_committed_at=commit_time.isoformat(),
        sources=observed["sources"],
        team_rows=len(teams),
        player_rows=len(players),
        archive_age_seconds=observed["schedule_age_seconds"],
    )
    if (
        commit_time > checked_at
        or datetime.fromisoformat(observed["sources"]["schedule"]["source_as_of"]) > commit_time
    ):
        raise ValueError("Archive revision and source capture clocks do not match observation")
    if sha256((stage / MANIFEST_PATH).read_bytes()).hexdigest() != receipt["manifest_sha256"]:
        raise ValueError("Predecessor manifest differs from its receipt")
    base_manifest = json.loads((stage / MANIFEST_PATH).read_bytes())
    before = parse_generation_files(base_manifest, receipt["generation_id"])
    if (ROSTER_PROOF in before) != (renewal is not None):
        raise ValueError("Fully qualified slates require automatic supplemental renewal")
    slice_root = stage / directory(SEASON, KIND)
    prior = json.loads((slice_root / RECEIPT).read_bytes())

    report.update(base_generation=receipt["generation_id"], base_through=prior["through"])

    if datetime.fromisoformat(
        observed["sources"]["schedule"]["source_as_of"]
    ) < datetime.fromisoformat(prior["source_as_of"]):
        raise ValueError("Source clock predates predecessor")
    day = checked_at.astimezone(EASTERN).date()
    expected_headers = {
        row["path"]: _header(slice_root / row["path"]) for row in prior["validation"]["datasets"]
    }
    prior_schedule = read_table(slice_root, "schedule")
    prior_schedule["game_id"] = prior_schedule.game_id.astype(int)
    through = check_slate(schedule, prior_schedule, observed, day, prior=prior, report=report)
    old_games = set(read_table(slice_root, "games").game_id)
    finals = official_final_rows(schedule)
    final_games = set(finals.game_id.astype(str).str.zfill(10))
    if lost := old_games - final_games:
        if renewal is not None:
            raise GameRecoveryError(lost, "schedule")
        raise ValueError(f"Published games disappeared: {sorted(lost)}")
    yesterday = str(day - timedelta(days=1))
    yesterday_games = int(finals.game_date.eq(yesterday).sum())
    report.update(
        base_finals=len(old_games),
        finals=len(final_games),
        latest_complete_slate=through,
        yesterday=yesterday,
        yesterday_games=yesterday_games,
        finals_by_date=finals.game_date.value_counts().to_dict(),
        added_game_ids=sorted(final_games - old_games),
    )
    # The calendar can be unchanged on an off day, but do not let a quiet
    # schedule hide a feed that has stopped updating for three days.
    if observed["schedule_age_seconds"] > 72 * 3600 or (
        yesterday_games and not observed["schedule_within_freshness_target"]
    ):
        if renewal is not None:
            if report["added_game_ids"]:
                raise GameRecoveryError(report["added_game_ids"], "schedule")
            raise DailyEvidenceError("schedule")
        raise ValueError("Archive schedule source clock is stale for the observed slate")
    prior_teams = read_table(slice_root, "team_game_stats")
    prior_team = prior_teams.set_index([field.lower() for field in SIDE])
    prior_player = read_table(slice_root, "player_game_stats").set_index(
        [field.lower() for field in PLAYER]
    )
    if renewal is not None:
        from tools.daily_reconciliation import investigate

        renewal.compare_boxes(prior)
        players = investigate(
            renewal,
            teams,
            players,
            prior,
            report,
            checked_at,
            prior_player=prior_player,
            schedule=schedule,
        )
    teams, players = reconcile_boxes(
        teams,
        players,
        prior_team,
        prior_player,
        revision,
        work,
        report,
        capture=capture,
        check_rates=renewal is not None,
        review=renewal.review if renewal else None,
    )
    proof = observed["sources"]["schedule"]
    schedule_raw, _ = _read_retained_original(cache, revision, proof["blob"], proof["path"])
    build_candidate(work, slice_root, schedule_raw, teams, players)
    core = [row for row in prior["validation"]["datasets"] if row["name"] in DAILY_DATASETS]
    paths = [row["path"] for row in core]
    datasets = tuple(row["name"] for row in core)
    require_daily_schema(datasets, expected_headers, slice_root)
    # Stable across reruns of identical inputs. Observations still record their actual run time.
    hashed_inputs = {
        path: sha256((slice_root / path).read_bytes()).hexdigest() for path in sorted(paths)
    }
    active, withheld = context_after(prior, hashed_inputs, len(players))
    changed_core = any(hashed_inputs[row["path"]] != row["file_sha256"] for row in core)
    changed_inputs = renewal.required(prior, core_changed=changed_core) if renewal else changed_core
    if not changed_inputs:
        generation = receipt["generation_id"]
        # A quiet slate still runs the builders. An unintended write elsewhere
        # must fail even if the current core would otherwise be a no-op.
        check_tree(stage, receipt["manifest_sha256"], generation)
        footprint = {"planned_candidate_puts": 0, "planned_candidate_write_bytes": 0}
    else:
        if prior.get("supplemental_files"):
            from nbatools.pipeline.pull_player_game_availability import validate_publication

            try:
                validate_publication(slice_root)
            except ValueError:
                if renewal is not None:
                    raise
                active, withheld = context_after(
                    prior, hashed_inputs, len(players), drop_availability=True
                )
        refreshed = build_receipt(
            slice_root,
            season=SEASON,
            kind=KIND,
            through=through,
            # The NBA capture clock stays the same if a later archive commit
            # reuses these exact sources. The report records our actual check.
            observed_at=proof["source_as_of"],
            source_as_of=proof["source_as_of"],
            source_schedule_sha256=proof["sha256"],
            datasets=active,
            withheld_files=withheld,
            unqualified_metrics=prior.get("unqualified_metrics"),
        )
        _write(slice_root / RECEIPT, refreshed)
        scope = {str(directory(SEASON, KIND) / path) for path in (*paths, RECEIPT)}
        if renewal:
            report["capture_mode"] = capture_mode(inventory, renewal.replay)
            refreshed = renewal.apply(stage, report)
            require_daily_schema(datasets, expected_headers, slice_root)
            active = tuple(row["name"] for row in refreshed["validation"]["datasets"])
            withheld = refreshed.get("withheld_files", {})
            scope = CURRENT_FILES
            hashed_inputs = {
                path: sha256((stage / path).read_bytes()).hexdigest() for path in scope
            }
        else:
            hashed_inputs[RECEIPT] = sha256((slice_root / RECEIPT).read_bytes()).hexdigest()
        generation = candidate_name(
            hashed_inputs, receipt["manifest_sha256"], current=bool(renewal)
        )
        (stage / MANIFEST_PATH).unlink()
        _write_generation_manifest(stage, generation)
        candidate_manifest = validate_staged_generation(stage, generation)
        after = parse_generation_files(candidate_manifest, generation)
        changed = {
            path
            for path in before.keys() | after.keys()
            if path not in before or path not in after or before[path].sha256 != after[path].sha256
        }
        if set(before) != set(after) or changed - scope:
            raise ValueError(
                f"Candidate changed files outside the current slice: {changed - scope}"
            )
        report["changed_files"] = sorted(changed)
        _, footprint = plan_object_reuse(candidate_manifest, base_manifest)
    report.update(candidate=generation, object_reuse=footprint)
    # The candidate is staged locally. It cannot authorize production publication.
    report["validated_datasets"] = sorted(active)
    if withheld:
        report["withheld_context"] = sorted(withheld)
    report["production_writes"] = 0


def run(work, archive, checked_at, replay, report):
    source = acquire_mirror_core(
        work / "source",
        work / "observation",
        revision=REPLAY if replay else None,
        core_only=True,
        checked_at=checked_at,
    )
    if source["state"] != "core_observed":
        raise ValueError(f"Archive collection failed: {source.get('error', source['state'])}")
    cache = SourceCache(work / "source")
    inventory = json.loads((work / "observation/inventory.json").read_bytes())
    receipt = json.loads(BACKUP_RECEIPT.read_bytes())
    stage = work / "candidate-unvalidated"
    # This exact archive was independently restored and checked at publication.
    # Hash every object here, then run the full validation on the changed candidate.
    restore_backup(archive, receipt, stage, verify_inventory_only=True)
    prior = json.loads((stage / directory(SEASON, KIND) / RECEIPT).read_bytes())
    if not replay:
        live_base_matches(receipt, prior["through"])
    prepare_candidate(work, stage, receipt, checked_at, cache, inventory, report)
    if replay:
        assert_replay(report)
    else:
        live_base_matches(receipt, prior["through"])
    stage.rename(work / "candidate")
    report["state"] = (
        "checked_unchanged" if report["candidate"] == receipt["generation_id"] else "checked"
    )


def assert_replay(report):
    expected = {
        "base_finals": 327,
        "finals": 355,
        "team_rows": 710,
        "player_rows": 7844,
        "latest_complete_slate": "2026-12-10",
        "yesterday_games": 13,
    }
    for field, value in expected.items():
        if report[field] != value:
            raise ValueError(f"December replay {field}: expected {value}, got {report[field]}")
    if "0022601228" not in report["added_game_ids"]:
        raise ValueError("December replay omitted Dallas–Portland 0022601228")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--replay-december-10", action="store_true")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir()
    checked = REPLAY_AT if args.replay_december_10 else datetime.now(UTC)
    report = {
        "state": "failed",
        "replay": args.replay_december_10,
        "production_writes": 0,
        "checked_at": checked.isoformat(),
        "observed_at": datetime.now(UTC).isoformat(),
        "date_eastern": str(checked.astimezone(EASTERN).date()),
    }
    started = monotonic()
    try:
        run(work, args.archive.resolve(), checked, args.replay_december_10, report)
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        report["elapsed_seconds"] = round(monotonic() - started, 1)
        _write(work / "result.json", report)
        print(json.dumps(report, indent=2))
    return int(report["state"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
