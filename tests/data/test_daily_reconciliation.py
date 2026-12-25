"""A different game and period, with no network access or production data."""

import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from nbatools.operations.daily_evidence import source_fingerprint
from tools import daily_reconciliation as recovery
from tools.daily_data_trial import ADDITIVE
from tools.daily_handoff import _check_member
from tools.readiness_refresh import DailyTransport
from tools.recovery_events import ESPN_FIELDS, SIDES
from tools.recovery_sources import _get, locate

GAME = "0022600987"
DAY = "2027-02-09"
EVENT = "409999999"
STAMP = datetime(2027, 2, 10, 17, tzinfo=UTC)
REV = "e" * 40


def specimen(folder, *, gap=True, points=2):
    """A reserve plays the entire second period and scores the game's only basket."""
    folder.mkdir()
    box = dict(gameId=GAME, homeTeamId=1, awayTeamId=2)
    summary = dict(gameId=GAME, gameStatus=3, period=4, gameCode="20270209/BOSDEN")
    detail = dict(gameId=GAME)
    competition = dict(date=DAY + "T22:00Z", status=dict(type=dict(completed=True)), competitors=[])
    espn = dict(
        header=dict(id=EVENT, competitions=[competition]), boxscore=dict(players=[]), plays=[]
    )
    rotation = dict(parameters=dict(GameID=GAME, LeagueID="00"), resultSets=[])
    teams, players, bio, advanced, base, season = [], [], [], [], [], []
    zero = dict.fromkeys(ADDITIVE, 0)
    zero.update(FG_PCT=0.0, FG3_PCT=0.0, FT_PCT=0.0)
    basket = dict(
        zero,
        PTS=points,
        FGM=1,
        FGA=1,
        FG_PCT=1.0,
        FG3M=points - 2,
        FG3A=points - 2,
        FG3_PCT=float(points - 2),
    )

    def stats(line):
        result = {v: line[k] for k, v in ADDITIVE.items()}
        result.update({name + "Percentage": line[p + "_PCT"] for p, name in recovery.RATES.items()})
        return result

    for tid, k in enumerate(SIDES, 1):
        home = tid == 1
        team = dict(id=str(tid), abbreviation="DEN" if home else "BOS")
        final = points if home else 0
        margin = points if home else -points
        key = dict(GAME_ID=GAME, TEAM_ID=tid)
        competition["competitors"].append(dict(team=team, score=str(final), homeAway=k[:-4]))
        summary[k] = dict(
            teamId=tid,
            score=final,
            periods=[dict(period=q, score=final if q == 2 else 0) for q in range(1, 5)],
        )
        detail[k] = dict(
            teamId=tid, statistics=dict(possessions=96, offensiveRating=round(100 * final / 96, 1))
        )
        box[k] = dict(
            teamId=tid,
            teamTricode=team["abbreviation"],
            statistics=stats(basket if home else zero),
            players=[],
        )
        teams.append(
            dict(
                basket if home else zero,
                **key,
                GAME_DATE=DAY,
                TEAM_ABBREVIATION=team["abbreviation"],
                MATCHUP="DEN vs. BOS" if home else "BOS @ DEN",
                MIN=240,
                PLUS_MINUS=margin,
            )
        )
        length = 48 - 16 / 60 if gap else 48.0
        base.append(dict(zero if gap or not home else basket, **key, MIN=length))
        pace = round(96 * 48 / length, 2)
        advanced.append(dict(key, MIN=48, POSS=96, PACE=pace))
        season.append(dict(TEAM_ID=tid, POSS=96, PACE=pace))
        group = dict(keys=ESPN_FIELDS, athletes=[])
        espn["boxscore"]["players"].append(dict(team=team, statistics=[group]))
        stints = []
        rotation["resultSets"].append(
            dict(
                name=k[0].upper() + k[1:],
                headers="GAME_ID TEAM_ID PERSON_ID IN_TIME_REAL OUT_TIME_REAL".split(),
                rowSet=stints,
            )
        )
        for number in range(1, 7 if home else 6):
            pid = 10 * tid + number
            shot = pid == 16
            name = "Player" + str(pid)
            minutes = {11: 36, 16: 12}.get(pid, 48)
            pm = 0 if pid == 11 else margin
            line = basket if shot else zero
            stale = gap and shot
            prior = dict(
                zero if stale else line,
                **key,
                PLAYER_ID=pid,
                MIN=(0.0 if stale else length) if gap else float(minutes),
                PLUS_MINUS=(0 if stale else margin) if gap else pm,
            )
            players.append(prior)
            bio.append(dict(PLAYER_ID=pid, PTS=prior["PTS"], AST=0, REB=0))
            intervals = {11: [(0, 7200), (14400, 28800)], 16: [(7200, 14400)]}.get(
                pid, [(0, 28800)]
            )
            stints.extend([GAME, tid, pid, a, b] for a, b in intervals)
            box[k]["players"].append(
                dict(
                    firstName="Test",
                    familyName=name,
                    position="" if shot else "G",
                    personId=pid,
                    statistics=dict(stats(line), minutes=f"{minutes}:00", plusMinusPoints=pm),
                )
            )
            shots = f"{int(shot)}-{int(shot)}"
            threes = "1-1" if line["FG3M"] else "0-0"
            group["athletes"].append(
                dict(
                    athlete=dict(id=str(pid), displayName="Test " + name),
                    didNotPlay=False,
                    starter=not shot,
                    stats=[
                        str(minutes),
                        str(line["PTS"]),
                        shots,
                        threes,
                        "0-0",
                        *(["0"] * 8),
                        str(pm),
                    ],
                )
            )
    rows = []

    def event(q, number, kind, clock, actors=(), score=0):
        hit = kind == "Jump Shot"
        espn["plays"].append(
            dict(
                id=EVENT + str(number),
                sequenceNumber=str(number),
                period=dict(number=q),
                clock=dict(displayValue=clock),
                type=dict(text=kind),
                participants=[dict(athlete=dict(id=str(i))) for i in actors],
                team=dict(id="1"),
                scoringPlay=hit,
                shootingPlay=hit,
                scoreValue=points if hit else 0,
                pointsAttempted=points,
                homeScore=score,
                awayScore=0,
            )
        )

    def action(q, n, kind, clock, score, sub=""):
        hit = kind == "Made Shot"
        rows.append(
            dict(
                period=q,
                actionNumber=n,
                actionId=len(rows) + 1,
                clock=clock,
                actionType=kind,
                subType=sub,
                description="",
                scoreHome=score,
                scoreAway=0,
                shotValue=points,
                teamId=int(hit),
                personId=16 if hit else 0,
            )
        )

    for q in range(1, 5):
        if q != 2 or not gap:
            action(q, 10 * q, "period", "PT12M00S", points if q > 2 else 0, "start")
        if q == 2:
            event(q, 21, "Substitution", "12:00", [16, 11])
            event(q, 22, "Jump Shot", "11:44", [16], points)
            action(q, 22, "Made Shot", "PT11M44S", points)
        if q == 3:
            event(q, 31, "Substitution", "12:00", [11, 16], points)
        event(q, 10 * q + 9, "End Period", "0:00", score=points if q >= 2 else 0)
        action(q, 10 * q + 9, "period", "PT00M00S", points if q >= 2 else 0, "end")
    event(4, 50, "End Game", "0:00", score=points)
    docs = dict(
        identity=dict(
            revision=REV, espn_revision="c" * 40, event=EVENT, committed=STAMP.isoformat()
        ),
        boxscoresummaryv3=dict(boxScoreSummary=summary),
        boxscoreadvancedv3=dict(boxScoreAdvanced=detail),
        gamerotation=rotation,
        playbyplayv3=dict(game=dict(gameId=GAME, actions=rows)),
        espn=espn,
    )

    def run(prior=None):
        target = folder / GAME
        target.mkdir(exist_ok=True)
        for name, data in docs.items():
            (target / (name + ".json")).write_text(json.dumps(data))
        inputs = {
            f"boxscoretraditionalv3/2027/{GAME}.json": json.dumps(
                dict(boxScoreTraditional=box)
            ).encode()
        }
        for key, values in dict(base=base, advanced=advanced, bio=bio, season=season).items():
            inputs[recovery.INPUTS[key]] = json.dumps(
                dict(
                    resultSets=[
                        dict(headers=list(values[0]), rowSet=[list(row.values()) for row in values])
                    ]
                )
            ).encode()
        return recovery.Recovery(
            pd.DataFrame(teams),
            pd.DataFrame(players),
            inputs.__getitem__,
            prior or {},
            folder,
            REV,
            STAMP,
            [GAME],
        )

    return run, docs, players, bio, advanced, base, teams


