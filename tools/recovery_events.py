"""Whole-game evidence only. Neither provider nor an archive count is a vote."""

import re
from collections import Counter, defaultdict
from fractions import Fraction

from nbatools.pipeline.player_game_availability_espn import _abbr, _name, verified_competition
from nbatools.pipeline.player_game_availability_report import _rotation_side
from nbatools.pipeline.structured_participation import _table
from tools.daily_data_trial import ADDITIVE
from tools.period_event_evidence import _alias, event_clock, require
from tools.qualify_period_counts import literal_credits
from tools.qualify_technical_ft import foul_anchor
from tools.readiness_refresh import period_count

ESPN_FIELDS = (
    "minutes points fieldGoalsMade-fieldGoalsAttempted "
    "threePointFieldGoalsMade-threePointFieldGoalsAttempted freeThrowsMade-freeThrowsAttempted "
    "rebounds assists turnovers steals blocks offensiveRebounds defensiveRebounds fouls plusMinus"
).split()
COLUMNS = "MIN PTS FGM FGA FG3M FG3A FTM FTA REB AST TOV STL BLK OREB DREB PF PLUS_MINUS".split()
SIDES = ("homeTeam", "awayTeam")


def competition(box):
    return {
        box[k]["teamTricode"]: (box[k]["teamId"], box[k]["statistics"]["points"]) for k in SIDES
    }


def _participants(box, espn, day):
    header = espn["header"]
    teams = competition(box)
    require(
        verified_competition(header, day, teams, box["homeTeamId"]),
        "Alternate date, venue, final status or scores differ",
    )
    players = {}
    names = defaultdict(list)
    for k in SIDES:
        for player in box[k]["players"]:
            if player["statistics"]["minutes"]:
                name = _name(player["firstName"] + " " + player["familyName"]).replace(" ", "")
                names[box[k]["teamTricode"], name].append(player["personId"])
                pid = player["personId"]
                require(pid not in players, "Duplicate Traditional player")
                players[pid] = player
    ids, sides, starters, results, teams_by_id = {}, {}, set(), {}, {}
    for side in espn["boxscore"]["players"]:
        abbr = _abbr(side["team"]["abbreviation"])
        tid = teams[abbr][0]
        require(tid not in teams_by_id.values(), "Duplicate alternate team")
        teams_by_id[side["team"]["id"]] = tid
        (group,) = side["statistics"]
        require(group["keys"] == ESPN_FIELDS, "Unexpected alternate statistical schema")
        for row in group["athletes"]:
            require(type(row["didNotPlay"]) is bool, "Ambiguous participation")
            if row["didNotPlay"] is True:
                require(not row["stats"] and not row["starter"], "Contradictory participation")
                continue
            athlete = row["athlete"]
            choices = names[abbr, _name(athlete["displayName"]).replace(" ", "")]
            require(len(choices) == 1, "Unresolved alternate player identity")
            pid = choices[0]
            require(
                pid not in sides
                and athlete["id"] not in ids
                and row["starter"] is bool(players[pid]["position"]),
                "Conflicting player or starter",
            )
            if row["starter"]:
                starters.add(pid)
            ids[athlete["id"]] = pid
            sides[pid] = tid
            values = row["stats"]
            require(
                len(values) == len(ESPN_FIELDS) and all(isinstance(x, str) for x in values),
                "Missing alternate player fields",
            )
            numbers = [
                int(n)
                for field, value in zip(ESPN_FIELDS, values, strict=True)
                for n in (value.split("-") if "-" in field else [value])
            ]
            results[pid] = dict(zip(COLUMNS, numbers, strict=True))
    require(
        len(teams_by_id) == len(teams) == 2
        and sides.keys() == players.keys()
        and Counter(sides[i] for i in starters) == {t: 5 for t in teams_by_id.values()},
        "Alternate roster or starting lineup differs",
    )
    return players, ids, sides, starters, results, teams_by_id


