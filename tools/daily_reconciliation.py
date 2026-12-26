"""Explain contradictions from immutable game evidence before applying ordinary qualification.

All replacements are confined to consumed fields in memory. Captures, including the
four turnover sources copied to a generation, always retain their original hashes.
"""

import json
import shutil
from collections import Counter

import pandas as pd

from nbatools.operations.daily_evidence import (
    CONTEXT_SOURCES,
    RECOVERY_CLOCKS,
    TURNOVER_SOURCES,
    changed_evidence,
    sha,
)
from tools import recovery_sources as sources
from tools.daily_data_trial import ADDITIVE, PLAYER, SIDE, GameRecoveryError, diagnostic
from tools.daily_lines import _final_sides, _keyed, review_lines
from tools.period_event_evidence import require
from tools.recovery_box import (
    fingerprint,
    forced_exit,
    score_credit,
    scorer_counts,
    scorer_lineups,
    seconds,
)
from tools.recovery_events import SIDES, _participants, reconstruct
from tools.recovery_possessions import possession_counts

INPUTS = {**CONTEXT_SOURCES, **TURNOVER_SOURCES}
RATES = {"FG": "fieldGoals", "FG3": "threePointers", "FT": "freeThrows"}


def classify(teams, players, added, prior, read=None):
    """Cheap local tests. Ordinary count corrections still use just the exact box."""
    games = set(added)
    cases = set(prior.get("recovery", {}).get("games", {}))
    current = players[players.GAME_ID.isin(games)]
    if len(current):
        sides = _final_sides(teams[teams.GAME_ID.isin(games)])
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
            fields = [c for c in ADDITIVE if c not in {"TOV", "DREB", "REB"}]
            bad |= base[fields].ne(sides[fields].reindex(sums.index)).any(axis=1)
            bad |= advanced.MIN.mul(5).ne(expected)
        cases.update(sums[bad].index.get_level_values("GAME_ID"))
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


def _input_digest(gid, tf, pf, base, advanced):
    # Season ranks and appearance indices legitimately change as games are added.
    # Bind every consumed game cell, independent of archive order or rank churn.
    cells = []
    for frame in (tf, pf, base, advanced):
        columns = [
            c
            for c in (
                "GAME_DATE",
                "MATCHUP",
                "WL",
                "TEAM_ABBREVIATION",
                "MIN",
                "PLUS_MINUS",
                *ADDITIVE,
                "FG_PCT",
                "FG3_PCT",
                "FT_PCT",
                "POSS",
                "PACE",
                "OFF_RATING",
                "DEF_RATING",
                "NET_RATING",
                "TM_TOV_PCT",
                "AST_TO",
            )
            if c in frame
        ]
        cells.append(
            json.loads(
                frame.loc[[gid], columns]
                .reset_index()
                .to_json(orient="split", index=False, double_precision=15)
            )
        )
    return fingerprint(cells)


def _kind(gid, teams, players, base, advanced, box, previous, review=None):
    time = players.groupby(level="TEAM_ID").MIN.sum()
    margins = players.groupby(level="TEAM_ID").PLUS_MINUS.sum()
    if (
        (previous and previous.get("kind", "clock") in {"official", "clock"})
        or not base.MIN.eq(advanced.MIN).all()
        or (advanced.PACE - advanced.POSS.sum() * 24 / advanced.MIN).abs().gt(0.00500001).any()
    ):
        return "clock"
    if (
        (previous and previous.get("kind") in {"substitution", "lineup"})
        or (time - advanced.MIN * 5).abs().gt(1e-7).any()
        or margins.ne(5 * teams.PLUS_MINUS).any()
    ):
        return "lineup"
    if (previous and previous.get("kind") == "event_lineup") or (
        review and gid in review.event_lineups
    ):
        return "event_lineup"
    credit = previous and previous.get("provenance", {}).get("score_credit")
    # A later, balanced reassignment in an otherwise valid count-only game
    # must reprove the previous line *and* the change, not invent a substitution.
    verified = review.revisions if review and previous and previous["kind"] == "counts" else {}
    if players.index.get_level_values("PLAYER_ID").has_duplicates:
        return "credit"
    for k in SIDES:
        for p in box[k]["players"]:
            if p["statistics"]["minutes"]:
                key = box[k]["teamId"], p["personId"]
                if (
                    key not in players.index
                    or (
                        not credit
                        and players.at[key, "PLUS_MINUS"] != p["statistics"]["plusMinusPoints"]
                        and (gid, *key, "PLUS_MINUS") not in verified
                    )
                    or (
                        abs(players.at[key, "MIN"] * 60 - seconds(p["statistics"]["minutes"]))
                        > 0.500001
                        and "original" not in verified.get((gid, *key, "MIN"), {})
                    )
                ):
                    return "substitution"
    if credit and credit["cause"] == "interrupted_trip" and previous.get("kind") == "credit":
        return "credit"
    return "counts"