def test_full_game_and_subsequent_revisions(tmp_path):
    run, docs, players, bio, advanced, base, teams = specimen(tmp_path / "broken")
    result = run()
    assert result.players.groupby("TEAM_ID").MIN.sum().tolist() == [240, 240]
    assert (
        result.players.PTS.sum() == 2
        and result.players.loc[result.players.PLAYER_ID == 16, "MIN"].item() == 12
    )
    assert {r["source"] for r in result.ledger["changes"]} == {
        "players",
        "bio",
        "advanced",
        "season",
        "base",
    }
    assert result.normalized("base", pd.DataFrame(base)).PTS.sum() == 2 and base[0]["PTS"] == 0
    assert result.normalized("advanced", pd.DataFrame(advanced)).PACE.tolist() == [96, 96]
    prior = {"recovery": result.binding}
    assert run(prior).binding["games"][GAME]["state"] == "reverified"
    # Counts may be fixed while rates, clocks and season totals still lag.
    players[5].update(PTS=2, FGM=1, FGA=1)
    assert run(prior).players.FG_PCT.sum() == 1
    for points, state in [(2, "confirmed"), (3, "superseded")]:
        clean = specimen(tmp_path / state, gap=False, points=points)[0]
        result = clean(prior)
        assert result.ledger["changes"] == [] and result.binding["games"][GAME]["state"] == state
    with pytest.raises(ValueError, match="Conflicting official"):
        specimen(tmp_path / "conflict", points=3)[0](prior)


