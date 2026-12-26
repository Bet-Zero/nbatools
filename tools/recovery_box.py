"""Smaller scorer proofs for count lag, and complete official lineup replay."""

import json
import re
from collections import Counter, defaultdict

from nbatools.operations.daily_evidence import sha
from nbatools.pipeline.player_game_availability_report import _rotation_side
from nbatools.pipeline.structured_participation import _table
from tools.daily_data_trial import ADDITIVE
from tools.period_event_evidence import (
    _alias,
    event_clock,
    period_facts,
    player_aliases,
    replay_lineups,
    require,
    same_clock_score_evidence,
)
from tools.qualify_period_counts import literal_credits
from tools.readiness_refresh import period_count
from tools.recovery_rules import PERSONAL, TECHNICAL, free_throw, stopped_clock, verify_trips

SIDES = ("homeTeam", "awayTeam")


def fingerprint(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def seconds(clock):
    # NBA occasionally renders a rounded seconds component as :60.
    require(re.fullmatch(r"[0-9]{1,2}:(?:[0-5][0-9]|60)", clock), "Invalid box clock")
    m, s = map(int, clock.split(":"))
    return m * 60 + s


def _periods(document, gid, final):
    raw = json.dumps(document, allow_nan=False).encode()
    try:
        return period_facts(raw, game_id=gid, final_teams=final)
    except ValueError as exc:
        if str(exc) != "Unexplained event score change":
            raise
        proof = same_clock_score_evidence(raw, game_id=gid, final_teams=final)
        return period_facts(raw, game_id=gid, final_teams=final, score_snapshots=proof)


def _personal_counts(rows, teams, counts):
    aliases = {tid: player_aliases(t) for tid, t in teams.items()}
    for r in rows:
        if r["actionType"] != "Foul":
            continue
        subtype, q = r["subType"], r["period"]
        if subtype in TECHNICAL:
            continue
        tid, pid = r["teamId"], r["personId"]
        require(subtype in PERSONAL and tid in teams, "Unclassified foul")
        counts[q, tid, pid, "pf"] += 1
        if subtype == "Double Personal":
            if r["description"] == "Double Personal":
                paired = [
                    a
                    for a in rows
                    if a["actionType"] == "Foul"
                    and a["subType"] == subtype
                    and a["description"] == r["description"]
                    and a["period"] == q
                    and a["clock"] == r["clock"]
                ]
                require(
                    len(paired) == 2 and {a["teamId"] for a in paired} == set(teams),
                    "Missing opposing personal foul",
                )
                continue
            names = re.findall(r"(?:Double Personal - |, )([^()]*) \(\d+ PF\)", r["description"])
            other = next(t for t in teams if t != tid)
            require(
                len(names) == 2
                and aliases[tid][_alias(names[0])] == {pid}
                and len(aliases[other][_alias(names[1])]) == 1,
                "Ambiguous double personal foul",
            )
            (second,) = aliases[other][_alias(names[1])]
            counts[q, other, second, "pf"] += 1


def _heave_blocks(box, rows, periods):
    """Resolve only a literal, uniquely named block on an opposing team attempt."""
    sides = {"h": box["homeTeam"], "v": box["awayTeam"]}
    blocks = {}
    for index, r in enumerate(rows):
        if r["actionType"] or " BLOCK " not in r["description"] or r["teamId"] or r["personId"]:
            continue
        require(0 < index < len(rows) - 1, "Unpaired team block")
        shot, rebound = rows[index - 1], rows[index + 1]
        name = re.fullmatch(r"(.+) BLOCK \(([1-9][0-9]*) BLK\)", r["description"])
        offense = sides.get(shot["location"])
        defense = sides.get(r["location"])
        require(
            name
            and offense
            and defense
            and offense is not defense
            and shot["actionType"] == "Heave"
            and shot["subType"] == "Team Field Goal Attempt"
            and shot["teamId"] == shot["personId"] == shot["shotValue"] == shot["isFieldGoal"] == 0
            and shot["description"] == offense["teamName"].upper() + " Heave"
            and shot["actionNumber"] == r["actionNumber"]
            and shot["clock"] == r["clock"] == rebound["clock"]
            and 0 <= event_clock(r["clock"]) <= 3
            and shot["period"] == r["period"] == rebound["period"]
            and r["period"] in (1, 2, 3)
            and rebound["actionType"] == "Rebound"
            and not rebound["teamId"]
            and rebound["personId"] == offense["teamId"]
            and rebound["location"] == shot["location"],
            "Unverified team heave and block",
        )
        actors = player_aliases(defense, exact_suffix=True)[_alias(name[1])]
        require(len(actors) == 1, "Ambiguous team heave block")
        (pid,) = actors
        blocks[r["actionId"]] = dict(
            action_id=r["actionId"],
            paired_action=shot["actionId"],
            period=r["period"],
            team_id=defense["teamId"],
            player_id=pid,
            ordinal=int(name[2]),
        )
    if blocks:
        trace = []
        replay_lineups(
            box,
            rows,
            periods,
            only_periods={c["period"] for c in blocks.values()},
            trace=trace,
            exact_suffix=True,
        )
        active = {a["action_id"]: a["lineups"] for a in trace}
        for block in blocks.values():
            require(
                block["player_id"] in active[block["action_id"]][block["team_id"]],
                "Block actor absent from lineup",
            )
    return blocks


def scorer_counts(gid, day, box, evidence):
    """Prove official counts using event credits, final box and all period scores."""
    summary_doc = evidence["boxscoresummaryv3"]
    periods = period_count(summary_doc, gid)
    summary = summary_doc["boxScoreSummary"]
    teams = {box[k]["teamId"]: box[k] for k in SIDES}
    require(
        len(teams) == 2
        and box["gameId"] == gid
        and list(teams) == [box["homeTeamId"], box["awayTeamId"]]
        and summary["gameStatus"] == 3
        and summary["gameCode"]
        == day.replace("-", "")
        + "/"
        + box["awayTeam"]["teamTricode"]
        + box["homeTeam"]["teamTricode"],
        "Wrong game or venue",
    )
    final = {tid: side["statistics"]["points"] for tid, side in teams.items()}
    rows = evidence["playbyplayv3"]["game"]["actions"]
    require(0 < len(rows) <= 2200, "Invalid NBA play population")
    report = _periods(evidence["playbyplayv3"], gid, final)
    require(report["period_count"] == periods, "Period counts disagree")
    heave_blocks = _heave_blocks(box, rows, report["periods"])
    counts, credits = literal_credits(rows, teams, exact_suffix=True, heave_blocks=heave_blocks)
    _personal_counts(rows, teams, counts)
    rebounds = [r["paired_action"] for r in credits if "reb" in r["counts"]]
    require(len(rebounds) == len(set(rebounds)), "Miss credited twice")
    team_only = Counter()
    for r in rows:
        if r["actionType"] == "Turnover" and not r["teamId"]:
            require(r["personId"] in teams, "Unknown team-only turnover")
            team_only[r["personId"]] += 1
    roster, lines = {}, {}
    for k in SIDES:
        team = box[k]
        tid = team["teamId"]
        scope = summary[k]
        require(
            scope["teamId"] == tid
            and scope["score"] == final[tid]
            and [s["score"] for s in scope["periods"]]
            == [report["period_scores"][q][tid] for q in report["periods"]],
            "Quarter or final scores differ",
        )
        roster[tid] = set()
        for p in team["players"]:
            stats = p["statistics"]
            if not stats["minutes"]:
                continue
            i = p["personId"]
            require(i not in lines, "Duplicate Traditional player")
            roster[tid].add(i)
            lines[i] = {}
            for col, stat in ADDITIVE.items():
                value = sum(counts[q, tid, i, col.lower()] for q in report["periods"])
                require(value == stats[stat], "Player count differs: " + col)
                lines[i][col] = value
        for col, stat in ADDITIVE.items():
            require(
                sum(lines[i][col] for i in roster[tid]) == team["statistics"][stat],
                "Traditional team total differs",
            )
    require(all(i in roster[t] for q, t, i, field in counts), "Unrostered statistical credit")
    return dict(
        lines=lines,
        roster=roster,
        team_only=team_only,
        periods=report["periods"],
        minutes=48 + (periods - 4) * 5,
        credits=credits,
        heave_blocks=list(heave_blocks.values()),
        counts=counts,
        gap=None,
        model_period=None,
        lost=0,
        anchors=[],
        snapshots=[],
    )


def _margins(rows, lineups, credits):
    """Score against the lineup at the foul, including substitutions within trips."""
    margins = Counter()
    for c in credits:
        a = lineups[c["action_id"]]
        require(c["player_id"] in a[c["team_id"]], "Credited player absent")
    trips = defaultdict(list)
    for r in rows:
        kind, tid = r["actionType"], r["teamId"]
        if kind == "Made Shot":
            players, value = lineups[r["actionId"]], r["shotValue"]
        elif kind == "Free Throw":
            foul, n, size = free_throw(rows, r)
            players = lineups[foul["actionId"]]
            # A technical shooter can enter for the throw. The point
            # is credited to the lineup at the foul (qualify_technical_ft).
            require(
                foul["teamId"] != tid
                and (foul["subType"] in TECHNICAL or r["personId"] in players[tid]),
                "Unverified free throw credit",
            )
            trips[foul["actionId"]].append((r, n, size))
            value = int(not r["description"].startswith("MISS "))
        else:
            continue
        for side, active in players.items():
            for i in active:
                margins[r["period"], i] += value if side == tid else -value
    verify_trips(rows, trips)
    return margins


def scorer_lineups(box, rows, facts, *, outgoing=None, openings=None, spans=None):
    """Compute per-player exposure and scoring credits before consulting box clocks."""
    trace = []
    times = replay_lineups(
        box,
        rows,
        facts["periods"],
        trace=trace,
        replacements=outgoing,
        exact_suffix=True,
        openings=openings,
        spans=spans,
    )
    at = {a["action_id"]: a["lineups"] for a in trace}
    margins = _margins(rows, at, facts["credits"])
    ticks = {}
    for q in facts["periods"]:
        for tid, roster in facts["roster"].items():
            for i in roster:
                value = times[q][tid].get(i, 0) * 10
                require(value.denominator == 1, "Unverified clock precision")
                ticks[q, i] = int(value)
    for i, line in facts["lines"].items():
        line["MIN"] = sum(ticks[q, i] for q in facts["periods"]) / 600
        line["PLUS_MINUS"] = sum(margins[q, i] for q in facts["periods"])
    return ticks, margins, at


def _credit_change(rows, at):
    """Find one scored penalty involving a changed lineup and two possible credit times."""
    options = []
    for r in rows:
        if r["actionType"] != "Free Throw" or r["description"].startswith("MISS "):
            continue
        foul, n, size = free_throw(rows, r)
        before, after = at[foul["actionId"]], at[r["actionId"]]
        if before == after:
            continue
        tid, pid = r["teamId"], r["personId"]
        between = rows[foul["actionId"] : r["actionId"] - 1]
        if foul["subType"] in TECHNICAL and pid not in before[tid] and pid in after[tid]:
            options.append(("technical_entry", foul, r))
        elif (
            n == size
            and n > 1
            and any(
                a["actionType"] == "Free Throw"
                and a["teamId"] != tid
                and free_throw(rows, a)[0]["subType"] in TECHNICAL
                for a in between
            )
        ):
            options.append(("interrupted_trip", foul, r))
    require(len(options) == 1, "No unique free-throw credit issue")
    return options[0]


def score_credit(box, rows, facts, players, *, alternate=None, previous=None, split=None):
    """Verify the two complete margin vectors, including the opposing five.

    A late technical shooter can enter during a stoppage. A different team's
    penalty can interrupt a shooting trip. Never choose a lineup per player.
    """
    _, _, at = scorer_lineups(box, rows, facts)
    cause, foul, shot = _credit_change(rows, at)
    at_foul, at_throw, archived, logged = {}, {}, {}, {}
    for k in SIDES:
        tid = box[k]["teamId"]
        sign = 1 if tid == shot["teamId"] else -1
        for p in box[k]["players"]:
            i, stat = p["personId"], p["statistics"]
            if not stat["minutes"]:
                continue
            line = facts["lines"][i]
            require(
                abs(line["MIN"] - players.at[(tid, i), "MIN"]) <= 1e-7
                and abs(line["MIN"] * 60 - seconds(stat["minutes"])) <= 0.500001,
                "Scoring credit clock differs",
            )
            at_foul[i] = line["PLUS_MINUS"]
            at_throw[i] = at_foul[i] + sign * (
                int(i in at[shot["actionId"]][tid]) - int(i in at[foul["actionId"]][tid])
            )
            archived[i] = stat["plusMinusPoints"]
            logged[i] = players.at[(tid, i), "PLUS_MINUS"]
    require(
        at_foul != at_throw and archived in (at_foul, at_throw) and logged in (at_foul, at_throw),
        "Unexplained scoring credit",
    )
    if cause == "interrupted_trip":
        # The ordinary try belongs to the original foul. If the team logs
        # also lag, the entire alternate box must support that attribution.
        if split:
            # Bind both recipients to these exact attempts, not just two
            # plausible shortfalls on opposite teams.
            tid, pid = shot["teamId"], shot["personId"]
            penalties = [
                a
                for a in rows[foul["actionId"] : shot["actionId"] - 1]
                if a["actionType"] == "Free Throw"
                and a["teamId"] != tid
                and not a["description"].startswith("MISS ")
                and free_throw(rows, a)[0]["subType"] in TECHNICAL
            ]
            require(
                len(penalties) == 1
                and split == {tid: (penalties[0]["personId"], 1)}
                and facts["lines"][pid]["FTM"] == players.at[(tid, pid), "FTM"] + 1,
                "Split credit does not match the interrupted attempts",
            )
        if logged != at_foul or split:
            require(
                alternate
                and all(
                    abs(value - alternate[i][field]) <= (0.5 if field == "MIN" else 0)
                    for i, line in facts["lines"].items()
                    for field, value in line.items()
                ),
                "Missing full box support for interrupted scoring credit",
            )
        basis = "foul"
    else:
        # Preserve unanimous original scorer credit. A later official log
        # may explicitly move the point to the lineup including the shooter.
        # Only the entire calculated revision can supersede the original.
        require(
            not split
            and (
                logged == archived
                or (
                    previous
                    and previous["cause"] == cause
                    and previous["event"] == shot["actionNumber"]
                    and logged == at_throw
                )
            ),
            "Conflicting technical scoring credit",
        )
        basis = "foul" if logged == at_foul else "throw"
        for i, line in facts["lines"].items():
            line["PLUS_MINUS"] = int(logged[i])
    facts["score_credit"] = dict(
        cause=cause, event=shot["actionNumber"], foul=foul["actionNumber"], basis=basis
    )


def official(game, day, box, evidence, *, retained=None, retained_rotation=None):
    """An official revision can be proved in full without a matching secondary revision."""
    facts = scorer_counts(game, day, box, evidence)
    rows = evidence["playbyplayv3"]["game"]["actions"]
    rotation = evidence["gamerotation"]
    require(rotation["parameters"] == {"GameID": game, "LeagueID": "00"}, "Rotation game differs")
    intervals, openings, spans = {}, {}, []
    ends = {q: min(q, 4) * 7200 + max(0, q - 4) * 3000 for q in facts["periods"]}
    for name, tid in zip(("HomeTeam", "AwayTeam"), facts["roster"], strict=True):
        stints, end = _rotation_side(_table(rotation, name), game, tid)
        require(
            end == facts["minutes"] * 600 and set(stints.PERSON_ID) <= facts["roster"][tid],
            "Rotation scope differs",
        )
        intervals[tid] = [
            (r.PERSON_ID, r.start, r.end) for r in stints.itertuples() if r.end > r.start
        ]
        if "PT_DIFF" in stints:
            facts.setdefault("stints", {})[tid] = [
                (r.PERSON_ID, int(r.start), int(r.end), r.PT_DIFF)
                for r in stints.itertuples()
                if r.end > r.start
            ]
        for q in facts["periods"]:
            start = ends.get(q - 1, 0)
            openings[q, tid] = {i for i, a, b in intervals[tid] if a <= start < b}
    scorer_lineups(box, rows, facts, openings=openings, spans=spans)
    pending_period = None
    if (
        retained_rotation
        and retained_rotation["state"] not in {"confirmed", "superseded"}
        and retained_rotation["solution"] == fingerprint(facts["lines"])
    ):
        pending_period = retained_rotation.get("period")
    # Compare each positive clock interval, including stretches with no scoring.
    # Matching minutes alone cannot establish who was on court at each stoppage.
    for q, before, after, active in spans:
        start, end = ends[q] - 10 * before, ends[q] - 10 * after
        for tid, ids in active.items():
            actual = {i for i, a, b in intervals[tid] if a < end and b > start}
            if actual != ids:
                # A byte-identical stale rotation may still show the five opening
                # players for the entire previously proved gap. Require the repaired
                # full event replay to agree with every earlier player field.
                require(
                    q == pending_period
                    and actual == openings[q, tid]
                    and all(
                        any(
                            i == player and a <= ends.get(q - 1, 0) and b >= ends[q]
                            for i, a, b in intervals[tid]
                        )
                        for player in actual
                    ),
                    "Rotation and substitution stints differ",
                )
                facts["rotation_pending"] = True
    unchanged = (
        retained
        and retained["state"] not in {"confirmed", "superseded"}
        and retained["solution"] == fingerprint(facts["lines"])
    )
    for k in SIDES:
        for p in box[k]["players"]:
            stats = p["statistics"]
            if stats["minutes"]:
                line = facts["lines"][p["personId"]]
                minutes_match = abs(line["MIN"] * 60 - seconds(stats["minutes"])) <= 0.500001
                margin_matches = line["PLUS_MINUS"] == stats["plusMinusPoints"]
                if not (minutes_match and margin_matches):
                    # The complete event/rotation repair may arrive first. A
                    # byte-identical earlier box can only remain pending if the
                    # new independent calculation reproduces the entire solution.
                    require(
                        unchanged,
                        "Traditional margin differs"
                        if minutes_match
                        else "Traditional minutes differ",
                    )
                    facts["traditional_pending"] = True
    facts["stale"] = facts["lines"]
    return facts


def duplicate_exits(rows, box):
    """Find literal double exits, resetting at quarter boundaries and reentries."""
    aliases = {box[k]["teamId"]: player_aliases(box[k], exact_suffix=True) for k in SIDES}
    left, repeated = {}, []
    for r in rows:
        if r["actionType"] != "Substitution":
            continue
        tid, q, pid = r["teamId"], r["period"], r["personId"]
        match = re.fullmatch(r"SUB: (.+) FOR (.+)", r["description"])
        require(match is not None, "Unparseable substitution")
        choices = aliases[tid][_alias(match[1])]
        require(len(choices) == 1, "Ambiguous incoming substitution identity")
        (incoming,) = choices
        left.pop((q, tid, incoming), None)
        key = (q, tid, pid)
        if key in left:
            repeated.append((left[key], (r, incoming)))
        left[key] = (r, incoming)
    require(len(repeated) <= 1, "Multiple duplicate substitution conflicts")
    return repeated[0] if repeated else None


def forced_exit(box, evidence, facts, alternate):
    """Exhaust both possible wrong exits. Exactly one legal, box-supported solution is required."""
    rows = evidence["playbyplayv3"]["game"]["actions"]
    options = duplicate_exits(rows, box)
    require(options is not None, "No duplicate substitution conflict")
    solutions = []
    for r, incoming in options:
        roster = facts["roster"][r["teamId"]]
        require(len(roster) <= 20, "Unbounded substitution search")
        for replacement in sorted(roster - {r["personId"], incoming}):
            attempt = dict(facts, lines={i: line.copy() for i, line in facts["lines"].items()})
            try:
                scorer_lineups(box, rows, attempt, outgoing={r["actionId"]: replacement})
            except ValueError:
                continue
            if all(
                abs(value - alternate[i][col]) <= (0.5 if col == "MIN" else 0)
                for i, line in attempt["lines"].items()
                for col, value in line.items()
            ):
                solutions.append((r, incoming, replacement, attempt["lines"]))
    require(len(solutions) == 1, "No unique box-supported outgoing player")
    r, incoming, outgoing, lines = solutions[0]
    q = r["period"]
    anchor = next(
        (a for a in reversed(rows[: r["actionId"] - 1]) if a["actionType"] != "Substitution"),
        None,
    )
    require(
        anchor is not None
        and anchor["period"] == q
        and anchor["clock"] == r["clock"]
        and stopped_clock(rows, anchor),
        "Unverified substitution clock",
    )
    duration = event_clock(r["clock"])
    aliases = player_aliases(next(box[k] for k in SIDES if box[k]["teamId"] == r["teamId"]))
    affected = {incoming, outgoing}
    # Limit the stale-log model to a single ignored substitution through the horn.
    # Nothing else in this period may give either player a second stint.
    for a in rows:
        if a["period"] != q or a["actionType"] != "Substitution" or a["teamId"] != r["teamId"]:
            continue
        entering = aliases[_alias(a["description"].split(" FOR ")[0].removeprefix("SUB: "))]
        if a["actionId"] < r["actionId"]:
            require(
                incoming not in entering and a["personId"] not in affected,
                "Multiple stints in substitution gap",
            )
        elif a["actionId"] > r["actionId"]:
            require(
                not entering & affected and a["personId"] not in affected,
                "Unbounded substitution gap",
            )
    before = {i: line.copy() for i, line in lines.items()}
    for col in ADDITIVE:
        before[incoming][col] -= facts["counts"][q, r["teamId"], incoming, col.lower()]
    # At the unreconciled exit the scorer assigned the remainder of this
    # period to the departing player. Credit free throws at the foul.
    swing = 0
    for a in rows:
        if a["period"] != q or a["actionId"] <= r["actionId"]:
            continue
        if a["actionType"] == "Made Shot":
            value = a["shotValue"]
        elif a["actionType"] == "Free Throw" and not a["description"].startswith("MISS "):
            value = int(free_throw(rows, a)[0]["actionId"] > r["actionId"])
        else:
            continue
        swing += value if a["teamId"] == r["teamId"] else -value
    for i, sign in ((incoming, -1), (outgoing, 1)):
        before[i]["MIN"] += sign * float(duration / 60)
        before[i]["PLUS_MINUS"] += sign * swing
    for k in SIDES:
        for person in box[k]["players"]:
            i, stats = person["personId"], person["statistics"]
            if not stats["minutes"]:
                continue
            # A traditional box can debit the literal (already absent) player
            # for the interval, even while the logs ignored that substitution.
            delta = float(duration) if i == r["personId"] else 0
            require(
                min(
                    abs(seconds(stats["minutes"]) - v)
                    for v in (before[i]["MIN"] * 60, lines[i]["MIN"] * 60 - delta)
                )
                <= 0.500001
                and stats["plusMinusPoints"] in (before[i]["PLUS_MINUS"], lines[i]["PLUS_MINUS"]),
                "Unexplained substitution box discrepancy",
            )
    facts.update(
        lines=lines,
        stale=before,
        anchors=[
            dict(
                event=r["actionNumber"],
                period=q,
                remaining_ticks=int(duration * 10),
                incoming=incoming,
                reported_outgoing=r["personId"],
                outgoing=outgoing,
                after=anchor["actionNumber"],
            )
        ],
    )
    return facts
