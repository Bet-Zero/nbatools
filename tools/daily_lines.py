"""Field-level checks against mandatory Traditional boxes and official later log products."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd

from nbatools.data.validation.source_invariants import canonicalize_team_game_pairs
from nbatools.operations.daily_evidence import (
    KIND,
    PLAYER_GAMES,
    PLAYER_TOTALS,
    SEASON,
    TURNOVER_SOURCES,
    sha,
)
from nbatools.pipeline.structured_participation import _table
from tools import daily_data_trial as trial
from tools.period_event_evidence import require
from tools.recovery_box import SIDES, seconds
from tools.season_rollover_source_stats import _scoped

FIELDS = {**trial.ADDITIVE, "MIN": "minutes", "PLUS_MINUS": "plusMinusPoints"}


def _keyed(frame, keys):
    view = frame.set_index(keys)
    require(view.index.is_unique, "Duplicate statistical identity")
    return view


def _final_sides(teams):
    """Use the same paired final scores and win/loss check as team ingestion."""
    pair = teams[[*trial.SIDE, "PTS", "PLUS_MINUS", "WL"]].rename(columns=str.lower)
    pair["opponent_team_id"] = pair.groupby("game_id").team_id.transform("sum") - pair.team_id
    canonical = canonicalize_team_game_pairs(pair)
    return _keyed(teams.assign(PLUS_MINUS=canonical.plus_minus.to_numpy()), trial.SIDE).sort_index()


@dataclass
class Review:
    # key = (game, team, player, field). All values are taken from original responses.
    revisions: dict = field(default_factory=dict)
    disputed: dict = field(default_factory=dict)
    totals: dict = field(default_factory=dict)
    checked: list = field(default_factory=list)
    neutral: dict = field(default_factory=dict)
    prior: list = field(default_factory=list)
    carried: dict = field(default_factory=dict)
    historical_boxes: dict = field(default_factory=dict)
    event_lineups: set = field(default_factory=set)
    digest: str | None = None
    games_digest: str | None = None

    def record(self):
        return dict(
            policy=1,
            **({"carried": self.carried} if self.carried else {}),
            checked=self.checked,
            neutral=self.neutral,
            prior_changes=self.prior,
            totals_sha256=self.digest,
            **({"games_sha256": self.games_digest} if self.games_digest else {}),
            revisions=[dict(key=list(k), **v) for k, v in sorted(self.revisions.items())],
            disputes=[dict(key=list(k), **v) for k, v in sorted(self.disputed.items())],
        )

    def require_repairs(self, players):
        if not self.disputed:
            return
        indexed = _keyed(players, trial.PLAYER)
        totals = players.groupby("PLAYER_ID")[list(FIELDS)].sum()
        for key, entry in self.disputed.items():
            gid, team, pid, col = key
            value = indexed.at[(gid, team, pid), col]
            if (
                abs(value - entry["box"]) > (0.500001 / 60 if col == "MIN" else 0)
                or abs(totals.at[pid, col] - self.totals[pid, col]) > 1e-7
            ):
                raise trial.GameRecoveryError(gid, "balance")


def _changed(players, prior):
    if prior is None or prior.empty:
        return []
    current = _keyed(players, trial.PLAYER)
    current.index.names = prior.index.names
    removed = prior.index.difference(current.index)
    if len(removed):
        raise trial.GameRecoveryError(removed.get_level_values(0), "identity")
    original = prior[[c.lower() if c != "MIN" else "minutes" for c in FIELDS]].copy()
    original.columns = list(FIELDS)
    delta = current.loc[original.index, list(FIELDS)].sub(original).abs()
    changed = delta.gt(0)
    changed["MIN"] = delta.MIN.gt(1e-7)
    return sorted(set(changed[changed.any(axis=1)].index.get_level_values(0)))


def _box_rows(gid, raw, teams):
    box = json.loads(raw)["boxScoreTraditional"]
    require(box["gameId"] == gid and len(teams) == 2, "Wrong game identity")
    rows = {}
    for name in SIDES:
        side = box[name]
        tid = side["teamId"]
        require(
            tid == box[name + "Id"]
            and tid in teams.index
            and side["teamTricode"] == teams.at[tid, "TEAM_ABBREVIATION"]
            and side["statistics"]["points"] == teams.at[tid, "PTS"],
            "Wrong game identity or score",
        )
        for player in side["players"]:
            line = player["statistics"]
            if not line["minutes"]:
                continue
            key = tid, player["personId"]
            require(key not in rows, "Duplicate played identity")
            rows[key] = {col: line[stat] for col, stat in FIELDS.items()}
            rows[key]["MIN"] = seconds(line["minutes"]) / 60
    return rows


def _rollup(read):
    raw = read(PLAYER_TOTALS)
    doc = json.loads(raw)
    _scoped(
        doc,
        dict(LeagueID="00", Season=SEASON, SeasonType=KIND, PerMode="Totals", MeasureType="Base"),
    )
    frame = _keyed(_table(doc, "LeagueDashPlayerStats"), "PLAYER_ID")
    return frame, sha(raw)


def _game_logs(read, players):
    """LeagueGameLog is a second NBA product. Its rounded MIN cannot settle clocks."""
    raw = read(PLAYER_GAMES)
    doc = json.loads(raw)
    _scoped(
        doc,
        dict(
            LeagueID="00",
            Season=SEASON,
            SeasonType=KIND,
            PlayerOrTeam="P",
            Sorter="DATE",
            Direction="ASC",
        ),
    )
    alternate = _keyed(_table(doc, "LeagueGameLog"), trial.PLAYER).sort_index()
    require(
        alternate.index.equals(players.index)
        and alternate.SEASON_ID.eq("2" + SEASON[:4]).all()
        and alternate.GAME_DATE.eq(players.GAME_DATE.str[:10]).all()
        and alternate[["TEAM_ABBREVIATION", "WL"]]
        .eq(players[["TEAM_ABBREVIATION", "WL"]])
        .all()
        .all(),
        "Alternate player log identity differs",
    )
    return alternate, sha(raw)


def _designation(schedule, gid, raw, game, players):
    row = schedule.loc[int(gid)]
    box = json.loads(raw)["boxScoreTraditional"]
    sides = [int(row.source_home_team_id), int(row.source_away_team_id)]
    require(
        row.status == "Final"
        and sides == [box["homeTeamId"], box["awayTeamId"]]
        and set(game.index) == set(sides)
        and [game.at[t, "PTS"] for t in sides] == [row.home_score, row.away_score]
        and all(str(day)[:10] == str(row.game_date)[:10] for day in game.GAME_DATE)
        and row.source_is_neutral in (0, 1),
        "Wrong schedule or game identity",
    )
    neutral = row.source_is_neutral == 1
    if neutral:
        home, away = (game.at[t, "TEAM_ABBREVIATION"] for t in sides)
        # Finder can use the designated matchup for both clubs. Neither this
        # label nor a player's "@" is evidence of the physical venue.
        designated = away + " @ " + home
        require(
            row.site_type == "neutral"
            and row.home_away_designation_trusted == 0
            and row.neutral_site == 1
            and game.at[sides[1], "MATCHUP"] == designated
            and game.at[sides[0], "MATCHUP"]
            in {designated, home + " @ " + away, home + " vs. " + away},
            "Unverified neutral site",
        )
    for i, tid in enumerate(sides):
        played = players.xs(tid, level="TEAM_ID")
        abbr, opp = (game.at[t, "TEAM_ABBREVIATION"] for t in (tid, sides[1 - i]))
        labels = {abbr + (" @ " if i else " vs. ") + opp}
        if neutral:
            labels.add(abbr + " @ " + opp)
        require(
            played.TEAM_ABBREVIATION.eq(abbr).all()
            and played.MATCHUP.nunique(dropna=False) == 1
            and played.MATCHUP.isin(labels).all(),
            "Wrong player side",
        )
    return sides if neutral else None


def review_lines(
    teams, players, added, prior, read, cases, *, prior_player=None, changed=(), schedule=None
):
    """Test each played line. Team totals alone cannot detect offsetting errors.

    NBA season totals and the two team log products corroborate the scope of a
    correction. They are related products, never independent votes. In particular a
    balanced trade of two players' credits needs a unique player/field attribution.
    """
    review = Review()
    review.prior = _changed(players, prior_player)
    previous = prior.get("recovery", {}).get("games", {})
    review.checked = sorted(set(added) | set(review.prior) | set(changed) | set(previous))
    if not review.checked:
        return review

    tf = _final_sides(teams)
    pf = _keyed(players, trial.PLAYER).sort_index()
    if schedule is not None:
        schedule = _keyed(schedule, "game_id")
    candidates = {}
    disputed = defaultdict(set)
    balanced = set()
    base = None
    for gid in review.checked:
        try:
            game = tf.loc[gid]
            raw = read(f"boxscoretraditionalv3/2027/{gid}.json")
            lines = _box_rows(gid, raw, game)
            actual = pf.loc[gid]
            if schedule is not None:
                try:
                    sides = _designation(schedule, gid, raw, game, actual)
                except Exception:
                    raise trial.GameRecoveryError(gid, "identity") from None
                if sides is not None:
                    review.neutral[gid] = sides
            if set(actual.index) != lines.keys():
                # The dedicated interrupted-credit procedure must account for every
                # extra row. No ordinary substitution can discard an appearance.
                if gid not in cases:
                    raise trial.GameRecoveryError(gid, "identity")
                continue
            if gid in cases and gid not in previous:
                continue  # Fully reconstructed from all played lines below.
            earlier = previous.get(gid, {})
            count_only = earlier.get("kind") in {"counts", "event_lineup"} and not earlier[
                "provenance"
            ].get("score_credit")
            original_clocks = {
                tuple(item["key"]): item["original"]
                for item in earlier.get("provenance", {}).get("superseded_fields", [])
                if "original" in item
            }
            recheck = earlier.get("kind") == "counts" and (
                earlier["state"] in {"confirmed", "superseded"}
                or earlier["provenance"].get("reverified_fields")
            )
            totals = actual.groupby(level="TEAM_ID")[list(FIELDS)].sum()
            boxes = defaultdict(float)
            for (tid, _pid), line in lines.items():
                for col, value in line.items():
                    boxes[tid, col] += value
            for row in actual.reset_index().to_dict("records"):
                tid, pid = row["TEAM_ID"], row["PLAYER_ID"]
                for col, box in lines[tid, pid].items():
                    value = row[col]
                    k = gid, tid, pid, col
                    # A rounded box cannot by itself confirm a later change to
                    # the more precise clock in a previously published row.
                    clock = col == "MIN" and prior_player is not None and gid not in added
                    changed_clock = clock and abs(value - prior_player.at[k[:3], "minutes"]) > 1e-7
                    if not changed_clock and (
                        value == box or col == "MIN" and abs(value - box) <= 0.500001 / 60
                    ):
                        continue
                    if col == "TOV" and (gid, tid, pid) in trial.CONFIRMED_TURNOVERS:
                        continue  # separately authenticated scorer books
                    if (
                        gid in previous
                        and not count_only
                        and col in {"MIN", "PLUS_MINUS"}
                        and not earlier["provenance"].get("stint_evidence")
                    ):
                        continue  # kept under clock and substitution review
                    if col == "MIN":
                        paired = totals.at[tid, col]
                        if abs((paired - 240) / 25 - round((paired - 240) / 25)) > 1e-8:
                            cases.add(gid)
                            continue
                    elif col == "PLUS_MINUS":
                        if totals.at[tid, col] != 5 * game.at[tid, col]:
                            cases.add(gid)
                            continue
                    elif totals.at[tid, col] != game.at[tid, col] and not recheck:
                        continue  # the exact-box or recovery path owns a missing count
                    if base is None:
                        doc = json.loads(read(TURNOVER_SOURCES["base"]))
                        base = _keyed(_table(doc, "TeamGameLogs"), trial.SIDE)
                    delta = totals.at[tid, col] - boxes[tid, col]
                    if gid in added and abs(delta) <= (
                        len(actual.loc[tid]) * 0.500001 / 60 if col == "MIN" else 0
                    ):
                        balanced.add(k)
                    if col not in {"MIN", "TOV", "PLUS_MINUS"}:
                        if recheck and (
                            totals.at[tid, col] == base.at[(gid, tid), col]
                            and totals.at[tid, col] != game.at[tid, col]
                        ):
                            # A count can regress after confirmation. Require a new
                            # player-level test before allowing a second episode.
                            disputed[pid, col].add(gid)
                            candidates[k] = dict(box=box, log=value, basis="player_season_totals")
                            continue
                        if base.at[(gid, tid), col] != game.at[tid, col]:
                            if gid in previous:
                                continue
                            raise trial.GameRecoveryError(gid, "revision")
                        # A later, uniquely attributed count change also reflected on
                        # both team products can stand without a new player archive.
                        if (
                            gid not in added
                            and delta == value - box
                            and delta
                            and sum(
                                actual.at[key, col] != other[col]
                                for key, other in lines.items()
                                if key[0] == tid
                            )
                            == 1
                        ):
                            review.revisions[k] = dict(box=box, log=value, basis="paired_team_logs")
                            continue
                    disputed[pid, col].add(gid)
                    candidates[k] = dict(box=box, log=value, basis="player_season_totals")
                    if count_only and col == "MIN" and prior_player is not None:
                        candidates[k]["original"] = float(
                            original_clocks.get(k, prior_player.at[k[:3], "minutes"])
                        )
        except trial.GameRecoveryError:
            raise
        except Exception as exc:
            raise trial.GameRecoveryError(gid, trial.diagnostic(exc, "source")) from None
    if not candidates:
        return review
    try:
        season, review.digest = _rollup(read)
    except Exception as exc:
        raise trial.GameRecoveryError(
            [k[0] for k in candidates], trial.diagnostic(exc, "totals")
        ) from None
    summed = players.groupby("PLAYER_ID")[list(FIELDS)].sum()
    appearances = players.groupby("PLAYER_ID").GAME_ID.nunique()
    alternate = None
    for key, entry in candidates.items():
        gid, tid, pid, col = key
        if (
            pid not in season.index
            or season.at[pid, "GP"] != appearances.at[pid]
            or not pd.notna(season.at[pid, col])
        ):
            raise trial.GameRecoveryError(gid, "totals")
        evidence = float(season.at[pid, col])
        review.totals[pid, col] = evidence
        entry["season"] = evidence
        gap = evidence - summed.at[pid, col]
        multiple = len(disputed[pid, col]) > 1
        if multiple or (key in balanced and abs(gap) <= 1e-7):
            # Offsetting changes across games can cancel exactly in a season sum.
            # Require the separately scoped game product to agree on every credit.
            if multiple and abs(gap) > 1e-7:
                raise trial.GameRecoveryError(disputed[pid, col], "totals")
            if alternate is None:
                try:
                    alternate, review.games_digest = _game_logs(read, pf)
                except Exception as exc:
                    raise trial.GameRecoveryError(
                        disputed[pid, col], trial.diagnostic(exc, "totals")
                    ) from None
            other = float(alternate.at[(gid, tid, pid), col])
            if not pd.notna(other) or other != int(other):
                raise trial.GameRecoveryError(gid, "totals")
            entry["game_log"] = other
            if (multiple and col == "MIN") or abs(other - entry["log"]) > (
                0.500001 if col == "MIN" else 0
            ):
                # LeagueGameLog has rounded minutes and may itself be stale.
                # It can challenge an exposure, never supply exact ticks. Only
                # a complete, unique event replay may settle a clock conflict.
                if col not in {"MIN", "PLUS_MINUS"}:
                    raise trial.GameRecoveryError(disputed[pid, col], "balance")
                cases.add(gid)
                review.event_lineups.add(gid)
                entry["basis"] = "event_lineup_and_season_totals"
            else:
                entry["basis"] = "player_game_and_season_totals"
        if abs(gap) <= 1e-7:
            review.revisions[key] = entry
        elif abs(gap - (entry["box"] - entry["log"])) <= (0.500001 / 60 if col == "MIN" else 0):
            review.disputed[key] = entry
            cases.add(gid)
        else:
            raise trial.GameRecoveryError(gid, "balance")
    return review
