"""Typed play and scoring-credit rules for the two representations of NBA events."""

import re

from tools.period_event_evidence import require
from tools.qualify_technical_ft import foul_anchor

# A technical does not increment PF. A defensive three-second violation,
# for example, is recorded as a foul and then an ordinary-looking one-shot trip.
TECHNICAL = {
    "Technical": "Technical Foul",
    "Defense 3 Second": "Defensive 3-Seconds Technical",
    "Double Technical": "Double Technical Foul",
    "Flopping": "Flopping Technical",
    "Delay Technical": "Delay Technical",
    "Hanging Technical": "Hanging Technical Foul",
    "Bench": "Technical Foul",
    "Too Many Players Technical": "Too Many Players Technical",
}
PERSONAL = {
    "Personal": "Personal Foul",
    "Personal Take": "Personal Take Foul",
    "Shooting": "Shooting Foul",
    "Loose Ball": "Loose Ball Foul",
    "Offensive": "Offensive Foul",
    "Offensive Charge": "Offensive Charge",
    "Away From Play": "Away from Play Foul",
    "Transition Take": "Transition Take Foul",
    "Flagrant Type 1": "Flagrant Foul Type 1",
    "Flagrant Type 2": "Flagrant Foul Type 2",
    "Clear Path": "Clear Path Foul",
    "Double Personal": "Double Personal Foul",
}
RETAINED = {"Transition Take", "Away From Play", "Clear Path", "Flagrant Type 1", "Flagrant Type 2"}
ADMIN = {
    "Timeout": {"Challenge", "Full Timeout", "Official Timeout", "Short Timeout"},
    "Violation": {
        "No Violation",
        "Defensive Goaltending",
        "Delay of Game",
        "Jump Ball",
        "Kicked Ball",
        "Lane",
    },
    "Instant Replay": {
        "Coach's Challenge (replaycenter)",
        "Coach's Challenge (Overturned)",
        "Coach's Challenge (Stands)",
        "Coach's Challenge (Supported)",
        "Ref-Initiated Review (Overturned)",
        "Ref-Initiated Review (Stands)",
        "Ref-Initiated Review (Supported)",
    },
    "Jump Ball": {"Jumpball"},
    "Ejection": {"Ejection"},
}
DEAD_BALL = {
    "Foul",
    "Timeout",
    "Free Throw",
    "Violation",
    "Instant Replay",
    "Ejection",
}
TURNOVERS = {
    "3 Second Violation": "3-Second Turnover",
    "5 Second Violation": "5-Second Turnover",
    "8 Second Violation": "8-Second Turnover",
    "Backcourt Turnover": "Back Court Turnover",
    "Bad Pass": "Bad Pass Turnover",
    "Discontinue Dribble": "Disc Dribble Turnover",
    "Double Dribble": "Double Dribble Turnover",
    "Illegal Assist Turnover": "Illegal Assist Turnover",
    "Inbound Turnover": "Inbound Turnover",
    "Jump Ball Violation": "Jumpball Violation Turnover",
    "Kicked Ball Violation": "Kicked Ball Turnover",
    "Lane Violation": "Lane Violation Turnover",
    "Lost Ball": "Lost Ball Turnover",
    "Offensive Foul Turnover": "Offensive Foul Turnover",
    "Offensive Goaltending": "Offensive Goaltending Turnover",
    "Out of Bounds - Bad Pass Turnover": "Out of Bounds - Bad Pass Turnover",
    "Out of Bounds Lost Ball Turnover": "Out of Bounds - Lost Ball Turnover",
    "Palming Turnover": "Palming Turnover",
    "Shot Clock Turnover": "Shot Clock Turnover",
    "Step Out of Bounds Turnover": "Out of Bounds - Step Turnover",
    "Traveling": "Traveling",
}
STOPPED_TURNOVERS = TURNOVERS.keys() - {"Lost Ball", "Bad Pass"}


def foul_matches(subtype, label):
    # An offensive charge is an offensive personal. The archive sometimes
    # retains only its parent class. Neither is a technical or a shooting foul.
    return label == (TECHNICAL | PERSONAL).get(subtype) or (subtype, label) in {
        ("Offensive", "Offensive Charge"),
        ("Personal Take", "Personal Foul"),
    }


def _consecutive_technicals(rows, row):
    """One attempt per technical. No choice of foul may change the credited ten."""
    at_clock = [a for a in rows if a["period"] == row["period"] and a["clock"] == row["clock"]]
    fouls = [
        a
        for a in at_clock
        if a["actionType"] == "Foul"
        and a["subType"] in TECHNICAL
        and a["subType"] != "Double Technical"
    ]
    if len(fouls) < 2:
        return None
    attempts = [
        a
        for a in at_clock
        if a["actionType"] == "Free Throw" and a["subType"] == "Free Throw Technical"
    ]
    if fouls[-1]["actionId"] >= attempts[0]["actionId"]:
        # Sequential trips at the same clock have their own foul anchors.
        return None
    require(
        len(fouls) == len(attempts)
        and {a["subType"] for a in fouls} == {"Technical"}
        and {a["teamId"] for a in attempts} == {row["teamId"]}
        and row["teamId"] not in {a["teamId"] for a in fouls}
        and not any(
            a["actionType"] in {"Substitution", "Free Throw"}
            for a in rows[fouls[0]["actionId"] : fouls[-1]["actionId"] - 1]
        ),
        "Ambiguous simultaneous technical foul credits",
    )
    # The order is for accounting only. All these fouls have the exact
    # same clock and both five-player lineups, independent of assignment.
    return fouls[attempts.index(row)]