@pytest.mark.parametrize(
    "failure",
    [
        "copy",
        "team",
        "actor",
        "clock",
        "roster",
        "rotation",
        "aggregate",
        "pace",
        "base",
        "sub",
        "unexplained",
        "period",
        "revision",
    ],
)
def test_conflicting_or_dependent_evidence_cannot_pass(tmp_path, failure):
    run, docs, players, bio, advanced, base, _ = specimen(tmp_path / "evidence")
    espn = docs["espn"]
    if failure == "copy":
        docs["espn"] = docs["playbyplayv3"]
    if failure == "revision":
        docs["identity"]["espn_revision"] = REV
    if failure == "actor":
        espn["plays"][2]["participants"][0]["athlete"]["id"] = "12"
    if failure == "clock":
        espn["plays"][2]["clock"]["displayValue"] = "11:43"
    if failure == "sub":
        espn["plays"].pop(1)
    if failure == "period":
        docs["boxscoresummaryv3"]["boxScoreSummary"]["period"] = 5
    if failure == "roster":
        espn["boxscore"]["players"][0]["statistics"][0]["athletes"].pop()
    if failure == "rotation":
        docs["gamerotation"]["resultSets"][0]["rowSet"][0][-1] -= 1
    if failure == "team":
        espn["header"]["competitions"][0]["competitors"][0]["score"] = "1"
    if failure == "aggregate":
        bio[5]["PTS"] = 1
    if failure == "pace":
        advanced[1]["PACE"] = 96.7
    if failure == "base":
        base[0]["FGA"] = 2
    if failure == "unexplained":
        players[3]["AST"] = 1
    with pytest.raises((KeyError, ValueError)):
        run()


def test_ordinary_path_no_investigation_and_bounded_escalation(tmp_path):
    _, _, players, _, _, _, teams = specimen(tmp_path / "valid", gap=False)
    t, p = pd.DataFrame(teams), pd.DataFrame(players)
    assert recovery.classify(t, p, [GAME], {}) == []
    assert recovery.classify(t, p, [], {}) == []
    p.loc[0, "MIN"] -= 1
    assert recovery.classify(t, p, [GAME], {}) == [GAME]
    with pytest.raises(ValueError, match="budget"):
        recovery.classify(
            t,
            p,
            [GAME],
            dict(recovery=dict(games={k: dict(state="recovered") for k in ["1", "2"]})),
        )
    daily = DailyTransport()
    daily.requests = 64
    with pytest.raises(ValueError, match="budget"):
        _get("https://invalid.invalid", 100, daily)
    assert source_fingerprint({}) != source_fingerprint({"recovery": {"changes": []}})
    prefix = f"captures/{'0' * 64}/recovery/{GAME}/"
    _check_member(prefix + "espn.json")
    for name in ["../espn.json", "unrelated.json", "espn.json/other"]:
        with pytest.raises(ValueError):
            _check_member(prefix + name)


def test_locator_rejects_ambiguous_or_incomplete_records():
    box = {
        k: dict(teamTricode=a, statistics=dict(points=b))
        for k, a, b in zip(SIDES, ["DEN", "BOS"], [2, 0], strict=True)
    }
    fields = b"id,game_date,status_type_completed,home_abbreviation,home_score,away_abbreviation,away_score\n"
    row = f"{EVENT},{DAY},true,DEN,2,BOS,0\n".encode()
    assert locate(fields + row, DAY, box) == EVENT
    for buf in [fields + row[:-1], fields + row * 2, fields + row.replace(b"true", b"false")]:
        with pytest.raises(ValueError):
            locate(buf, DAY, box)