def _end(period):
    return min(period, 4) * 7200 + max(0, period - 4) * 3000


def _tick(period, remaining):
    value = remaining * 10
    require(
        value.denominator == 1 and 0 <= value <= _end(period) - _end(period - 1),
        "Unknown clock precision or range",
    )
    return _end(period) - int(value)


def _timeline(espn, ids, sides, active, periods, home, away, alternate):
    """Replay the source array unchanged, including ordered same-clock substitutions."""
    require(0 < len(espn["plays"]) <= 2000, "Unbounded or empty play list")
    at, ticks, starts, subs, by_number = {}, Counter(), {}, Counter(), {}
    last = ended = 0
    score = Counter()
    for a in espn["plays"]:
        number = int(a["sequenceNumber"])
        q = a["period"]["number"]
        kind = a["type"]["text"]
        require(
            number not in at and a["id"] == espn["header"]["id"] + str(number),
            "Duplicate or mismatched alternate event",
        )
        require(
            q == ended + 1 <= periods or (q == ended == periods and kind == "End Game"),
            "Missing or repeated period end",
        )
        starts.setdefault(q, active.copy())
        display = a["clock"]["displayValue"]
        require(
            re.fullmatch(r"(?:[0-9]{1,2}:)?[0-9]{1,2}(?:\.[0-9])?", display),
            "Invalid alternate clock",
        )
        m, _, s = display.rpartition(":")
        require(0 <= Fraction(s) < 60, "Invalid alternate seconds")
        now = _tick(q, int(m or 0) * 60 + Fraction(s))
        require(now >= last, "Reordered alternate timeline")
        for pid in active:
            ticks[q, pid] += now - last
        last = now
        actors = [ids[x["athlete"]["id"]] for x in a.get("participants", [])]
        at[number] = active.copy()
        by_number[number] = (q, now, actors, a)
        if kind == "Substitution":
            entering, leaving = actors
            require(
                entering not in active
                and leaving in active
                and sides[entering] == sides[leaving] == alternate[a["team"]["id"]],
                "Illegal substitution",
            )
            active.remove(leaving)
            active.add(entering)
            subs[q] += 1
        else:
            require(set(actors) <= active, "Event credits an absent player")
        if kind == "End Period":
            require(now == _end(q), "Early terminal event")
            ended += 1
        if a["scoringPlay"]:
            require(actors and a["scoreValue"] in (1, 2, 3), "Invalid scoring actor")
            score[sides[actors[0]]] += a["scoreValue"]
        require(
            (a["homeScore"], a["awayScore"]) == (score[home], score[away]),
            "Unexplained alternate score",
        )
    require(ended == periods and kind == "End Game", "Incomplete final timeline")
    return at, ticks, starts, subs, by_number


def _rotation(game, rotation, periods, gap, sides, ticks, opening, players):
    require(rotation["parameters"] == {"GameID": game, "LeagueID": "00"}, "Rotation game differs")
    for side, tid in zip(("HomeTeam", "AwayTeam"), sides, strict=True):
        rows, end = _rotation_side(_table(rotation, side), game, tid)
        require(
            end == _end(periods) and set(rows.PERSON_ID) <= sides[tid], "Rotation scope differs"
        )
        seconds = (rows.end - rows.start).groupby(rows.PERSON_ID).sum() / 10
        for i in sides[tid]:
            # Some clocks round the seconds component up to :60. Compare total
            # seconds with the rotation before accepting that representation.
            clock = players[i]["statistics"]["minutes"]
            require(re.fullmatch(r"[0-9]{1,2}:(?:[0-5][0-9]|60)", clock), "Invalid box clock")
            m, s = map(int, clock.split(":"))
            require(
                abs(seconds.get(i, 0) - 60 * m - s) <= 0.500001
                or abs(sum(ticks[q, i] for q in range(1, periods + 1)) / 10 - 60 * m - s)
                <= 0.500001,
                "Unexplained Traditional clock",
            )
        for q in range(1, periods + 1):
            duration = (rows.end.clip(upper=_end(q)) - rows.start.clip(lower=_end(q - 1))).clip(
                lower=0
            )
            sums = duration.groupby(rows.PERSON_ID).sum()
            if all(sums.get(i, 0) == ticks[q, i] for i in sides[tid]):
                continue
            require(
                q == gap
                and set(sums[sums > 0].index) == opening[q] & sides[tid]
                and (sums[sums > 0] == _end(q) - _end(q - 1)).all(),
                "Unexplained rotation discrepancy",
            )