def _split_credit(gid, pf, facts, evidence, changes):
    """Recognize only a duplicate, zero-time free-throw credit on the opposing side."""
    expected = {(t, i) for t, roster in facts["roster"].items() for i in roster}
    actual = set(pf.loc[gid].index)
    if expected == actual:
        return {}
    extra = actual - expected
    require(len(extra) == 1 and expected <= actual, "Game or player scope differs")
    ((tid, pid),) = extra
    opponent = next(t for t in facts["roster"] if t != tid)
    summary = evidence["boxscoresummaryv3"]["boxScoreSummary"]
    listed = {summary[k]["teamId"]: {p["personId"] for p in summary[k]["players"]} for k in SIDES}
    index = gid, tid, pid
    row = pf.loc[index]
    n = row.FTM
    require(
        (opponent, pid) in expected
        and pid in listed[opponent]
        and pid not in listed[tid]
        and row.MIN == row.PLUS_MINUS == 0
        and 0 < n == row.FTA == row.PTS
        and row.FT_PCT == 1
        and all(row[col] == 0 for col in ADDITIVE if col not in {"FTM", "FTA", "PTS"}),
        "Unexplained duplicate player",
    )
    # Both the duplicated player and a unique actual shooter on the wrong
    # side must be missing those precise credits in the raw game logs.
    for t in (tid, opponent):
        missing = []
        for i in facts["roster"][t]:
            gap = {
                c: v - pf.at[(gid, t, i), c]
                for c, v in facts["lines"][i].items()
                if v != pf.at[(gid, t, i), c]
            }
            if gap:
                require(gap == dict(FTM=n, FTA=n, PTS=n), "Unexplained split credit")
                missing.append(i)
        require(len(missing) == 1 and (t == tid or missing == [pid]), "Ambiguous split credit")
    observed = {c: _value(row[c]) for c in (*ADDITIVE, "MIN", "PLUS_MINUS", "FT_PCT")}
    changes.append(
        dict(
            source="players",
            key=list(index),
            field="split_credit",
            observed=observed,
            corrected=None,
        )
    )
    pf.drop(index, inplace=True)
    return {tid: (pid, int(n))}


def _count_lines(gid, pf, box, evidence, facts, day, previous, changes, review):
    split = _split_credit(gid, pf, facts, evidence, changes)
    earlier = previous and previous.get("provenance", {}).get("score_credit")
    rows = evidence["playbyplayv3"]["game"]["actions"]
    missing = {
        i
        for t, roster in facts["roster"].items()
        for i in roster
        if facts["lines"][i]["FTM"] != pf.at[(gid, t, i), "FTM"]
    }
    entry = any(
        a["actionType"] == "Free Throw"
        and a["personId"] in missing
        and a["subType"] == "Free Throw Technical"
        and any(
            b["actionType"] == "Substitution"
            and b["period"] == a["period"]
            and b["clock"] == a["clock"]
            and b["teamId"] == a["teamId"]
            for b in rows[: a["actionId"] - 1]
        )
        for a in rows
    )
    if split or earlier or entry:
        alternate = _participants(box, evidence["espn"], day)[4] if split else None
        score_credit(
            box, rows, facts, pf.loc[gid], alternate=alternate, previous=earlier, split=split
        )
        return split
    for k in SIDES:
        for p in box[k]["players"]:
            if not p["statistics"]["minutes"]:
                continue
            key = gid, box[k]["teamId"], p["personId"]
            line = facts["lines"][p["personId"]]
            verified = review.revisions if previous and review else {}
            clock = verified.get((*key, "MIN"), {}).get("original", pf.at[key, "MIN"])
            line.update(MIN=float(clock), PLUS_MINUS=p["statistics"]["plusMinusPoints"])
            require(
                abs(line["MIN"] * 60 - seconds(p["statistics"]["minutes"])) <= 0.500001
                and (
                    line["PLUS_MINUS"] == pf.at[key, "PLUS_MINUS"]
                    or (*key, "PLUS_MINUS") in verified
                ),
                "Count correction requires a separate clock proof",
            )
    return split


