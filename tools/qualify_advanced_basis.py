"""Independently check true shooting and observed no-FTA/no-OREB possessions."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from fractions import Fraction

import pandas as pd

from tools.period_event_evidence import clock_facts, period_facts, require
from tools.season_rollover_core_bridge import _literal_clock_seconds


def true_shooting(points, fga, fta):
    values = [Fraction(str(v)) for v in (points, fga, fta)]
    require(all(v.denominator == 1 and v >= 0 for v in values), "Invalid TS count basis")
    denominator = 2 * (values[1] + Fraction(11, 25) * values[2])
    require(denominator > 0 or values[0] == 0, "Invalid TS count basis: points without attempts")
    return values[0] / denominator if denominator else Fraction(0)


def table(raw, name):
    doc = json.loads(raw)
    records = [r for r in doc["resultSets"] if r["name"] == name]
    require(len(records) == 1, "Advanced source table identity differs")
    return pd.DataFrame(records[0]["rowSet"], columns=records[0]["headers"])


def possession_exposure(raw, whole_raw, traditional_raw, advanced_raw, *, team_id, period):
    """Count observed own-possession exposure, including an unfinished terminal one.

    This restricted oracle requires no own FTA or OREB and verifies every missed
    attempt is followed by an opponent defensive rebound before the next scoring
    attempt/turnover. It accepts neither a team possession scalar nor reported
    Advanced denominators as input to the count. Every original action is retained.
    """
    whole = json.loads(whole_raw)["boxScoreTraditional"]
    facts = period_facts(
        raw,
        game_id=whole["gameId"],
        final_teams={
            whole[s]["teamId"]: whole[s]["statistics"]["points"] for s in ["homeTeam", "awayTeam"]
        },
    )
    trace = []
    clocks = clock_facts(raw, whole_raw, period_report=facts, only_periods={period}, trace=trace)
    trad = json.loads(traditional_raw)["boxScoreTraditional"]
    advanced = json.loads(advanced_raw)["boxScoreAdvanced"]
    require(trad["gameId"] == advanced["gameId"] == whole["gameId"], "Usage identity differs")
    sides = [s for s in ["homeTeam", "awayTeam"] if trad[s]["teamId"] == team_id]
    require(len(sides) == 1, "Usage team identity missing")
    side = sides[0]
    require(advanced[side]["teamId"] == team_id, "Usage Advanced team identity differs")
    paired_teams = {whole[s]["teamId"] for s in ["homeTeam", "awayTeam"]}
    require(
        team_id in paired_teams and len(paired_teams) == 2, "Usage paired team identity differs"
    )
    opponent = next(tid for tid in paired_teams if tid != team_id)
    statistics = trad[side]["statistics"]
    require(
        statistics["freeThrowsAttempted"] == statistics["reboundsOffensive"] == 0,
        "Restricted usage oracle requires no own FTA or OREB",
    )
    lineups = {t["action_id"]: set(t["lineups"][team_id]) for t in trace}
    actions = [a for a in json.loads(raw)["game"]["actions"] if a["period"] == period]
    require(
        not any(a["actionType"] in {"Jump Ball"} for a in actions[2:]),
        "Midperiod possession jump requires another oracle",
    )
    for action in actions:
        owner = action["teamId"]
        if action["actionType"] in {"Made Shot", "Missed Shot", "Turnover", "Free Throw"}:
            require(owner in paired_teams, "Possession-changing actor has unknown team ownership")
        elif action["actionType"] == "Rebound":
            rebound_owner = owner if owner else action["personId"]
            require(rebound_owner in paired_teams, "Rebound has unknown team ownership")
    # The observed opening opponent turnover establishes initial possession.
    first = next(
        a
        for a in actions
        if a["actionType"] in {"Made Shot", "Missed Shot", "Turnover", "Free Throw"}
    )
    require(
        first["teamId"] == opponent and first["actionType"] == "Turnover",
        "Initial opponent possession is not established by this oracle",
    )
    active, pending_miss, possessions = None, None, []
    terminal_ft = re.compile(r"Free Throw ([123]) of ([123])")
    for action in actions:
        kind, aid, owner = action["actionType"], action["actionId"], action["teamId"]
        if kind == "Substitution":
            continue
        if active is not None:
            active["players"].update(lineups[aid])
        if pending_miss is not None:
            if kind == "Rebound":
                rebound_owner = owner if owner else action["personId"]
                require(rebound_owner == opponent, "Own missed attempt lacks defensive rebound")
                pending_miss = None
            elif kind in {"Made Shot", "Missed Shot", "Turnover", "Free Throw"}:
                raise ValueError("Own missed attempt lacks intervening defensive rebound")
        begins = owner == opponent and kind in {"Made Shot", "Turnover"}
        if (
            owner != team_id
            and kind == "Free Throw"
            and not action["description"].startswith("MISS ")
        ):
            match = terminal_ft.fullmatch(action.get("subType", ""))
            require(match is not None, "Unhandled opponent free-throw credit semantics")
            begins = match[1] == match[2]
        if kind == "Rebound":
            begins = (owner if owner else action["personId"]) == team_id
        if begins:
            require(active is None, "Overlapping own possession intervals")
            active = dict(start_action=aid, players=set(lineups[aid]))
        if owner == team_id and kind in {"Made Shot", "Missed Shot", "Turnover"}:
            require(active is not None, "Own ending action has no established possession")
            active.update(end_action=aid, incomplete=False)
            possessions.append(active)
            active = None
            if kind == "Missed Shot":
                pending_miss = aid
        if kind == "period" and action["subType"] == "end" and active is not None:
            active.update(end_action=aid, incomplete=True)
            possessions.append(active)
            active = None
    require(pending_miss is None and active is None, "Unclosed possession evidence")
    denominators = Counter(pid for p in possessions for pid in p["players"])
    rates = {p["personId"]: p["statistics"] for p in advanced[side]["players"]}
    require(
        not any(a["actionType"] == "Free Throw" and a["teamId"] == team_id for a in actions),
        "Own free-throw events contradict restricted source scope",
    )
    observed_players = {
        p["personId"]
        for p in trad[side]["players"]
        if _literal_clock_seconds(p["statistics"]["minutes"]) > 0
    }
    expected_players = {pid for pid, seconds in clocks[period][team_id].items() if seconds > 0}
    require(observed_players == expected_players, "Independent usage player population differs")
    cases = []
    for player in trad[side]["players"]:
        pid, stats = player["personId"], player["statistics"]
        if clocks[period][team_id].get(pid, Fraction(0)) <= 0:
            continue
        require(
            clocks[period][team_id][pid]
            == _literal_clock_seconds(stats["minutes"])
            == _literal_clock_seconds(rates[pid]["minutes"]),
            "Independent usage sample clock differs",
        )
        # Numerators come from literal actions, with direct counts as cross-check.
        numerator = sum(
            a["personId"] == pid
            and a["teamId"] == team_id
            and a["actionType"] in {"Made Shot", "Missed Shot", "Turnover"}
            for a in actions
        )
        require(
            numerator == stats["fieldGoalsAttempted"] + stats["turnovers"],
            "Independent usage numerator differs from source counts",
        )
        denominator = denominators[pid]
        require(denominator > 0 and numerator <= denominator, "Invalid usage exposure denominator")
        exact = Fraction(numerator, denominator)
        reported = Fraction(str(rates[pid]["usagePercentage"]))
        cases.append(
            dict(
                player_id=pid,
                numerator=numerator,
                exposure_denominator=denominator,
                exact_ratio=str(exact),
                reported_rate=str(reported),
                matches=abs(exact - reported) <= Fraction(1, 2000),
                reported_possessions_corroborates=denominator == rates[pid]["possessions"],
            )
        )
    require(
        cases and all(c["matches"] for c in cases), "Event exposure does not qualify reported usage"
    )
    for possession in possessions:
        possession["players"] = sorted(possession["players"])
    return dict(
        game_id=whole["gameId"],
        team_id=team_id,
        period=period,
        scope="no_own_FTA_no_own_OREB_with_complete_event_lineups",
        cases=cases,
        possessions=possessions,
        sample_usage_accepted=True,
        reported_possessions_used_as_oracle=False,
        full_independent_NBA_usage_accepted=False,
        source_sha256={
            name: hashlib.sha256(value).hexdigest()
            for name, value in [
                ("events", raw),
                ("whole", whole_raw),
                ("traditional", traditional_raw),
                ("advanced", advanced_raw),
            ]
        },
    )