def _periods(rows, periods, subs):
    markers = Counter()
    changes = Counter()
    first = {}
    last = 0
    for index, a in enumerate(rows, 1):
        q = a["period"]
        now = _tick(q, event_clock(a["clock"]))
        require(
            1 <= q <= periods and a["actionId"] == index and now >= last, "Invalid NBA event order"
        )
        last = now
        first.setdefault(q, now)
        if a["actionType"] == "period":
            start = a["subType"] == "start"
            require(
                a["subType"] in {"start", "end"} and now == _end(q - int(start)),
                "Invalid period marker",
            )
            markers[q, a["subType"]] += 1
        if a["actionType"] == "Substitution":
            changes[q] += 1
    missing = []
    for q in range(1, periods + 1):
        require(
            markers[q, "end"] == 1 and markers[q, "start"] <= 1,
            "Missing or duplicate terminal marker",
        )
        if not markers[q, "start"]:
            require(
                q > 1 and not changes[q] and subs[q] and first[q] > _end(q - 1),
                "Unexplained period gap",
            )
            missing.append(q)
    require(len(missing) <= 1, "Multiple incomplete periods")
    gap = next(iter(missing), None)
    return gap, first[gap] - _end(gap - 1) if gap else 0


def _cross_check(rows, teams, players, sides, alternate, at, by_number, gap):
    """Match statistical events by event number, actor, team, period and time."""
    counts, credits = literal_credits(rows, teams)
    extra = {}
    rebounds = {}
    for event in credits:
        if "reb" in event["counts"]:
            require(event["paired_action"] not in rebounds, "Miss credited twice")
            rebounds[event["paired_action"]] = (
                event["action_id"],
                "Offensive Rebound" if "oreb" in event["counts"] else "Defensive Rebound",
            )
        if {"ast", "blk", "stl"} & event["counts"].keys():
            r = rows[event["action_id"] - 1]
            n = r["actionNumber"]
            require(n not in extra, "Ambiguous second actor")
            extra[n] = event["player_id"]
    rebound_kind = dict(rebounds.values())
    score, margins, team_only = Counter(), Counter(), Counter()
    trip = defaultdict(list)
    matched = set()
    home, away = teams
    for r in rows:
        kind, q, n, tid, pid = (
            r[k] for k in ("actionType", "period", "actionNumber", "teamId", "personId")
        )
        if kind == "":
            require(n in extra and extra[n] == pid, "Unknown secondary credit")
        if kind in {"", "period", "Jump Ball", "Timeout", "Instant Replay", "Violation"}:
            if kind == "period" and r["subType"] == "end":
                require(
                    [score[team] for team in teams] == [int(r["scoreHome"]), int(r["scoreAway"])],
                    "NBA period total differs",
                )
            continue
        require(n in by_number and n not in matched, "Missing or duplicate statistical action")
        matched.add(n)
        period, tick, actors, e = by_number[n]
        require(period == q and _tick(q, event_clock(r["clock"])) == tick, "Event clocks differ")
        label = e["type"]["text"]
        if kind == "Heave":
            require(
                label == "Heave Jump Shot"
                and not e["scoreValue"]
                and r["subType"] == "Team Field Goal Attempt",
                "Unverified heave basis",
            )
            continue
        owner = tid or pid
        require(alternate[e["team"]["id"]] == owner, "Event team differs")
        if kind == "Substitution":
            require(
                label == "Substitution"
                and actors[1] == pid
                and sides[pid] == tid
                and _alias(r["description"].split(" FOR ")[0].removeprefix("SUB: "))
                == _alias(players[actors[0]]["familyName"]),
                "Substitution pair differs",
            )
            continue
        require(
            actors == ([pid] if tid else []) + ([extra[n]] if n in extra else []),
            "Different event actors",
        )
        pts = 0
        anchor = n
        if kind == "Rebound":
            require(
                label in ("Offensive Rebound", "Defensive Rebound")
                and (not tid or rebound_kind[r["actionId"]] == label),
                "Different rebound event",
            )
        elif kind == "Turnover":
            require("Turnover" in label, "Different turnover event")
            if not tid:
                team_only[owner] += 1
        elif kind == "Foul":
            require(
                "Foul" in label and (r["subType"] == "Technical") == ("Technical" in label),
                "Different foul event",
            )
            if r["subType"] != "Technical":
                counts[q, tid, pid, "pf"] += 1
        elif kind in ("Made Shot", "Missed Shot"):
            require(
                e["shootingPlay"] and e["pointsAttempted"] == r["shotValue"], "Shot basis differs"
            )
            pts = r["shotValue"] if kind == "Made Shot" else 0
        elif kind == "Free Throw":
            require(
                label.startswith("Free Throw") and e["pointsAttempted"] == 1,
                "Free throw basis differs",
            )
            pts = int(not r["description"].startswith("MISS "))
            technical = r["subType"] == "Free Throw Technical"
            flagrant = "Flagrant" in r["subType"]
            foul = foul_anchor(
                rows,
                r,
                {"Flagrant Type 1"}
                if flagrant
                else {"Personal", "Personal Take", "Shooting", "Loose Ball"},
            )
            anchor = foul["actionNumber"]
            require(
                foul["teamId"] in teams
                and foul["teamId"] != tid
                and pid in at[anchor]
                and by_number[anchor][3]["wallclock"] <= e["wallclock"],
                "Foul credit differs",
            )
            match = re.fullmatch(r"Free Throw (?:Flagrant )?([123]) of ([123])", r["subType"])
            require(technical or match, "Unsupported free throw")
            attempt, total = (1, 1) if technical else map(int, match.groups())
            trip[anchor].append((pid, attempt, total))
        else:
            raise ValueError("Unsupported event type in reconciliation")
        require(e["scoreValue"] == pts and e["scoringPlay"] is bool(pts), "Different scoring event")
        if pts:
            score[tid] += pts
            require(
                (score[home], score[away]) == (int(r["scoreHome"]), int(r["scoreAway"])),
                "NBA scoring progression differs",
            )
            for i in at[anchor]:
                margins[q, i] += pts if sides[i] == tid else -pts
    for attempts in trip.values():
        shooter, _, size = attempts[0]
        require(
            attempts == [(shooter, j, size) for j in range(1, size + 1)], "Broken free throw trip"
        )
    for n, (q, tick, _, a) in by_number.items():
        if n in matched:
            continue
        label = a["type"]["text"]
        require(
            not a["scoringPlay"]
            and (
                label
                in {
                    "End Period",
                    "End Game",
                    "Jumpball",
                    "Full Timeout",
                    "Delay of Game",
                    "Ref-Initiated Review (Overturned)",
                }
                or (label == "Substitution" and (q == gap or tick == _end(q - 1)))
            ),
            "Unpaired alternate event",
        )
    return counts, margins, team_only