def _excess_minutes(gid, pf, facts, tid, recipient, disputed):
    """An impossible log exposure requires an exact paired stint, never clipping."""
    require(
        not facts.get("rotation_pending") and not facts.get("traditional_pending"),
        "Unverified rotation or box",
    )
    diff = {}
    for pid in facts["roster"][tid]:
        for col in ("MIN", "PLUS_MINUS"):
            key = gid, tid, pid, col
            delta = pf.at[key[:3], col] - facts["lines"][pid][col]
            if abs(delta) > 1e-7:
                # The caller also checks each repaired value against the box and
                # against the complete player season, after all games are solved.
                require(
                    key in disputed and disputed[key]["log"] == pf.at[key[:3], col],
                    "Unsupported minute revision",
                )
                diff[pid, col] = delta
    others = {i for i, col in diff if i != recipient}
    require(len(others) == 1, "Unpaired excess minutes")
    (player,) = others
    minutes = diff[recipient, "MIN"]
    margin = diff.get((recipient, "PLUS_MINUS"), 0)
    require(
        minutes > 0
        and abs(diff.get((player, "MIN"), 0) + minutes) <= 1e-7
        and diff.get((player, "PLUS_MINUS"), 0) == -margin,
        "Unbalanced stint credits",
    )
    matched = [
        (start, end)
        for i, start, end, pm in facts.get("stints", {}).get(tid, ())
        if i == player and abs((end - start) / 600 - minutes) <= 1e-7 and pm == margin
    ]
    require(len(matched) == 1, "Excess minutes lack a unique rotation stint")
    ((start, end),) = matched
    facts.setdefault("stint_evidence", []).append(
        dict(
            team_id=tid,
            player_id=player,
            overcredited=recipient,
            start_tick=start,
            end_tick=end,
            plus_minus=int(margin),
        )
    )


def _baseline(gid, pf, facts, kind, previous, disputed):
    """Explain only credited fields. No vote is taken among copies of NBA tables."""
    if "stale" in facts and kind not in {"official", "lineup"}:
        return
    old = {i: line.copy() for i, line in facts["lines"].items()}
    for t, roster in facts["roster"].items():
        for i in roster:
            row = pf.loc[(gid, t, i)]
            for col, value in facts["lines"][i].items():
                raw = _value(row[col])
                if col in ADDITIVE:
                    require(
                        0 <= raw
                        and raw == int(raw)
                        and (raw <= value or (gid, t, i, col) in disputed),
                        "Unsupported count revision",
                    )
                elif col == "MIN":
                    require(
                        0 <= value <= facts["minutes"] and 0 <= raw, "Unsupported minute revision"
                    )
                    if raw > facts["minutes"]:
                        require(kind in {"lineup", "official"}, "Unsupported minute revision")
                        _excess_minutes(gid, pf, facts, t, i, disputed)
                old[i][col] = raw
    same = previous and previous["solution"] == fingerprint(facts["lines"])
    if kind in {"lineup", "official"} and not same:
        # Do not overwrite a balanced scoring-credit redistribution with
        # an older whole box just because another clock needs correction.
        for tid, roster in facts["roster"].items():
            differences = [old[i]["PLUS_MINUS"] - facts["lines"][i]["PLUS_MINUS"] for i in roster]
            require(
                not any(differences)
                or sum(differences) != 0
                or all(
                    (gid, tid, i, "PLUS_MINUS") in disputed
                    for i in roster
                    if old[i]["PLUS_MINUS"] != facts["lines"][i]["PLUS_MINUS"]
                ),
                "Conflicting balanced scoring credit revision",
            )
    if same and "lag" in previous:
        # A partial repair may move an outstanding cell from its observed
        # value to the proved value. Never adopt a newly damaged cell as a
        # new baseline for an otherwise unchanged proof.
        old = {i: line.copy() for i, line in facts["lines"].items()}
        for i, fields in previous.get("lag", {}).items():
            old[int(i)].update(fields)
        for (game, tid, pid, col), row in disputed.items():
            if game == gid and kind == "counts" and col in ADDITIVE:
                require(
                    pid in facts["roster"][tid]
                    and row["box"] == facts["lines"][pid][col]
                    and pf.at[(gid, tid, pid), col] == row["log"],
                    "Unverified new count dispute",
                )
                old[pid][col] = row["log"]
    facts["stale"] = old


def _supersede(gid, facts, previous, review):
    """A later verified credit never supplies missing playing time or possession evidence."""
    if not previous or not review:
        return []
    revisions = [
        (key, row)
        for key, row in review.revisions.items()
        if key[0] == gid and facts["lines"][key[2]][key[3]] != row["log"]
    ]
    if not revisions:
        return []
    event_solution = fingerprint(facts["lines"])
    require(
        event_solution == previous.get("event_solution", previous["solution"]),
        "Competing event and log revisions",
    )
    for (_game, tid, pid, col), row in revisions:
        value = row["log"]
        valid = (
            col in ADDITIVE
            and value >= 0
            and value == int(value)
            or previous["kind"] in {"counts", "event_lineup"}
            and (
                col == "MIN"
                and "original" in row
                and 0 <= value <= facts["minutes"]
                or col == "PLUS_MINUS"
                and value == int(value)
            )
        )
        require(
            valid
            and pid in facts["roster"][tid]
            and facts["lines"][pid][col] == row.get("original", row["box"]),
            "Unverified subsequent credit",
        )
        facts["lines"][pid][col] = float(value) if col == "MIN" else int(value)
        if "stale" in facts:
            facts["stale"][pid][col] = facts["lines"][pid][col]
    facts["event_solution"] = event_solution
    return [dict(key=list(key), **row) for key, row in sorted(revisions)]


