"""Qualification of the offline research index and its binding to published finals."""

import pandas as pd
import pytest

from nbatools.data import research
from nbatools.data.player_games import CoverageGap
from tools.compile_game_reference import (
    BUILDING_INDEX,
    building,
    checkpoints,
    lines,
    pack,
    reported_site,
    scored_leads,
    season_schedule,
    verified_leads,
)

GAME = ("0022000100", "2021-03-04", 11, 104, 12, 103)
SEASON = "2020-21"
REGULAR = "Regular Season"


def test_boundary_needs_completed_main_event_and_real_games_on_either_side():
    game = {
        "gameDateEst": "2021-03-07T00:00:00",
        "gameId": "0032000001",
        "gameLabel": "All-Star Game",
        "gameStatus": 3,
        "gameStatusText": "Final",
        "homeTeam": {"score": 170},
        "awayTeam": {"score": 150},
    }
    games = [
        dict(game, gameId="0022000100", gameDateEst="2021-03-04"),
        dict(game, gameId="0022000101", gameDateEst="2021-03-10"),
        dict(game, gameId="0032000002", gameDateEst="2021-03-05"),
        dict(game, gameDateEst="2021-02-14", gameStatus=1),
    ]
    schedule = dict(seasonYear=SEASON, leagueId="00", gameDates=[{"games": games}])
    with pytest.raises(ValueError):
        season_schedule({"leagueSchedule": schedule}, SEASON)
    games.append(game)
    _, boundary = season_schedule({"leagueSchedule": schedule}, SEASON)
    assert boundary == ["2021-03-04", "2021-03-07", "2021-03-10"]
    games.append(dict(game, gameId="0032000003", gameLabel="All-Star Championship"))
    with pytest.raises(ValueError):
        season_schedule({"leagueSchedule": schedule}, SEASON)


def test_published_breaks_and_cancellations():
    breaks = research.reference()["breaks"]
    assert "1998-99" not in breaks
    assert breaks[SEASON] == ["2021-03-04", "2021-03-07", "2021-03-10"]
    assert breaks["2025-26"] == ["2026-02-12", "2026-02-15", "2026-02-19"]
    assert all(last < event < first for last, event, first in breaks.values())
    # A changed regular-season schedule must invalidate a formerly correct split.
    rows = pd.DataFrame({"game_date": pd.to_datetime(["2021-03-04", "2021-03-09"])})
    with pytest.raises(CoverageGap, match="does not match"):
        research.attach_research(rows, SEASON, REGULAR, {"all_star"}, [])


def test_venue_aliases_require_physical_evidence():
    assert building(2019, {"arenaName": "STAPLES Center"}, None) == "Crypto.com Arena"
    assert building(2002, {"arenaName": "Reunion Arena"}, None) is None
    assert building(1997, {"arenaName": "ORACLE Arena"}, None) is None
    assert building(2001, {"arenaName": "tbd"}, "TD Garden") is None
    assert building(1999, {"arenaName": "American Airlines Arena"}, None) != building(
        2008, {"arenaName": "American Airlines Center"}, None
    )


def test_special_event_report_checks_both_scores_and_local_game_date():
    game = ("001", "2003-02-15", 1610612737, 90, 1610612738, 80)
    competition = dict(
        id="1",
        date="2003-02-16T01:00Z",
        status={"type": {"completed": True}},
        competitors=[dict(team={"id": "2"}, score="80"), dict(team={"id": "1"}, score="90")],
    )
    report = dict(
        header=dict(id="1", season={"year": 2003}, competitions=[competition]),
        article=dict(gameId=1, description="The game took place at the Spectrum."),
    )
    assert reported_site(report, "1", "The Spectrum", 2003, [game]) == "001"
    with pytest.raises(ValueError):
        reported_site(report, "1", "Spectrum Center", 2003, [game])
    with pytest.raises(ValueError):
        reported_site(report, "1", "The Spectrum", 2003, [game, ("002", *game[1:])])
    with pytest.raises(ValueError):
        reported_site(report, "1", "The Spectrum", 2003, [(*game[:-1], 81)])


def test_qualification_rejects_gaps_conflicts_and_invalid_overtimes():
    assert lines("[{'period': 1, 'value': 22}, {'period': 3, 'value': 32}]", 54) is None
    assert lines("[{'value': 25}, {'value': 23}, {'value': 34}, {'value': 21}]", 104) is None
    assert checkpoints({1: [20, 20, 20, 20, 2], 2: [20, 20, 20, 21, 3]}) is None
    assert checkpoints({1: [20, 25, 20, 15, 2], 2: [26, 18, 21, 15, 3]}) == (-6, 1, 0)
    with pytest.raises(ValueError, match="Missing"):
        verified_leads({11: 4}, GAME, None)
    for leads in ({11: 0, 12: 5}, {11: 11, 12: 1}, {11: 200, 12: 5}):
        with pytest.raises(ValueError, match="contradicts"):
            verified_leads(leads, GAME, (10, 3, -2))