def reconstruct(game, day, box, evidence, *, previous=None):
    """Certify true and stale vectors separately. Never repair a malformed source in place."""
    doc = evidence["boxscoresummaryv3"]
    periods = period_count(doc, game)
    summary = doc["boxScoreSummary"]
    pbp = evidence["playbyplayv3"]["game"]
    espn = evidence["espn"]
    teams = {box[k]["teamId"]: box[k] for k in SIDES}
    home, away = box["homeTeamId"], box["awayTeamId"]
    require(
        box["gameId"] == game == pbp["gameId"]
        and list(teams) == [home, away]
        and summary["gameStatus"] == 3
        and summary["gameCode"]
        == day.replace("-", "") + "/" + teams[away]["teamTricode"] + teams[home]["teamTricode"],
        "Wrong game or venue",
    )
    players, ids, sides, active, lines, alternate = _participants(box, espn, day)
    at, ticks, starts, subs, events = _timeline(
        espn, ids, sides, active, periods, home, away, alternate
    )
    rows = pbp["actions"]
    require(0 < len(rows) <= 2200, "Invalid NBA play population")
    gap, lost = _periods(rows, periods, subs)
    roster = {tid: {i for i in players if sides[i] == tid} for tid in teams}
    opening = {}
    for n, (q, tick, _, _) in events.items():
        if tick > _end(q - 1):
            opening.setdefault(q, at[n])
    _rotation(game, evidence["gamerotation"], periods, gap, roster, ticks, opening, players)
    counts, margins, team_only = _cross_check(
        rows, teams, players, sides, alternate, at, events, gap
    )
    actual_gap = gap
    # A subsequent complete play feed can precede repaired logs. Only reuse
    # the authenticated earlier gap as a hypothesis for stale observations.
    if previous and not gap and previous["period"]:
        gap, lost = previous["period"], previous["lost_ticks"]
        require(
            1 < gap <= periods and 0 < lost < _end(gap) - _end(gap - 1),
            "Invalid prior clock evidence",
        )
    periods_range = range(1, periods + 1)
    true, stale = {}, {}
    for k in SIDES:
        tid = box[k]["teamId"]
        side = summary[k]
        scores = [sum(counts[q, tid, i, "pts"] for i in roster[tid]) for q in periods_range]
        require(
            side["teamId"] == tid
            and scores == [x["score"] for x in side["periods"]]
            and sum(scores) == side["score"] == teams[tid]["statistics"]["points"],
            "Quarter scores differ",
        )
        for i in sorted(roster[tid]):
            observed = players[i]["statistics"]
            current = {}
            old = {}
            on = gap and i in starts[gap]
            for col, key in ADDITIVE.items():
                value = sum(counts[q, tid, i, col.lower()] for q in periods_range)
                require(value == lines[i][col] == observed[key], "Player count differs: " + col)
                current[col] = value
                old[col] = value - (counts[gap, tid, i, col.lower()] if gap and not on else 0)
            current["PLUS_MINUS"] = sum(margins[q, i] for q in periods_range)
            current["MIN"] = sum(ticks[q, i] for q in periods_range) / 600
            require(
                abs(current["MIN"] - lines[i]["MIN"]) < 0.5
                and current["PLUS_MINUS"] == lines[i]["PLUS_MINUS"],
                "Alternate minutes or margin differ",
            )
            old["MIN"] = current["MIN"]
            old["PLUS_MINUS"] = current["PLUS_MINUS"]
            if gap:
                duration = _end(gap) - _end(gap - 1) - lost
                old["MIN"] += ((duration if on else 0) - ticks[gap, i]) / 600
                margin = 2 * scores[gap - 1] - sum(
                    summary[j]["periods"][gap - 1]["score"] for j in SIDES
                )
                old["PLUS_MINUS"] += (margin if on else 0) - margins[gap, i]
            require(
                observed["plusMinusPoints"] in (old["PLUS_MINUS"], current["PLUS_MINUS"]),
                "Unexplained Traditional margin",
            )
            true[i], stale[i] = current, old
        for col, key in ADDITIVE.items():
            require(
                sum(true[i][col] for i in roster[tid]) == teams[tid]["statistics"][key],
                "Traditional team total differs",
            )
    return dict(
        lines=true,
        stale=stale,
        roster=roster,
        gap=actual_gap,
        model_period=gap,
        lost=lost,
        minutes=_end(periods) // 600,
        team_only=team_only,
    )
