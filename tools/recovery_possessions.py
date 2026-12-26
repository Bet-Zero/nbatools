"""Replay possession boundaries from events, without reading any reported denominator."""

import re
from collections import Counter, defaultdict

from tools.period_event_evidence import _alias, event_clock, player_aliases, require
from tools.recovery_rules import RETAINED, TECHNICAL, free_throw, verify_trips


def _trips(rows):
    """Prove continuations before counting baskets or dead-ball rebounds."""
    throws, continuation, trips = {}, set(), defaultdict(list)
    for r in rows:
        if r["actionType"] != "Free Throw":
            continue
        foul, attempt, size = free_throw(rows, r)
        fid = foul["actionId"]
        tid = r["teamId"]
        require(foul["teamId"] != tid, "Free throw assigned to fouling team")
        trips[fid].append((r, attempt, size))
        retained = foul["subType"] in RETAINED or foul["subType"] in TECHNICAL
        throws[r["actionId"]] = (retained, attempt == size)
        if attempt != 1 or foul["subType"] in TECHNICAL:
            continue
        # A shooting foul on a made basket and the resulting free throw
        # belong to one possession. A flagrant may also retain the ball.
        made = [
            a
            for a in rows[: fid - 1]
            if a["period"] == r["period"]
            and a["actionType"] == "Made Shot"
            and a["teamId"] == tid
            and (
                a["clock"] == r["clock"]
                or (
                    a["actionId"] == fid - 1
                    and size == 1
                    and 0 <= event_clock(a["clock"]) - event_clock(r["clock"]) <= 1
                )
            )
        ]
        if made and (foul["subType"] == "Shooting" or foul["subType"].startswith("Flagrant")):
            require(
                len(made) == 1 and (size == 1 or retained) and made[0]["personId"] == r["personId"],
                "Ambiguous continuation",
            )
            continuation.add(made[0]["actionId"])
        elif made and foul["subType"] == "Loose Ball" and size == 1:
            # A defensive loose-ball foul on a successful field goal can
            # give a teammate one attempt. Require the exact stoppage, no
            # intervening attempt, rebound or change of control.
            require(
                len(made) == 1
                and made[0]["clock"] == foul["clock"]
                and foul["teamId"] > 0
                and foul["teamId"] != tid
                and all(a["actionType"] == "" for a in rows[made[0]["actionId"] : fid - 1]),
                "Ambiguous continuation",
            )
            continuation.add(made[0]["actionId"])
    verify_trips(rows, trips)
    return throws, continuation


def possession_counts(rows, teams):
    """Count only established changes of control, including unfinished period possessions.

    Same basis as qualify_technical_ft.event_basis, extended to retained trips,
    team turnovers and jump-ball changes. Unknown transitions fail closed.
    """
    aliases = {tid: player_aliases(team, exact_suffix=True) for tid, team in teams.items()}
    throws, continuation = _trips(rows)
    total = Counter()
    owner = miss = dead = None
    start = None
    for r in rows:
        kind, aid = r["actionType"], r["actionId"]
        team = r["teamId"] or r["personId"]
        clock = event_clock(r["clock"])
        if kind == "period" and r["subType"] == "end":
            require(owner in teams and dead is None and not clock, "Unestablished terminal control")
            if start > 0:
                total[owner] += 1
            owner = miss = start = None
            continue
        if kind == "Jump Ball":
            match = re.search(r": Tip to (.+)$", r["description"])
            require(match is not None, "Missing jump-ball winner")
            winners = [t for t, index in aliases.items() if index.get(_alias(match[1]))]
            require(len(winners) == 1 and miss is dead is None, "Unverified jump-ball control")
            team = winners[0]
            if owner != team:
                if owner is not None:
                    # A held ball and the resulting turnover/steal describe
                    # one transfer. Require the immediately linked credits.
                    turnover, steal = rows[aid : aid + 2]
                    if (
                        turnover["actionType"] == "Turnover"
                        and turnover["teamId"] == owner
                        and turnover["period"] == r["period"]
                        and steal["teamId"] == team
                        and " STEAL " in steal["description"]
                        and turnover["actionNumber"] == steal["actionNumber"]
                    ):
                        continue
                    total[owner] += 1
                owner, start = team, clock
            continue
        if kind == "Rebound":
            if dead is not None:
                require(
                    not r["teamId"] and team in dead[0] and clock == dead[1],
                    "Unexplained dead-ball rebound",
                )
                dead = None
                continue
            require(team in teams and miss == owner and owner is not None, "Unpaired live rebound")
            if team != owner:
                total[owner] += 1
                owner, start = team, clock
            miss = None
            continue
        if kind not in {"Made Shot", "Missed Shot", "Heave", "Turnover", "Free Throw"}:
            continue
        require(miss is dead is None, "Possession lacks rebound disposition")
        if kind == "Heave":
            require(
                not team and r["subType"] == "Team Field Goal Attempt" and owner in teams,
                "Unverified heave possession",
            )
            miss = owner
            continue
        require(team in teams, "Unknown possession team")
        if kind == "Free Throw":
            retained, last = throws[aid]
            made = not r["description"].startswith("MISS ")
            if retained or not last:
                if not made:
                    dead = ({team, owner} if retained else {team}, clock)
                continue
        if owner is None:
            # The first live attempt or turnover establishes opening control.
            owner, start = team, 720 if r["period"] <= 4 else 300
        require(team == owner, "Event contradicts possession owner")
        if aid in continuation:
            continue
        if kind == "Missed Shot" or (kind == "Free Throw" and not made):
            miss = owner
            continue
        total[owner] += 1
        owner, start = next(t for t in teams if t != owner), clock
    require(owner is None and set(total) == set(teams), "Unclosed game possession")
    return dict(total)