def test_full_scoring_log_rejects_missing_actions_and_score_corrections():
    actions = []

    def add(period, kind, sub, score, made=0):
        actions.append(
            dict(
                actionId=len(actions) + 1,
                actionType=kind,
                subType=sub,
                period=period,
                scoreHome=score[0],
                scoreAway=score[1],
                shotValue=made,
                teamId=12 if made == 2 else 11,
                clock="PT12M00.00S" if sub == "start" else "PT00M00.00S",
            )
        )

    add(1, "period", "start", "00")
    add(1, "Made Shot", "", "02", 2)
    add(1, "Made Shot", "", "32", 3)
    add(1, "period", "end", "32")
    for period in (2, 3, 4):
        add(period, "period", "start", "32")
        add(period, "period", "end", "32")

    def reconstruct(rows, periods=None, *, credits=None):
        game = (*GAME[:3], 3, 12, 2)
        return scored_leads(
            {"gameId": game[0], "actions": rows}, game, 11, periods, credits=credits
        )

    expected = {11: 1, 12: 2}
    assert reconstruct(actions) == expected
    # A corrected intermediate display score cannot override reconciled
    # scoring credits and each team's complete, independent quarter totals.
    stale = [actions[0], dict(actions[1], scoreAway="9"), *actions[2:]]
    assert reconstruct(stale, {11: [3, 0, 0, 0], 12: [2, 0, 0, 0]}) == expected
    with pytest.raises(ValueError, match="period totals"):
        reconstruct(stale, {11: [0, 0, 3, 0], 12: [2, 0, 0, 0]})
    marked = [dict(row, personId=100, actionNumber=i) for i, row in enumerate(stale)]
    credits = {(11, 100, 3): 1, (12, 100, 2): 1}
    periods = {11: [3, 0, 0, 0], 12: [2, 0, 0, 0]}
    assert reconstruct(marked, periods, credits=credits) == expected
    with pytest.raises(ValueError, match="player boxes"):
        reconstruct(marked, periods, credits={(11, 100, 3): 1, (12, 101, 2): 1})
    marked[2]["actionNumber"] = 1
    with pytest.raises(ValueError, match="scoring order"):
        reconstruct(marked, periods, credits=credits)
    for bad in (actions[:-1], actions[1:], actions[:2] + actions[3:]):
        with pytest.raises(ValueError):
            reconstruct(bad)
    for changes in (dict(period=2), dict(scoreHome="", scoreAway=""), dict(scoreHome="2")):
        bad = [*actions[:2], dict(actions[2], **changes), *actions[3:]]
        with pytest.raises(ValueError):
            reconstruct(bad)


def test_game_join_is_reciprocal_and_invalidated_by_a_changed_final(monkeypatch):
    gid, day, a, x, b, y = GAME
    rows = pd.DataFrame(
        {
            "game_id": [gid, gid],
            "game_date": pd.to_datetime([day, day]),
            "team_id": [b, a],
            "opponent_team_id": [a, b],
            "team_pts": [y, x],
            "opp_pts": [x, y],
        }
    )
    block = pack([GAME], {gid: None}, {gid: {a: 14, b: 10}}, {gid: (3, -7, 0)})
    ref = {"games": {SEASON: {REGULAR: block}}, "buildings": BUILDING_INDEX}
    monkeypatch.setattr(research, "reference", lambda: ref)
    fields = {"arena", "max_deficit", "q1_deficit", "halftime_lead", "q3_lead"}
    research.attach_research(rows, SEASON, REGULAR, fields, [])
    assert rows.arena.isna().all()
    assert rows.max_deficit.tolist() == rows.opp_max_lead.tolist() == [14, 10]
    assert rows.q1_deficit.tolist() == [3, 0]
    assert rows.halftime_lead.tolist() == [7, 0]
    assert rows.q3_lead.tolist() == rows.q3_deficit.tolist() == [0, 0]
    rows.loc[1, "team_pts"] += 1
    with pytest.raises(ValueError, match="does not match"):
        research.attach_research(rows, SEASON, REGULAR, fields, [])
    rows.loc[1, "team_pts"] -= 1
    block["columns"]["arena"] = "AQ=="
    with pytest.raises(ValueError, match="does not match"):
        research.attach_research(rows, SEASON, REGULAR, fields, [])


def test_incomplete_current_day_is_never_silently_skipped(monkeypatch):
    (gid, day, *_) = GAME
    block = pack([GAME], {}, {gid: {11: 5, 12: 8}}, {})
    ref = {"games": {SEASON: {REGULAR: {"days": {day: block}}}}}
    monkeypatch.setattr(research, "reference", lambda: ref)
    with pytest.raises(CoverageGap, match="ends on"):
        research._lookup(
            [GAME, ("0022000101", "2021-03-10", 11, 93, 13, 99)], SEASON, REGULAR, {"leads"}
        )


def test_current_reference_detects_gaps_between_verified_dates(monkeypatch):
    later = ("0022000120", "2021-03-14", 11, 102, 12, 100)
    dates = {g[1]: pack([g], {}, {g[0]: {11: 8, 12: 9}}, {}) for g in (GAME, later)}
    monkeypatch.setattr(
        research, "reference", lambda: {"games": {SEASON: {REGULAR: {"days": dates}}}}
    )
    assert research._lookup([GAME], SEASON, REGULAR, {"leads"})["leads"][GAME[0]] == bytes([8, 9])
    with pytest.raises(CoverageGap, match="missing a verified date"):
        research._lookup([later], SEASON, REGULAR, {"leads"})
