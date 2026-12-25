"""Explain contradictions from immutable game evidence before applying ordinary qualification.

All replacements are confined to consumed fields in memory. Captures, including the
four turnover sources copied to a generation, always retain their original hashes.
"""

import json
import shutil
from collections import Counter

import pandas as pd

from nbatools.operations.daily_evidence import CONTEXT_SOURCES, TURNOVER_SOURCES, sha
from tools import recovery_sources as sources
from tools.daily_data_trial import ADDITIVE, PLAYER, SIDE
from tools.period_event_evidence import require
from tools.recovery_events import SIDES, reconstruct

INPUTS = {**CONTEXT_SOURCES, **TURNOVER_SOURCES}
RATES = {"FG": "fieldGoals", "FG3": "threePointers", "FT": "freeThrows"}


def fingerprint(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def _keyed(frame, keys):
    view = frame.set_index(keys)
    require(view.index.is_unique, "Duplicate statistical identity")
    return view


def classify(teams, players, added, prior, read=None):
    """Cheap local tests. Ordinary count corrections still use just the exact box."""
    games = set(added)
    cases = {
        g
        for g, r in prior.get("recovery", {}).get("games", {}).items()
        if r["state"] != "confirmed"
    }
    current = players[players.GAME_ID.isin(games)]
    if len(current):
        sides = teams[teams.GAME_ID.isin(games)].set_index(SIDE)
        sums = current.groupby(SIDE)[["MIN", "PLUS_MINUS", "PTS"]].sum()
        require(sums.index.sort_values().equals(sides.index.sort_values()), "Missing player sides")
        total = sums.MIN
        expected = 240 + 25 * ((total - 240) / 25).round()
        bad = (total - expected).abs().gt(1e-7) | total.lt(240 - 1e-7)
        bad |= sums.PLUS_MINUS.ne(5 * sides.PLUS_MINUS.reindex(sums.index))
        # Simple count differences use the existing exact-box path. Escalate a
        # loss on both sides or complementary evidence of a broken game clock.
        scoring = sums.PTS.ne(sides.PTS.reindex(sums.index))
        bad |= scoring.groupby(level="GAME_ID").transform("sum").gt(1)
        if read is not None:
            # Both tables are mandatory in every new-slate renewal. No extra requests.
            base, advanced = (
                _keyed(_table(read, k), SIDE).loc[sums.index] for k in ("base", "advanced")
            )
            pace = advanced.POSS.groupby(level="GAME_ID").transform("sum") * 24 / advanced.MIN
            bad |= base.MIN.ne(advanced.MIN) | (advanced.PACE - pace).abs().gt(0.00500001)
            bad |= base.PTS.ne(sides.PTS.reindex(sums.index))
            bad |= advanced.MIN.mul(5).ne(expected)
        cases.update(sums[bad].index.get_level_values("GAME_ID"))
    require(len(cases) <= sources.MAX_CASES, "Recovery game budget exceeded")
    return sorted(cases)


def _table(read, key):
    (table,) = json.loads(read(INPUTS[key]))["resultSets"]
    columns = table["headers"]
    require(
        len(set(columns)) == len(columns)
        and all(len(row) == len(columns) for row in table["rowSet"]),
        "Duplicate or truncated source columns",
    )
    return pd.DataFrame(table["rowSet"], columns=columns)


def _value(v):
    return v.item() if hasattr(v, "item") else v


def _replace(frame, key, field, old, new, changes, source, precision=0):
    original = _value(frame.at[key, field])
    require(type(original) in (int, float) and pd.notna(original), "Non-numeric observation")
    if abs(original - new) <= precision:
        return
    require(abs(original - old) <= precision, f"Unexplained {source} {field} revision")
    changes.append(
        dict(
            source=source,
            key=list(key) if isinstance(key, tuple) else [key],
            field=field,
            observed=original,
            corrected=new,
        )
    )
    frame.at[key, field] = new


def _rates(frame, key, stats, changes, source):
    for prefix, stat in RATES.items():
        name = prefix + "_PCT"
        made, attempts = stats[stat + "Made"], stats[stat + "Attempted"]
        rate = stats[stat + "Percentage"]
        require(
            type(rate) in (float, int)
            and 0 <= rate <= 1
            and (
                abs(made - rate * attempts) <= 0.0005 * attempts + 1e-9 if attempts else rate == 0
            ),
            "Invalid Traditional rate",
        )
        _replace(frame, key, name, _value(frame.at[key, name]), rate, changes, source)


def _game(gid, tf, pf, base, advanced, read, evidence, previous, hashes, changes):
    day = str(tf.loc[gid].GAME_DATE.iloc[0])[:10]
    raw = read(f"boxscoretraditionalv3/2027/{gid}.json")
    box = json.loads(raw)["boxScoreTraditional"]
    facts = reconstruct(gid, day, box, evidence, previous=previous)
    lines, old = facts["lines"], facts["stale"]
    game = evidence["boxscoreadvancedv3"]["boxScoreAdvanced"]
    require(
        game["gameId"] == gid
        and set(tf.loc[gid].index) == set(facts["roster"])
        and set(pf.loc[gid].index) == {(t, i) for t, r in facts["roster"].items() for i in r},
        "Game or player scope differs",
    )
    start = len(changes)
    true_length = facts["minutes"]
    short = true_length - facts["lost"] / 600
    totals = {}
    for k in SIDES:
        side = box[k]
        tid = side["teamId"]
        key = (gid, tid)
        roster = facts["roster"][tid]
        require(
            tf.at[key, "TEAM_ABBREVIATION"] == side["teamTricode"]
            and tf.at[key, "GAME_DATE"] == day
            and (" vs. " in tf.at[key, "MATCHUP"]) == (k == "homeTeam"),
            "Finder date or home side differs",
        )
        for person in side["players"]:
            pid = person["personId"]
            if pid not in roster:
                continue
            index = (*key, pid)
            for field, value in lines[pid].items():
                _replace(
                    pf,
                    index,
                    field,
                    old[pid][field],
                    value,
                    changes,
                    "players",
                    1e-7 if field == "MIN" else 0,
                )
            _rates(pf, index, person["statistics"], changes, "players")
        for col, stat in ADDITIVE.items():
            value = side["statistics"][stat]
            require(tf.at[key, col] == value, "Contradictory Finder count: " + col)
            if col == "TOV":
                require(
                    base.at[key, col] == value + facts["team_only"][tid],
                    "Inclusive turnovers disagree with team-only events",
                )
                continue
            _replace(base, key, col, sum(old[i][col] for i in roster), value, changes, "base")
        for prefix, stat in RATES.items():
            require(
                tf.at[key, prefix + "_PCT"] == side["statistics"][stat + "Percentage"],
                "Finder shooting rate differs",
            )
        require(
            sum(lines[i]["PLUS_MINUS"] for i in roster) == 5 * tf.at[key, "PLUS_MINUS"],
            "Finder margin differs",
        )
        _rates(base, key, side["statistics"], changes, "base")
        _replace(base, key, "MIN", short, true_length, changes, "base", 0.00000051)
        detail = game[k]["statistics"]
        poss = detail["possessions"]
        require(
            game[k]["teamId"] == tid
            and 0 < poss
            and int(poss) == poss
            and advanced.at[key, "POSS"] == poss
            and advanced.at[key, "MIN"] == true_length
            and abs(100 * tf.at[key, "PTS"] / poss - detail["offensiveRating"]) <= 0.05000001,
            "Unverified possession denominator",
        )
        totals[tid] = int(poss)
    for tid in totals:
        _replace(
            advanced,
            (gid, tid),
            "PACE",
            sum(totals.values()) * 24 / short,
            round(sum(totals.values()) * 24 / true_length, 2),
            changes,
            "advanced",
            0.00500001,
        )
    proof = fingerprint(lines)
    state = "recovered"
    if previous:
        require(previous["event"] == evidence["identity"]["event"], "Alternate game changed")
        if proof != previous["solution"]:
            require(
                not facts["gap"] and len(changes) == start,
                "Conflicting official statistical revision",
            )
            state = "superseded"
        elif len(changes) == start and not facts["gap"]:
            state = "confirmed"
        else:
            state = "reverified"
    record = dict(
        state=state,
        solution=proof,
        event=evidence["identity"]["event"],
        period=facts["model_period"],
        lost_ticks=facts["lost"],
        sources=hashes,
        traditional=sha(raw),
        espn_revision=evidence["identity"]["espn_revision"],
    )
    return facts, record


def _aggregates(pf, advanced, bio, season, results, changes):
    """A discrepancy must equal the independently measured loss for the same keys."""
    effects = Counter()
    clocks = Counter()
    for facts in results:
        for pid, line in facts["lines"].items():
            for field in ("PTS", "AST", "REB"):
                effects[pid, field] += line[field] - facts["stale"][pid][field]
        for tid in facts["roster"]:
            clocks[tid] += facts["lost"]
    totals = pf.groupby(level="PLAYER_ID")[["PTS", "AST", "REB"]].sum()
    for (pid, field), delta in effects.items():
        if delta:
            expected = int(totals.at[pid, field])
            _replace(bio, pid, field, expected - delta, expected, changes, "bio")
    pairs = advanced.POSS.groupby(level="GAME_ID").transform("sum")
    for tid, ticks in clocks.items():
        sides = advanced.xs(tid, level="TEAM_ID")
        require(sides.POSS.sum() == season.at[tid, "POSS"], "Season possessions disagree")
        minutes = sides.MIN.sum()
        numerator = pairs.xs(tid, level="TEAM_ID").sum() * 24
        _replace(
            season,
            tid,
            "PACE",
            float(numerator / (minutes - ticks / 600)),
            round(float(numerator / minutes), 2),
            changes,
            "season",
            0.00500001,
        )


class Recovery:
    """A deterministic calculation, repeated from retained originals during restore."""

    def __init__(self, teams, players, read, prior, folder, revision, checked, games):
        tf = _keyed(teams, SIDE).sort_index()
        pf = _keyed(players, PLAYER).sort_index()
        self.tables = {
            name: _keyed(_table(read, name), keys).sort_index()
            for name, keys in [
                ("base", SIDE),
                ("advanced", SIDE),
                ("bio", "PLAYER_ID"),
                ("season", "TEAM_ID"),
            ]
        }
        require(
            all(self.tables[k].index.equals(tf.index) for k in ("advanced", "base")),
            "Recovery game populations differ",
        )
        cases, results, changes = {}, [], []
        require(
            0 < len(games) <= sources.MAX_CASES
            and not folder.is_symlink()
            and {f.name for f in folder.iterdir()} == set(games),
            "Recovery population differs",
        )
        previous = prior.get("recovery", {}).get("games", {})
        for gid in sorted(games):
            require(sources.GAME.fullmatch(gid), "Invalid recovery game")
            documents, hashes = sources.load(folder / gid, revision, checked)
            facts, cases[gid] = _game(
                gid,
                tf,
                pf,
                self.tables["base"],
                self.tables["advanced"],
                read,
                documents,
                previous.get(gid),
                hashes,
                changes,
            )
            results.append(facts)
        _aggregates(
            pf, self.tables["advanced"], self.tables["bio"], self.tables["season"], results, changes
        )
        # A provider may repair its game logs before refreshing season totals.
        if any(row["source"] in {"bio", "season"} for row in changes):
            for record in cases.values():
                if record["state"] == "confirmed":
                    record["state"] = "reverified"
                require(record["state"] != "superseded", "Incomplete official season revision")
        self.players = pf.reset_index()
        self.ledger = dict(policy=1, revision=revision, games=cases, changes=changes)
        self.binding = dict(digest=fingerprint(self.ledger), games=cases)

    def normalized(self, key, frame):
        """Apply only proved field edits on a copy of the matching original table."""
        if key not in self.tables:
            return frame
        keys = self.tables[key].index.names
        copy = _keyed(frame, list(keys))
        for item in self.ledger["changes"]:
            if item["source"] != key:
                continue
            row = item["key"][0] if len(keys) == 1 else tuple(item["key"])
            field = item["field"]
            require(copy.at[row, field] == item["observed"], "Observation changed after proof")
            copy.at[row, field] = item["corrected"]
        return copy.reset_index().loc[:, frame.columns]


def investigate(renewal, teams, players, prior, report, checked):
    games = classify(teams, players, report["added_game_ids"], prior, renewal.read)
    if not games:
        return players
    if players.duplicated(["GAME_ID", "PLAYER_ID"]).any():
        raise ValueError("Duplicate player in a game")
    folder = renewal.folder.parent / "recovery"
    for gid in games:
        require(sources.GAME.fullmatch(gid), "Invalid recovery selection")
        box = json.loads(renewal.read(f"boxscoretraditionalv3/2027/{gid}.json"))[
            "boxScoreTraditional"
        ]
        if renewal.replay:
            src = renewal.exact / "recovery" / gid
            sources.load(src, renewal.revision, checked)
            shutil.copytree(src, folder / gid)
        else:
            day = str(teams.loc[teams.GAME_ID == gid, "GAME_DATE"].iloc[0])[:10]
            previous = prior.get("recovery", {}).get("games", {}).get(gid)
            sources.acquire(
                folder / gid, gid, day, box, renewal.revision, renewal.cache.daily, previous
            )
    recovery = Recovery(
        teams, players, renewal.read, prior, folder, renewal.revision, checked, games
    )
    report["recovery"] = recovery.ledger
    renewal.recovery = recovery
    return recovery.players