def _verified_rates(frame, key, stats, revisions):
    if not revisions:
        return stats
    updated = stats.copy()
    for prefix, stat in RATES.items():
        for suffix, metric in [("M", "Made"), ("A", "Attempted")]:
            if any(r["key"] == [*key, prefix + suffix] for r in revisions):
                updated[stat + metric] = int(frame.at[key, prefix + suffix])
                updated[stat + "Percentage"] = float(frame.at[key, prefix + "_PCT"])
    return updated


def _verify_secondary_changes(gid, facts, hashes, pf, previous):
    """Admit only official event reassignments corroborated by box and current player logs."""
    if not facts.get("revised_credits"):
        return
    require(
        previous
        and previous["sources"].get("espn") == hashes.get("espn")
        and facts["alternate_solution"]
        == previous.get("alternate_solution", previous.get("event_solution", previous["solution"])),
        "Different retained credit witness",
    )
    for change in facts["revised_credits"]:
        field = change["field"]
        for pid in (change["prior"], change["official"]):
            if pid is None:
                continue
            (tid,) = [t for t, roster in facts["roster"].items() if pid in roster]
            require(
                pf.at[(gid, tid, pid), field] == facts["lines"][pid][field],
                "Latest player log does not confirm revised event credit",
            )


def _game(gid, tf, pf, base, advanced, read, evidence, previous, hashes, changes, review):
    day = str(tf.loc[gid].GAME_DATE.iloc[0])[:10]
    raw = read(f"boxscoretraditionalv3/2027/{gid}.json")
    box = json.loads(raw)["boxScoreTraditional"]
    stamp = evidence["identity"]
    kind = stamp.get("kind", "clock")
    needed = _kind(
        gid, tf.loc[gid], pf.loc[gid], base.loc[gid], advanced.loc[gid], box, previous, review
    )
    require(
        kind in {"official", "clock"}
        or (needed != "clock" and (kind in {"lineup", "substitution"} or kind == needed)),
        "Insufficient evidence for clock or advanced discrepancy",
    )
    inputs = _input_digest(gid, tf, pf, base, advanced)
    start = len(changes)
    observed_totals = pf.loc[gid].groupby(level="PLAYER_ID")[["PTS", "AST", "REB"]].sum()
    split = {}
    if kind in {"counts", "credit", "substitution", "event_lineup"}:
        facts = scorer_counts(gid, day, box, evidence)
        if kind in {"counts", "credit"}:
            split = _count_lines(gid, pf, box, evidence, facts, day, previous, changes, review)
        elif kind == "event_lineup":
            # A disputed log is never repaired by this route. Every possession
            # of playing time and each point of margin must already match.
            scorer_lineups(box, evidence["playbyplayv3"]["game"]["actions"], facts)
        else:
            alternate = _participants(box, evidence["espn"], day)[4]
            facts = forced_exit(box, evidence, facts, alternate)
    else:
        facts = reconstruct(
            gid,
            day,
            box,
            evidence,
            previous=previous,
            traditional_sha256=sha(raw),
            rotation_sha256=hashes.get("gamerotation"),
        )
        require(kind != "clock" or facts["gap"], "Missing clock gap for alternate reconstruction")
    require(
        set(tf.loc[gid].index) == set(facts["roster"])
        and set(pf.loc[gid].index)
        == {(t, i) for t, roster in facts["roster"].items() for i in roster},
        "Game or player scope differs",
    )
    _verify_secondary_changes(gid, facts, hashes, pf, previous)
    if kind == "event_lineup":
        require(
            all(
                abs(pf.at[(gid, tid, pid), field] - facts["lines"][pid][field])
                <= (1e-7 if field == "MIN" else 0)
                for tid, roster in facts["roster"].items()
                for pid in roster
                for field in ("MIN", "PLUS_MINUS")
            ),
            "Conflicting player clocks or margins after event replay",
        )
    revisions = _supersede(gid, facts, previous, review)
    _baseline(gid, pf, facts, kind, previous, review.disputed if review else {})
    lines, old = facts["lines"], facts["stale"]
    proof = fingerprint(lines)
    same = previous and previous["solution"] == proof
    rounded = []
    if same and kind in {"official", "lineup"} and not facts["gap"]:
        for tid, roster in facts["roster"].items():
            for pid in sorted(roster):
                observed = float(pf.at[(gid, tid, pid), "MIN"])
                precise = lines[pid]["MIN"]
                if (
                    1e-7 < abs(observed - precise) < 0.5 / 60 - 1e-9
                    and abs(observed * 60 - round(precise * 60)) < 1e-7
                ):
                    # Only a uniquely rounded whole second matching the previously
                    # proved and now official rotation can be renormalized.
                    old[pid]["MIN"] = observed
                    rounded.append(pid)
    if same and previous.get("split"):
        split = {int(t): value for t, value in previous["split"].items()}
    facts["split"] = split
    if same and not facts["lost"] and previous["state"] not in {"confirmed", "superseded"}:
        # A repaired event timeline can precede repair of Base or season products.
        facts["lost"] = previous["lost_ticks"]
        facts["model_period"] = previous["period"]
    true_length = facts["minutes"]
    facts["observed_ticks"] = {
        tid: round((true_length - float(base.at[(gid, tid), "MIN"])) * 600)
        for tid in facts["roster"]
    }
    facts["observed_effect"] = {
        (pid, field): values[field] - int(observed_totals.at[pid, field])
        for pid, values in lines.items()
        for field in ("PTS", "AST", "REB")
    }
    short = true_length - facts["lost"] / 600
    totals = {}
    game = evidence.get("boxscoreadvancedv3", {}).get("boxScoreAdvanced")
    if game:
        require(game["gameId"] == gid, "Advanced identity differs")
        possessions = possession_counts(
            evidence["playbyplayv3"]["game"]["actions"],
            {box[k]["teamId"]: box[k] for k in SIDES},
        )
    for k in SIDES:
        side = box[k]
        tid = side["teamId"]
        key = (gid, tid)
        roster = facts["roster"][tid]
        require(
            tf.at[key, "TEAM_ABBREVIATION"] == side["teamTricode"]
            and tf.at[key, "GAME_DATE"] == day
            and (
                (" vs. " in tf.at[key, "MATCHUP"]) == (k == "homeTeam")
                or (review and gid in review.neutral)
            ),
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
            _rates(
                pf,
                index,
                _verified_rates(pf, index, person["statistics"], revisions),
                changes,
                "players",
            )
        for col, stat in ADDITIVE.items():
            value = side["statistics"][stat]
            if revisions:
                value = sum(lines[i][col] for i in roster)
            require(tf.at[key, col] == value, "Contradictory Finder count: " + col)
            if col == "TOV":
                require(
                    base.at[key, col] == value + facts["team_only"][tid],
                    "Inclusive turnovers disagree with team-only events",
                )
                continue
            observed = sum(old[i][col] for i in roster)
            if tid in split and col in {"FTM", "FTA", "PTS"}:
                observed += split[tid][1]
            _replace(base, key, col, observed, value, changes, "base")
        team_stats = _verified_rates(
            tf,
            key,
            side["statistics"],
            [dict(key=[gid, tid, r["key"][-1]]) for r in revisions if r["key"][1] == tid],
        )
        for prefix, stat in RATES.items():
            require(
                tf.at[key, prefix + "_PCT"] == team_stats[stat + "Percentage"],
                "Finder shooting rate differs",
            )
        require(
            sum(lines[i]["PLUS_MINUS"] for i in roster) == 5 * tf.at[key, "PLUS_MINUS"],
            "Player margins disagree with final scores",
        )
        _rates(base, key, team_stats, changes, "base")
        _replace(base, key, "MIN", short, true_length, changes, "base", 0.00000051)
        require(advanced.at[key, "MIN"] == true_length, "Advanced game length differs")
        if not game:
            continue
        detail = game[k]["statistics"]
        poss = detail["possessions"]
        require(
            game[k]["teamId"] == tid
            and 0 < poss
            and int(poss) == poss
            and advanced.at[key, "POSS"] == poss == possessions[tid]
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
    details = {}
    if "runs" in stamp:
        details["summary_facts"] = sources.summary_facts(evidence["boxscoresummaryv3"])
    research = bool(changed_evidence(dict(sources=hashes, **details), previous))
    pending = facts.get("traditional_pending", False)
    rotation_pending = facts.get("rotation_pending", False)
    fixed = (
        len(changes) == start
        and not pending
        and not rotation_pending
        and not facts["gap"]
        and kind != "substitution"
    )
    state = "recovered"
    reverified = []
    if previous:
        if previous.get("event") and stamp.get("event"):
            require(previous["event"] == stamp["event"], "Alternate game changed")
        if not same or previous.get("possessions", {}) != {str(t): n for t, n in totals.items()}:
            require(
                fixed
                or (
                    (revisions or facts.get("revised_credits"))
                    and previous["state"] not in {"confirmed", "superseded"}
                    and previous["possessions"] == {str(t): n for t, n in totals.items()}
                ),
                "Conflicting official statistical revision",
            )
            state = "superseded" if fixed else "reopened"
        elif fixed:
            state = "confirmed"
        elif previous["state"] in {"confirmed", "superseded"}:
            # Never recycle an old lag as permission for a later regression.
            # Reopen only the exact fields confirmed anew by event accounting,
            # the unchanged Traditional box and field-specific season totals.
            keys = {
                (gid, *c["key"][1:], c["field"])
                for c in changes[start:]
                if c["source"] == "players"
            }
            require(
                kind == previous["kind"] == "counts"
                and review
                and keys
                and previous["traditional"] == sha(raw)
                and keys <= review.disputed.keys()
                and all(
                    c["source"] in {"players", "base"}
                    and c["field"] in ADDITIVE
                    and any(k[1] == c["key"][1] and k[3] == c["field"] for k in keys)
                    for c in changes[start:]
                ),
                "Conflicting official statistical revision",
            )
            reverified = [dict(key=list(k), **review.disputed[k]) for k in sorted(keys)]
            state = "reopened"
        elif (
            previous.get("inputs") == inputs
            and previous["traditional"] == sha(raw)
            and not research
        ):
            state = "settled"
        else:
            state = "reopened"
    lag = {}
    for i, line in lines.items():
        diff = {c: v for c, v in old[i].items() if v != line[c]}
        if diff:
            lag[str(i)] = diff
    if previous and previous["state"] in {"confirmed", "superseded"} and not reverified:
        # A finished episode does not authorize season corrections in perpetuity.
        facts["stale"] = lines
        facts["split"] = {}
        facts["lost"] = 0
        facts["model_period"] = None
        lag, split = {}, {}
    record = dict(
        kind=kind,
        state=state,
        solution=proof,
        inputs=inputs,
        investigated=research,
        event=stamp.get("event"),
        period=facts["model_period"],
        lost_ticks=facts["lost"],
        sources=hashes,
        **details,
        traditional=sha(raw),
        espn_revision=stamp.get("espn_revision"),
        lag=lag,
        split={str(t): list(v) for t, v in split.items()},
        possessions={str(t): n for t, n in totals.items()},
        provenance=dict(
            counts="official_event_credits_and_box",
            traditional_clock_pending=pending,
            official_game_logs_aligned=not any(c["source"] == "players" for c in changes[start:]),
            possession_basis="event_changes_of_control" if game else "unchanged",
            pace_basis="paired_possessions_per_48_minutes" if game else "unchanged",
            clock_unit="decisecond",
            clock_basis=RECOVERY_CLOCKS[kind],
            substitutions=facts["anchors"],
            independent_event_feeds=False,
            event_lineage="shared_identifiers" if stamp.get("event") else "official",
            score_credit=facts.get("score_credit"),
            exact_official_clock=None
            if kind in {"counts", "credit"}
            else kind in {"official", "lineup"},
            affected_fields=sorted({c["field"] for c in changes[start:]}),
            display_score_conflicts=facts["snapshots"],
        ),
    )
    if rotation_pending:
        record["provenance"].update(
            rotation_pending=True,
            clock_basis="repaired_events_and_retained_stints",
            exact_official_clock=False,
        )
    if rounded:
        record["provenance"]["rounded_player_seconds"] = sorted(rounded)
    if facts.get("heave_blocks"):
        record["provenance"]["team_heave_blocks"] = facts["heave_blocks"]
    if facts.get("stint_evidence"):
        record["provenance"]["stint_evidence"] = facts["stint_evidence"]
    if facts.get("revised_credits"):
        record["alternate_solution"] = facts["alternate_solution"]
        record["provenance"]["revised_event_credits"] = facts["revised_credits"]
    if revisions:
        record["event_solution"] = facts["event_solution"]
        record["provenance"]["superseded_fields"] = revisions
    if reverified:
        record["provenance"]["reverified_fields"] = reverified
    if "espn_source" in stamp:
        record["espn_source"] = stamp["espn_source"]
    if "original_revisions" in stamp:
        record["original_revisions"] = stamp["original_revisions"]
    if "attempt_proofs" in stamp:
        record["attempt_proofs"] = stamp["attempt_proofs"]
    if review and gid in review.historical_boxes:
        record["traditional_revision"] = review.historical_boxes[gid]
    if "runs" in stamp:
        record["investigation_runs"] = stamp["runs"]
    return facts, record


def _aggregates(pf, advanced, bio, season, results, changes, cases):
    """A discrepancy must equal the independently measured loss for the same keys."""
    effects, actual, clocks, current = Counter(), Counter(), Counter(), Counter()
    dependencies = {}
    for gid, facts in zip(cases, results, strict=True):
        dependencies[gid] = set()
        actual.update(facts["observed_effect"])
        current.update(facts["observed_ticks"])
        for pid, line in facts["lines"].items():
            for field in ("PTS", "AST", "REB"):
                change = line[field] - facts["stale"][pid][field]
                effects[pid, field] += change
                if change and not facts["observed_effect"][pid, field]:
                    dependencies[gid].add(("bio", pid, field))
        for pid, count in facts["split"].values():
            effects[pid, "PTS"] -= count
        for tid in facts["roster"]:
            clocks[tid] += facts["lost"]
            if facts["lost"] and not facts["observed_ticks"][tid]:
                dependencies[gid].add(("season", tid, "PACE"))
    totals = pf.groupby(level="PLAYER_ID")[["PTS", "AST", "REB"]].sum()
    # A partial repair may already be reflected in season totals. Accept
    # exactly the measured raw sum or the fully explained earlier deficit.
    delayed = set()
    for (pid, field), delta in effects.items():
        if delta or actual[pid, field]:
            expected = int(totals.at[pid, field])
            raw_sum = expected - actual[pid, field]
            old = expected - delta
            if bio.at[pid, field] == raw_sum:
                old = raw_sum
            elif bio.at[pid, field] != expected:
                delayed.add(("bio", pid, field))
            _replace(bio, pid, field, old, expected, changes, "bio")
    pairs = advanced.POSS.groupby(level="GAME_ID").transform("sum")
    for tid, ticks in clocks.items():
        sides = advanced.xs(tid, level="TEAM_ID")
        require(sides.POSS.sum() == season.at[tid, "POSS"], "Season possessions disagree")
        minutes = sides.MIN.sum()
        numerator = pairs.xs(tid, level="TEAM_ID").sum() * 24
        uncorrected = numerator / (minutes - current[tid] / 600)
        if abs(uncorrected - season.at[tid, "PACE"]) <= 0.00500001:
            ticks = current[tid]
        elif abs(numerator / minutes - season.at[tid, "PACE"]) > 0.00500001:
            delayed.add(("season", tid, "PACE"))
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
    edits = {
        (c["source"], c["key"][0], c["field"]) for c in changes if c["source"] in {"bio", "season"}
    }
    for gid, facts in zip(cases, results, strict=True):
        attributable = (
            (delayed & dependencies[gid])
            | {
                ("bio", pid, field)
                for (pid, field), amount in facts["observed_effect"].items()
                if amount
            }
            | {("season", tid, "PACE") for tid, ticks in facts["observed_ticks"].items() if ticks}
        )
        fields = {f"{table}.{field}" for table, _, field in edits & attributable}
        cases[gid]["provenance"]["season_adjustments"] = sorted(fields)
        if fields:
            require(cases[gid]["state"] != "superseded", "Incomplete official season revision")
            if cases[gid]["state"] == "confirmed":
                cases[gid]["state"] = "reopened"


class Recovery:
    """A deterministic calculation, repeated from retained originals during restore."""

    def __init__(
        self,
        teams,
        players,
        read,
        prior,
        folder,
        revision,
        checked,
        games,
        *,
        diagnostics=False,
        review=None,
    ):
        tf = _final_sides(teams)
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
            0 < len(games)
            and len(set(games)) == len(games)
            and not folder.is_symlink()
            and {f.name for f in folder.iterdir()} == set(games),
            "Recovery population differs",
        )
        previous = prior.get("recovery", {}).get("games", {})
        for gid in sorted(games):
            require(sources.GAME.fullmatch(gid), "Invalid recovery game")
            try:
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
                    review,
                )
            except Exception as exc:
                if not diagnostics:
                    raise
                raise GameRecoveryError(gid, diagnostic(exc, "counts")) from None
            results.append(facts)
        fresh = [gid for gid in cases if cases[gid]["investigated"]]
        durable = all("investigation_runs" in case for case in cases.values())
        if any("investigation_runs" in case for case in cases.values()):
            from nbatools.operations.daily_evidence import validate_investigations

            runs = {}
            for gid, case in cases.items():
                try:
                    require("investigation_runs" in case, "Incomplete investigation revision")
                    validate_investigations(
                        {gid: case},
                        previous,
                        revision,
                        prior.get("current_inputs", {}).get("revision"),
                        runs=runs,
                    )
                except Exception as exc:
                    if not diagnostics:
                        raise
                    raise GameRecoveryError(gid, diagnostic(exc, "revision")) from None
        elif len(fresh) > sources.MAX_CASES:
            raise GameRecoveryError(fresh, "budget")
        try:
            _aggregates(
                pf,
                self.tables["advanced"],
                self.tables["bio"],
                self.tables["season"],
                results,
                changes,
                cases,
            )
        except Exception as exc:
            if not diagnostics:
                raise
            # A season mismatch can concern a newly arriving game that is
            # unrelated to any older reconstruction. Identify the real scope.
            affected = set(games)
            if "possessions" in str(exc).lower():
                summed = self.tables["advanced"].POSS.groupby(level="TEAM_ID").sum()
                inconsistent = summed.ne(self.tables["season"].POSS.reindex(summed.index))
                if inconsistent.any():
                    team_ids = set(summed.index[inconsistent])
                    affected = set(teams.loc[teams.TEAM_ID.isin(team_ids), "GAME_ID"])
                    if review and affected.intersection(review.checked):
                        affected.intersection_update(review.checked)
            raise GameRecoveryError(affected, "aggregate") from None
        self.players = pf.reset_index()
        if review is not None:
            review.require_repairs(self.players)
        self.ledger = dict(
            policy=3 if durable else 2, revision=revision, games=cases, changes=changes
        )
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