def free_throw(rows, row):
    """Bind every trip to its own triggering foul, retaining exact trip order."""
    subtype = row["subType"]
    # Two separate trips can occur without time elapsing. Never bind the
    # second trip to an already completed one at the same clock.
    after = 0
    interrupt = {
        "Defense 3 Second",
        "Flopping",
        "Away From Play",
        "Transition Take",
        "Hanging Technical",
        "Delay Technical",
    }
    technical = subtype == "Free Throw Technical"
    intervening_penalty = False
    for earlier in reversed(rows[: row["actionId"] - 1]):
        if (earlier["period"], earlier["clock"]) != (row["period"], row["clock"]):
            break
        if earlier["actionType"] == "Free Throw" and earlier["subType"] == "Free Throw Technical":
            if technical:
                after = earlier["actionId"]
                break
            intervening_penalty = True
        if (
            subtype == "Free Throw 1 of 1"
            and earlier["actionType"] == "Foul"
            and earlier["subType"] in interrupt
            and earlier["teamId"] != row["teamId"]
            and not intervening_penalty
        ):
            # A retained one-shot penalty may interrupt a separate trip.
            return foul_anchor(rows, row, interrupt, after_action=earlier["actionId"] - 1), 1, 1
        if (
            not technical
            and earlier["teamId"] == row["teamId"]
            and earlier["actionType"] == "Free Throw"
            and re.fullmatch(
                r"Free Throw (?:Flagrant |Clear Path )?([123]) of \1", earlier["subType"]
            )
        ):
            after = earlier["actionId"]
            break
    if technical:
        simultaneous = _consecutive_technicals(rows, row)
        if simultaneous:
            return simultaneous, 1, 1
        return (
            foul_anchor(
                rows,
                row,
                set(),
                technical_types=set(TECHNICAL) - {"Double Technical"},
                after_action=after,
                opposing=True,
            ),
            1,
            1,
        )
    match = re.fullmatch(r"Free Throw (?:(Flagrant|Clear Path) )?([123]) of ([123])", subtype)
    require(match is not None, "Unsupported free throw")
    special, attempt, size = match.groups()
    if special == "Flagrant":
        causes = {"Flagrant Type 1", "Flagrant Type 2"}
    elif special == "Clear Path":
        causes = {"Clear Path"}
    else:
        causes = {"Personal", "Personal Take", "Shooting", "Loose Ball"}
        if size == "1":
            causes.update(interrupt - (set(TECHNICAL) if intervening_penalty else set()))
    # An explicit shooting foul, unlike an earlier non-penalty personal at
    # the same clock, entails attempts. Never choose between shooting fouls.
    possible = [
        a
        for a in rows[after : row["actionId"] - 1]
        if a["actionType"] == "Foul"
        and a["subType"] in causes
        and a["clock"] == row["clock"]
        and a["period"] == row["period"]
        and a["teamId"] != row["teamId"]
    ]
    if (
        special is None
        and size in {"2", "3"}
        and len(possible) > 1
        and possible[-1]["subType"] == "Shooting"
        and all(
            a["subType"] == "Personal" and re.search(r"\.T[1-4]\)", a["description"])
            for a in possible[:-1]
        )
    ):
        causes = {"Shooting"}
    return (
        foul_anchor(rows, row, causes, after_action=after, opposing=True),
        int(attempt),
        int(size),
    )


def stopped_clock(rows, action):
    """A live missed final free throw does not permit a substitution."""
    kind = action["actionType"]
    if kind == "Free Throw" and action["description"].startswith("MISS "):
        foul, n, size = free_throw(rows, action)
        return n < size or foul["subType"] in (RETAINED | set(TECHNICAL))
    if kind == "Turnover":
        return action["subType"] in STOPPED_TURNOVERS
    return kind in DEAD_BALL


def verify_trips(rows, trips):
    """A final try cancelled by a recorded offensive lane violation is not an attempt."""
    cancelled = []
    for trip in trips.values():
        first, _, size = trip[0]
        expected = list(range(1, size + 1))
        attempts = [n for _, n, _ in trip]
        require(
            all(
                r["personId"] == first["personId"]
                and r["teamId"] == first["teamId"]
                and total == size
                for r, _, total in trip
            ),
            "Free throw shooter or trip changed",
        )
        if attempts == expected:
            continue
        last = trip[-1][0]
        require(size > 1 and attempts == expected[:-1], "Broken free throw trip")
        rebound = False
        for a in rows[last["actionId"] :]:
            require(
                a["period"] == first["period"] and a["clock"] == first["clock"],
                "Broken free throw trip",
            )
            if a["actionType"] in {"Substitution", "Violation", "Timeout", "Instant Replay"}:
                continue
            if (
                not rebound
                and last["description"].startswith("MISS ")
                and a["actionType"] == "Rebound"
                and a["teamId"] == 0
                and a["personId"] == first["teamId"]
            ):
                rebound = True
                continue
            require(
                a["actionType"] == "Turnover"
                and a["subType"] == "Lane Violation"
                and a["teamId"] == first["teamId"]
                and a["personId"] > 0
                and a["actionId"] not in cancelled,
                "Broken free throw trip",
            )
            cancelled.append(a["actionId"])
            break
        else:
            raise ValueError("Broken free throw trip")
