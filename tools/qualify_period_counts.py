"""Derive NBA count credits using complete play-by-play and whole game evidence."""

from __future__ import annotations

import json
import re
from collections import Counter

from tools.period_event_evidence import (
    _alias,
    event_clock,
    period_facts,
    player_aliases,
    require,
    same_clock_score_evidence,
)
from tools.season_rollover_core_bridge import FIELDS

FIELDS_BY_COLUMN = {v.lower(): k for k, v in FIELDS.items()}
RATE_FIELDS = ("usg_pct", "ast_pct", "reb_pct", "tov_pct")
COUNT_FIELDS = (
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
    "pts",
    "oreb",
    "dreb",
    "reb",
    "ast",
    "stl",
    "blk",
    "tov",
)


def count_events(raw, whole_raw):
    """Literal event credits, checked against paired actions; no suffix arithmetic."""
    whole = json.loads(whole_raw)["boxScoreTraditional"]
    gid = whole["gameId"]
    teams = {whole[s]["teamId"]: whole[s] for s in ("homeTeam", "awayTeam")}
    final = {t: x["statistics"]["points"] for t, x in teams.items()}
    document = json.loads(raw)["game"]
    require(document["gameId"] == gid, "Event game differs")
    rows = document["actions"]
    try:
        facts = period_facts(raw, game_id=gid, final_teams=final)
    except ValueError as exc:
        strict_error = str(exc)
        require(strict_error == "Unexplained event score change", strict_error)
        try:
            proof = same_clock_score_evidence(raw, game_id=gid, final_teams=final)
            facts = period_facts(raw, game_id=gid, final_teams=final, score_snapshots=proof)
            facts["score_metadata_evidence"] = proof
        except ValueError:
            # Count extraction is not a certificate for an event scoreboard or
            # on-court chronology. Preserve the strict failure. Only a separately
            # corroborated nonshooting vector may use this narrower evidence.
            facts = dict(strict_score_validation=False, strict_error=strict_error)
    previous = (1, event_clock("PT12M00S"))
    starts, ends = set(), set()
    for index, row in enumerate(rows, 1):
        q, clock = row["period"], event_clock(row["clock"])
        require(0 <= clock <= (720 if q <= 4 else 300), "Count event clock outside period")
        require(
            row["actionId"] == index and type(q) is int and 1 <= q <= 14,
            "Count event sequence malformed",
        )
        require(
            q == previous[0]
            and clock <= previous[1]
            or q == previous[0] + 1
            and clock == (720 if q <= 4 else 300),
            "Count events reordered or missing boundary",
        )
        if row["actionType"] == "period":
            if row["subType"] == "start":
                require(clock == (720 if q <= 4 else 300), "Period start clock differs")
                require(q not in starts, "Duplicate count period start")
                starts.add(q)
            elif row["subType"] == "end":
                require(clock == 0, "Period end clock differs")
                if q in ends:
                    omit = {"actionId", "actionNumber", "videoAvailable"}
                    require(
                        index == len(rows)
                        and index > 1
                        and {k: v for k, v in row.items() if k not in omit}
                        == {k: v for k, v in rows[index - 2].items() if k not in omit},
                        "Conflicting or nonterminal duplicate period end",
                    )
                ends.add(q)
        previous = q, clock
    require(
        starts == ends == set(range(1, rows[-1]["period"] + 1)),
        "Count event period coverage incomplete",
    )
    counts, evidence = literal_credits(rows, teams)
    return counts, evidence, facts


def literal_credits(rows, teams, *, exact_suffix=False, heave_blocks=None):
    """Extract paired credits only. Callers must separately prove period coverage."""
    aliases = {tid: player_aliases(team, exact_suffix=exact_suffix) for tid, team in teams.items()}
    identities = {(tid, p["personId"]) for tid, team in teams.items() for p in team["players"]}
    counts, evidence = Counter(), []
    last_shot = None
    for index, r in enumerate(rows):
        tid, pid, q = r["teamId"], r["personId"], r["period"]
        kind, desc = r["actionType"], r["description"]
        updates = {}
        link = None
        if kind in ("Made Shot", "Missed Shot"):
            require(r["shotValue"] in (2, 3), "Unknown shot value")
            made = int(kind == "Made Shot")
            updates = dict(
                fga=1,
                fgm=made,
                fg3a=int(r["shotValue"] == 3),
                fg3m=made * int(r["shotValue"] == 3),
                pts=made * r["shotValue"],
            )
        elif kind == "Free Throw":
            made = int(not desc.startswith("MISS "))
            updates = dict(fta=1, ftm=made, pts=made)
        elif kind == "Turnover" and (tid, pid) in identities:
            updates = dict(tov=1)
        elif kind == "Rebound" and (tid, pid) in identities:
            require(
                last_shot is not None
                and last_shot["period"] == q
                and (
                    last_shot["actionType"] == "Missed Shot"
                    or (
                        last_shot["actionType"] == "Free Throw"
                        and last_shot["description"].startswith("MISS ")
                    )
                ),
                "Player rebound lacks preceding missed shot",
            )
            require(last_shot["teamId"] in teams, "Missed shot lacks paired team")
            updates = {"oreb" if last_shot["teamId"] == tid else "dreb": 1, "reb": 1}
            link = last_shot["actionId"]
        elif kind == "" and heave_blocks and r["actionId"] in heave_blocks:
            # Some team attempts carry an explicit named block, without IDs.
            # Only the daily verifier supplies a paired, on-court credit.
            credit = heave_blocks[r["actionId"]]
            tid, pid, link = credit["team_id"], credit["player_id"], credit["paired_action"]
            require(
                credit["ordinal"] == 1 + sum(counts[p, tid, pid, "blk"] for p in range(1, q + 1)),
                "Block ordinal differs",
            )
            updates = {"blk": 1}
        elif kind == "" and (" STEAL " in desc or " BLOCK " in desc):
            column, paired = ("stl", "Turnover") if " STEAL " in desc else ("blk", "Missed Shot")
            matches = [
                a
                for a in rows[max(0, index - 2) : index + 3]
                if a["actionType"] == paired
                and a["period"] == q
                and a["clock"] == r["clock"]
                and a["actionNumber"] == r["actionNumber"]
                and a["teamId"] in teams
                and a["teamId"] != tid
            ]
            require(len(matches) == 1, "Credit lacks unique paired opposing action")
            updates = {column: 1}
            link = matches[0]["actionId"]
        if updates:
            require((tid, pid) in identities, "Count actor absent from whole-game identity")
            for field, value in updates.items():
                counts[q, tid, pid, field] += value
            evidence.append(
                dict(
                    action_id=r["actionId"],
                    period=q,
                    clock=r["clock"],
                    team_id=tid,
                    player_id=pid,
                    counts=updates,
                    paired_action=link,
                )
            )
        if kind == "Made Shot":
            match = re.search(r"\(([^()]+) \d+ AST\)", desc)
            if match:
                choices = aliases[tid][_alias(match[1])]
                require(len(choices) == 1, "Assist name lacks unique literal identity")
                actor = next(iter(choices))
                counts[q, tid, actor, "ast"] += 1
                evidence.append(
                    dict(
                        action_id=r["actionId"],
                        period=q,
                        clock=r["clock"],
                        team_id=tid,
                        player_id=actor,
                        counts={"ast": 1},
                        paired_action=r["actionId"],
                    )
                )
            require("AST" not in desc or match is not None, "Unparsed assist credit")
        if kind in ("Made Shot", "Missed Shot", "Free Throw", "Heave"):
            last_shot = r
    return counts, evidence