def plan(teams, players, prior, read, added, *, prior_player=None, schedule=None, changed=()):
    try:
        games = set(classify(teams, players, added, prior, read))
        review = review_lines(
            teams,
            players,
            added,
            prior,
            read,
            games,
            prior_player=prior_player,
            schedule=schedule,
            changed=changed,
        )
    except GameRecoveryError:
        raise
    except Exception as exc:
        if not added:
            raise
        raise GameRecoveryError(added, diagnostic(exc, "counts")) from None
    return sorted(games), review


def investigate(
    renewal, teams, players, prior, report, checked, *, prior_player=None, schedule=None
):
    games, review = plan(
        teams,
        players,
        prior,
        renewal.read,
        report["added_game_ids"],
        prior_player=prior_player,
        schedule=schedule,
        changed=getattr(renewal, "changed_boxes", ()),
    )
    renewal.review = review
    review.historical_boxes = {
        name.split("/")[-1][:-5]: revision
        for name, (revision, _) in getattr(renewal, "missing", {}).items()
    }
    if len(review.checked) + bool(review.digest) + bool(review.games_digest) > 64:
        earlier = getattr(renewal, "carried", {})
        for gid in review.checked:
            name = f"boxscoretraditionalv3/2027/{gid}.json"
            if name in earlier:
                review.carried[gid] = earlier[name][0]
    report["player_check"] = review.record()
    (renewal.folder.parent / "player-check.json").write_text(
        json.dumps(report["player_check"], sort_keys=True, allow_nan=False)
    )
    if not games:
        return players
    folder = renewal.folder.parent / "recovery"
    if not renewal.replay:
        cache = renewal.cache if hasattr(renewal.cache, "data") else None
        if cache:
            pending = cache.data.get("investigations", {})
            for gid in list(pending):
                if gid not in games:
                    del pending[gid]
            cache.save()
        acquisition = sources.Acquisition(
            renewal.revision,
            renewal.cache.daily,
            renewal.previous_folder,
            cache=cache,
            prior_revision=prior.get("current_inputs", {}).get("revision"),
        )
        tf, pf = _final_sides(teams), _keyed(players, PLAYER).sort_index()
        base, advanced = (
            _keyed(_table(renewal.read, k), SIDE).sort_index() for k in ("base", "advanced")
        )
    for gid in games:
        require(sources.GAME.fullmatch(gid), "Invalid recovery selection")
        try:
            box = json.loads(renewal.read(f"boxscoretraditionalv3/2027/{gid}.json"))[
                "boxScoreTraditional"
            ]
            if renewal.replay:
                src = renewal.exact / "recovery" / gid
                sources.load(src, renewal.revision, checked)
                shutil.copytree(src, folder / gid)
            else:
                day = str(tf.loc[gid].GAME_DATE.iloc[0])[:10]
                previous = prior.get("recovery", {}).get("games", {}).get(gid)
                kind = _kind(
                    gid,
                    tf.loc[gid],
                    pf.loc[gid],
                    base.loc[gid],
                    advanced.loc[gid],
                    box,
                    previous,
                    review,
                )
                acquisition.acquire(folder / gid, gid, day, box, previous, kind)
        except Exception as exc:
            raise GameRecoveryError(gid, diagnostic(exc, "source")) from None
    try:
        recovery = Recovery(
            teams,
            players,
            renewal.read,
            prior,
            folder,
            renewal.revision,
            checked,
            games,
            diagnostics=True,
            review=review,
        )
    except GameRecoveryError as exc:
        if not renewal.replay and exc.reason not in {"budget", "aggregate", "transport"}:
            for game in exc.games:
                if game not in prior.get("recovery", {}).get("games", {}):
                    acquisition.dispute_alternate(game)
        raise
    report["recovery"] = recovery.ledger
    if not renewal.replay:
        acquisition.retain_verified(recovery.binding["games"])
    if len(recovery.players) != len(players):
        report.update(raw_player_rows=len(players), player_rows=len(recovery.players))
    renewal.recovery = recovery
    return recovery.players
