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
# The same immutable snapshot also contains the subsequent games in _slate.
STAMP = datetime(2027, 2, 16, 17, tzinfo=UTC)
REV = "e" * 40


def _bind_alternate(docs):
    if "espn" in docs:
        commit = dict(
            sha="c" * 40,
            commit=dict(tree=dict(sha="d" * 40), committer=dict(date=STAMP.isoformat())),
        )
        docs["identity"]["espn_source"] = recovery.sources.alternate_receipt(
            commit, docs["identity"]["event"], json.dumps(docs["espn"]).encode()
        )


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
            teamId=tid, statistics=dict(possessions=4, offensiveRating=round(100 * final / 4, 1))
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
                WL="W" if home else "L",
                MIN=240,
                PLUS_MINUS=margin,
            )
        )
        length = 48 - 16 / 60 if gap else 48.0
        base.append(dict(zero if gap or not home else basket, **key, MIN=length))
        # A team shot-clock turnover in each scoreless quarter starts
        # the other side's final possession. Team-only turnovers are inclusive.
        base[-1]["TOV"] = 3 if home else 0
        pace = round(4 * 48 / length, 2)
        advanced.append(dict(key, MIN=48, POSS=4, PACE=pace))
        season.append(dict(TEAM_ID=tid, POSS=4, PACE=pace))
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
        if q != 2:
            event(q, 10 * q + 5, "Shot Clock Turnover", "11:36", score=points if q > 2 else 0)
            action(
                q, 10 * q + 5, "Turnover", "PT11M36S", points if q > 2 else 0, "Shot Clock Turnover"
            )
            rows[-1]["personId"] = 1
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

    def run(prior=None, *, review=None):
        _bind_alternate(docs)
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
        run.inputs = inputs
        return recovery.Recovery(
            pd.DataFrame(teams),
            pd.DataFrame(players),
            inputs.__getitem__,
            prior or {},
            folder,
            REV,
            STAMP,
            [GAME],
            review=review,
        )

    run.season = season
    run.box = box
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
    assert result.normalized("advanced", pd.DataFrame(advanced)).PACE.tolist() == [4, 4]
    assert result.binding["games"][GAME]["provenance"]["season_adjustments"] == [
        "bio.PTS",
        "season.PACE",
    ]
    prior = {"recovery": result.binding}
    assert run(prior).binding["games"][GAME]["state"] == "settled"
    # Counts may be fixed while rates, clocks and season totals still lag.
    players[5].update(PTS=2, FGM=1, FGA=1)
    assert run(prior).players.FG_PCT.sum() == 1
    for points, state in [(2, "confirmed"), (3, "superseded")]:
        clean, docs, *_ = specimen(tmp_path / state, gap=False, points=points)
        _official(docs)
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
        "fabricated_revision",
        "premature",
    ],
)
def test_conflicting_or_dependent_evidence_cannot_pass(tmp_path, failure):
    run, docs, players, bio, advanced, base, _ = specimen(tmp_path / "evidence")
    espn = docs["espn"]
    if failure == "copy":
        docs["espn"] = docs["playbyplayv3"]
    if failure == "revision":
        docs["identity"]["espn_revision"] = REV
    if failure == "fabricated_revision":
        docs["identity"]["espn_revision"] = "a" * 40
    if failure == "premature":
        docs["espn"]["header"]["competitions"][0]["date"] = "2027-02-20T02:00Z"
    if failure == "actor":
        espn["plays"][3]["participants"][0]["athlete"]["id"] = "12"
    if failure == "clock":
        espn["plays"][3]["clock"]["displayValue"] = "11:43"
    if failure == "sub":
        espn["plays"].pop(2)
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
    ids = [GAME, "0022600988", "0022600989"]
    ts = pd.concat([t.assign(GAME_ID=g) for g in ids])
    ps = pd.concat([p.assign(GAME_ID=g) for g in ids])
    # Discovery covers the whole slate. The two-game cap applies at acquisition.
    assert recovery.classify(ts, ps, ids, {}) == ids
    prior = dict(recovery=dict(games={g: dict(state="settled") for g in ids[1:]}))
    assert recovery.classify(ts, ps, [GAME], prior) == ids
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


@pytest.mark.parametrize(
    "game,scores,reported",
    [
        ("0022600118", (123, 112), (11, -10.8)),
        ("0022600206", (118, 102), (16, -17.6)),
        ("0022600231", (108, 116), (-15, 15)),
    ],
)
def test_first_observation_uses_paired_scores(game, scores, reported):
    teams, players = [], []
    for tid, score in enumerate(scores):
        margin = score - scores[1 - tid]
        key = dict(GAME_ID=game, TEAM_ID=tid + 1)
        teams.append(dict(key, PTS=score, PLUS_MINUS=reported[tid], WL="W" if margin > 0 else "L"))
        players.append(dict(key, PTS=score, PLUS_MINUS=5 * margin, MIN=240))
    t, p = pd.DataFrame(teams), pd.DataFrame(players)
    assert recovery.classify(t, p, [game], {}) == []
    assert tuple(t.PLUS_MINUS) == reported
    p.loc[0, "PLUS_MINUS"] += 1
    assert recovery.classify(t, p, [game], {}) == [game]
    with pytest.raises(ValueError, match="wl mismatch"):
        recovery.classify(t.assign(WL="W"), p, [game], {})


def test_substitution_moved_sixteen_seconds_within_rounded_minute(tmp_path):
    run, docs, *_ = specimen(tmp_path / "moved")
    # Both players' alternate minutes still round the same way and the
    # substitution precedes the basket. There is no stoppage at that time.
    docs["espn"]["plays"][2]["clock"]["displayValue"] = "11:44"
    with pytest.raises(ValueError, match="stopped-clock"):
        run()


def test_two_consistently_changed_denominators_cannot_justify_pace(tmp_path):
    run, docs, _, _, advanced, base, _ = specimen(tmp_path / "denominators")
    for k, team, season, recorded, pts in zip(
        SIDES, advanced, run.season, base, (2, 0), strict=True
    ):
        team.update(POSS=5, PACE=round(5 * 48 / recorded["MIN"], 2))
        season.update(POSS=5, PACE=team["PACE"])
        detail = docs["boxscoreadvancedv3"]["boxScoreAdvanced"][k]["statistics"]
        detail.update(possessions=5, offensiveRating=20 * pts)
    with pytest.raises(ValueError, match="possession"):
        run()


def _official(docs):
    docs.pop("espn")
    docs["identity"] = dict(revision=REV, kind="official")


def test_anonymous_team_block_requires_a_unique_on_court_credit_and_paired_attempt(tmp_path):
    run, docs, *_ = specimen(tmp_path / "team", gap=False)
    home, away = (run.box[side] for side in SIDES)
    home["teamName"], away["teamName"] = "Nuggets", "Celtics"
    home["statistics"]["blocks"] = home["players"][0]["statistics"]["blocks"] = 1
    rows = docs["playbyplayv3"]["game"]["actions"]
    shot = dict(
        rows[2],
        actionNumber=16,
        actionType="Heave",
        subType="Team Field Goal Attempt",
        shotValue=0,
        isFieldGoal=0,
        location="v",
        description="CELTICS Heave",
    )
    block = dict(
        shot, actionType="", subType="", location="h", description="Player11 BLOCK (1 BLK)"
    )
    rebound = dict(
        shot, actionNumber=17, actionType="Rebound", personId=2, description="Celtics Rebound"
    )
    rows[2:2] = [shot, block, rebound]
    for i, row in enumerate(rows, 1):
        row["actionId"] = i

    def counts():
        return recovery.scorer_counts(GAME, DAY, run.box, docs)

    before = json.dumps(rows)
    facts = counts()
    assert facts["heave_blocks"] == [
        dict(action_id=4, paired_action=3, period=1, team_id=1, player_id=11, ordinal=1)
    ]
    assert facts["lines"][11]["BLK"] == 1 and json.dumps(rows) == before
    for item, key, wrong in [
        (shot, "location", "h"),
        (shot, "clock", "PT00M01S"),
        (shot, "actionNumber", 15),
        (block, "description", "Player11 BLOCK (2 BLK)"),
        (rebound, "personId", 1),
        (block, "description", "Player16 BLOCK (1 BLK)"),
        (home["players"][1], "familyName", "Player11"),
    ]:
        original = item[key]
        item[key] = wrong
        with pytest.raises(ValueError, match="(?i)block|heave"):
            counts()
        item[key] = original


def test_official_confirmation_and_supersession_do_not_need_secondary_provider(tmp_path):
    run, *_ = specimen(tmp_path / "before")
    prior = dict(recovery=run().binding)
    for points, state in [(2, "confirmed"), (3, "superseded")]:
        revised, docs, players, *_ = specimen(tmp_path / state, gap=False, points=points)
        _official(docs)
        receipt = revised(prior)
        assert receipt.binding["games"][GAME]["state"] == state
        assert receipt.ledger["changes"] == []
        # A prior official confirmation stays under surveillance.
        players[5].update(PTS=0, FGM=0, FGA=0)
        with pytest.raises(ValueError, match="Conflicting official|Unexplained players"):
            revised(dict(recovery=receipt.binding))


def test_rotation_can_catch_up_before_the_same_stale_traditional_box(tmp_path):
    from nbatools.operations.daily_evidence import _case

    before, *_ = specimen(tmp_path / "gap")
    revised, docs, players, *_ = specimen(tmp_path / "fixed", gap=False)
    _official(docs)
    for fixture in (before, revised):
        lines = fixture.box["homeTeam"]["players"]
        lines[0]["statistics"]["plusMinusPoints"] = 2
        lines[5]["statistics"]["plusMinusPoints"] = 0
    first = before()
    prior = dict(recovery=first.binding)
    repaired = revised(prior)
    case = repaired.binding["games"][GAME]
    _case(case, first.binding["games"][GAME])
    assert not repaired.ledger["changes"]
    assert case["state"] == "reopened" and case["provenance"]["traditional_clock_pending"]
    assert revised(dict(recovery=repaired.binding)).binding["games"][GAME]["state"] == "settled"
    assert case["provenance"]["exact_official_clock"]
    # Neither unrelated new damage nor a changed contradictory box can
    # borrow the original permission.
    players[1]["PLUS_MINUS"] = 1
    with pytest.raises(ValueError, match="Unexplained players"):
        revised(prior)
    players[1]["PLUS_MINUS"] = 2
    lines[5]["statistics"]["plusMinusPoints"] = 1
    with pytest.raises(ValueError, match="Traditional margin"):
        revised(prior)
    lines[0]["statistics"]["plusMinusPoints"] = 0
    lines[5]["statistics"]["plusMinusPoints"] = 2
    assert revised(dict(recovery=repaired.binding)).binding["games"][GAME]["state"] == "confirmed"


def test_count_lag_and_partially_repaired_rates_use_smallest_proof(tmp_path):
    run, docs, players, bio, _, base, teams = specimen(tmp_path / "counts", gap=False)
    docs.pop("espn")
    docs.pop("gamerotation")
    docs.pop("boxscoreadvancedv3")
    docs["identity"] = dict(revision=REV, kind="counts")
    players[5].update(PTS=0, FGM=0, FGA=0, FG_PCT=0.0)
    base[0].update(PTS=0, FGM=0, FGA=0, FG_PCT=0.0)
    bio[5]["PTS"] = 0
    receipt = run()
    assert receipt.players.PTS.sum() == 2
    assert receipt.normalized("bio", pd.DataFrame(bio)).PTS.sum() == 2
    assert receipt.normalized("base", pd.DataFrame(base)).FG_PCT.sum() == 1
    assert set(receipt.binding["games"][GAME]["sources"]) == {
        "identity",
        "boxscoresummaryv3",
        "playbyplayv3",
    }
    players[5].update(PTS=2, FGM=1, FGA=1)
    prior = dict(recovery=receipt.binding)
    revised = run(prior)
    assert revised.players.FG_PCT.sum() == 1
    assert revised.binding["games"][GAME]["state"] == "reopened"
    assert recovery.classify(pd.DataFrame(teams), pd.DataFrame(players), [], prior) == [GAME]
    plays = docs["playbyplayv3"]["game"]["actions"]
    next(a for a in plays if a["actionType"] == "Made Shot")["personId"] = 15
    with pytest.raises(ValueError, match="Player count"):
        run(prior)


def _slate(folder, samples, *, prior=None, fixed=()):
    """Overlapping players, teams and season products on consecutive dates."""
    raw = {}
    folder.mkdir()
    ts, ps, bases, logs = [], [], [], []
    for n, (run, docs, players, bio, advanced, base, teams) in enumerate(samples):
        gid = str(int(GAME) + n).zfill(10)
        date = f"2027-02-{9 + n:02d}"

        def game(value, gid=gid, date=date, index=n):
            return json.loads(
                json.dumps(value)
                .replace(GAME, gid)
                .replace(DAY, date)
                .replace(DAY.replace("-", ""), date.replace("-", ""))
                .replace(EVENT, str(int(EVENT) + index))
            )

        data = game(docs)
        _bind_alternate(data)
        if n in fixed:
            _official(data)
        (folder / gid).mkdir()
        for name, doc in data.items():
            (folder / gid / (name + ".json")).write_text(json.dumps(doc))
        raw[f"boxscoretraditionalv3/2027/{gid}.json"] = json.dumps(
            dict(boxScoreTraditional=game(run.box))
        ).encode()
        ts.extend(game(teams))
        ps.extend(game(players))
        bases.extend(game(base))
        logs.extend(game(advanced))
    players = pd.DataFrame(ps)
    base = pd.DataFrame(bases)
    advanced = pd.DataFrame(logs)
    season = advanced.groupby("TEAM_ID", as_index=False).POSS.sum()
    season["PACE"] = (season.POSS * 48 / base.groupby("TEAM_ID").MIN.sum().to_numpy()).round(2)
    bio = players.groupby("PLAYER_ID", as_index=False)[["PTS", "AST", "REB"]].sum()
    for name, table in dict(bio=bio, season=season, base=base, advanced=advanced).items():
        raw[recovery.INPUTS[name]] = json.dumps(
            dict(resultSets=[dict(headers=list(table), rowSet=table.values.tolist())])
        ).encode()
    return recovery.Recovery(
        pd.DataFrame(ts),
        players,
        raw.__getitem__,
        dict(recovery=prior.binding) if prior else {},
        folder,
        REV,
        STAMP,
        sorted(players.GAME_ID.unique()),
    )


def test_consecutive_slates_retain_proofs_and_track_official_repairs(tmp_path):
    samples = [specimen(tmp_path / str(i)) for i in range(4)]
    first = _slate(tmp_path / "first", samples[:2])
    second = _slate(tmp_path / "second", samples, prior=first)
    assert [v["state"] for v in second.binding["games"].values()] == [
        "settled",
        "settled",
        "recovered",
        "recovered",
    ]
    assert sum(v["investigated"] for v in second.binding["games"].values()) == 2
    samples[0] = specimen(tmp_path / "same", gap=False)
    samples[1] = specimen(tmp_path / "new", gap=False, points=3)
    third = _slate(tmp_path / "third", samples, prior=second, fixed=(0, 1))
    assert [v["state"] for v in third.binding["games"].values()] == [
        "confirmed",
        "superseded",
        "settled",
        "settled",
    ]
    assert third.players.PTS.sum() == 9
    assert third.tables["bio"].PTS.sum() == 9
    assert list(third.tables["season"].PACE) == [4, 4]
    assert all(
        v["provenance"]["independent_event_feeds"] is False for v in third.binding["games"].values()
    )
    fourth = _slate(tmp_path / "fourth", samples, prior=third, fixed=(0, 1))
    assert not any(v["investigated"] for v in fourth.binding["games"].values())
    samples[1][2][5]["FG3_PCT"] = 0
    with pytest.raises(ValueError, match="Conflicting official"):
        _slate(tmp_path / "conflict", samples, prior=fourth, fixed=(0, 1))


def test_reuse_pinned_proofs_without_secondary_network_and_reject_tampering(tmp_path, monkeypatch):
    sources = recovery.sources
    sample = specimen(tmp_path / "sample")
    old = _slate(tmp_path / "original", [sample, sample])
    looked_up = []

    def directory(revision, name, daily):
        looked_up.append(name)
        result = {}
        for game in old.binding["games"]:
            buf = (tmp_path / "original" / game / (name + ".json")).read_bytes()
            result[game + ".json"] = dict(type="blob", size=len(buf), sha=sources.git_blob(buf))
        return result

    def no_network(*args, **kwargs):
        pytest.fail("Unchanged evidence must not be fetched")

    monkeypatch.setattr(sources, "daily_directory", directory)
    monkeypatch.setattr(sources, "_get", no_network)
    retained = tmp_path / "original"
    revision = "6" * 40
    stage = sources.Acquisition(revision, DailyTransport(), retained)
    for game, proof in old.binding["games"].items():
        target = tmp_path / "next" / game
        stage.acquire(target, game, DAY, sample[0].box, proof, "clock")
        _, hashes = sources.load(target, revision, STAMP)
        assert all(v == proof["sources"][k] for k, v in hashes.items() if k != "identity")
    assert set(looked_up) == set(sources.NBA) and len(looked_up) == 4
    assert not stage.investigations
    (retained / GAME / "espn.json").write_text("{}")
    with pytest.raises(ValueError, match="hash differs"):
        stage.acquire(
            tmp_path / "changed", GAME, DAY, sample[0].box, old.binding["games"][GAME], "clock"
        )


def test_committed_proof_states_are_rederived_and_cannot_claim_independent_feeds(tmp_path):
    from copy import deepcopy

    from nbatools.operations.daily_evidence import _recovery

    sample = specimen(tmp_path / "evidence")
    first = _slate(tmp_path / "one", [sample])
    second = _slate(tmp_path / "two", [sample], prior=first)
    inputs = {
        f"boxscoretraditionalv3/2027/{GAME}.json": second.binding["games"][GAME]["traditional"]
    }

    def verify(proof):
        old = {"recovery": first.binding}
        report = dict(recovery=proof, player_rows=len(second.players), source_revision=REV)
        new = dict(recovery=dict(digest=recovery.fingerprint(proof), games=proof["games"]))
        _recovery(report, old, new, inputs, [])

    verify(second.ledger)
    for tamper in ("independence", "capture", "solution", "state", "clock", "budget", "downgrade"):
        proof = deepcopy(second.ledger)
        case = proof["games"][GAME]
        if tamper == "independence":
            case["provenance"]["independent_event_feeds"] = True
        elif tamper == "clock":
            case["provenance"]["substitutions"] = []
        elif tamper == "capture":
            case["sources"].pop("playbyplayv3")
        elif tamper == "solution":
            case["solution"] = "1" * 64
        elif tamper == "state":
            case["state"] = "confirmed"
        elif tamper == "budget":
            case["investigated"] = True
        else:
            proof["policy"] = 1
        with pytest.raises(ValueError):
            verify(proof)


@pytest.mark.parametrize("damage", ["minute", "margin", "both"])
def test_official_stints_repair_only_affected_fields_without_possession_or_alternate(
    tmp_path, damage
):
    from nbatools.operations.daily_evidence import _case

    run, docs, players, _, _, _, _ = specimen(tmp_path / "lineup", gap=False)
    _official(docs)
    docs.pop("boxscoreadvancedv3")
    docs["identity"]["kind"] = "lineup"
    expected = pd.DataFrame(players)
    if damage in {"minute", "both"}:
        players[0]["MIN"] -= 16 / 60
    if damage in {"margin", "both"}:
        players[2]["PLUS_MINUS"] -= 3
    result = run()
    _case(result.binding["games"][GAME], None)
    pd.testing.assert_frame_equal(
        result.players.sort_values("PLAYER_ID").reset_index(drop=True),
        expected.sort_values("PLAYER_ID").reset_index(drop=True),
        check_dtype=False,
        check_like=True,
    )
    assert len(result.ledger["changes"]) == (2 if damage == "both" else 1)
    assert result.binding["games"][GAME]["provenance"]["possession_basis"] == "unchanged"


def test_excess_playing_time_needs_the_exact_stint_both_margins_and_season(tmp_path):
    from tools.daily_lines import Review

    run, docs, players, *_ = specimen(tmp_path / "balanced", gap=False)
    _official(docs)
    docs.pop("boxscoreadvancedv3")
    docs["identity"]["kind"] = "lineup"
    rotation = docs["gamerotation"]["resultSets"][0]
    rotation["headers"].append("PT_DIFF")
    for row in rotation["rowSet"]:
        row.append(0 if row[2] == 11 else 2)
    review = Review()
    for who, sign in [(1, 1), (5, -1)]:
        row = players[who]
        pid = row["PLAYER_ID"]
        for field, n in [("MIN", 12), ("PLUS_MINUS", 2)]:
            target = row[field]
            review.totals[pid, field] = target
            row[field] += sign * n
            review.disputed[GAME, 1, pid, field] = dict(
                box=target, log=row[field], season=target, basis="player_season_totals"
            )
    with pytest.raises(ValueError, match="Unsupported minute revision"):
        run()
    result = run(review=review)
    assert result.players.set_index("PLAYER_ID").loc[[12, 16], "MIN"].tolist() == [48, 12]
    assert result.binding["games"][GAME]["provenance"]["stint_evidence"] == [
        dict(
            team_id=1, player_id=16, overcredited=12, start_tick=7200, end_tick=14400, plus_minus=2
        )
    ]
    assert (
        run(dict(recovery=result.binding), review=review).binding["games"][GAME]["state"]
        == "settled"
    )
    rotation["rowSet"][-1][-1] = 1
    with pytest.raises(ValueError, match="unique rotation stint"):
        run(review=review)
    rotation["rowSet"][-1][-1] = 2
    review.totals[16, "MIN"] += 1
    with pytest.raises(recovery.GameRecoveryError, match=GAME):
        run(review=review)


def test_no_replay_downgrade_from_advanced_to_count_only_evidence(tmp_path):
    run, docs, *_ = specimen(tmp_path / "full")
    for name in ("espn", "gamerotation", "boxscoreadvancedv3"):
        docs.pop(name)
    docs["identity"] = dict(revision=REV, kind="counts")
    with pytest.raises(ValueError, match="Insufficient evidence"):
        run()


def _counts(sample):
    run, docs, players, _, _, base, _ = sample
    for key in ("espn", "gamerotation", "boxscoreadvancedv3"):
        del docs[key]
    docs["identity"] = dict(revision=REV, kind="counts")
    return run, players, base


@pytest.mark.parametrize("field, delta", [("PLUS_MINUS", 1), ("MIN", 1 / 600)])
def test_disputed_exposure_needs_exact_matching_events_even_if_season_agrees(
    tmp_path, field, delta
):
    from nbatools.operations.daily_evidence import _case
    from tools.daily_lines import Review

    sample = specimen(tmp_path / "exposure", gap=False)
    run, players, _ = _counts(sample)
    sample[1]["identity"]["kind"] = "event_lineup"
    wrong = run.box["homeTeam"]["players"]
    wrong[0]["statistics"].update(minutes="37:00", plusMinusPoints=1)
    wrong[5]["statistics"].update(minutes="11:00", plusMinusPoints=1)
    review = Review(event_lineups={GAME})
    with pytest.raises(ValueError, match="Starting lineup"):
        run(review=review)
    # Supply on-court actors for each period without using a rotation or a box
    # clock to fill a gap. No scoring or player credits change.
    actions = sample[1]["playbyplayv3"]["game"]["actions"]
    originals = actions.copy()
    actions.clear()
    for row in originals:
        actions.append(row)
        period = row["period"]
        if row["subType"] == "start" and period > 1:
            actors = [16 if period == 2 else 11, 12, 13, 14, 15, 21, 22, 23, 24, 25]
            for i, pid in enumerate(actors, 1):
                actions.append(
                    dict(
                        row,
                        actionType="Jump Ball",
                        subType="",
                        personId=pid,
                        teamId=pid // 10,
                        clock=f"PT11M{60 - i:02d}S",
                    )
                )
    for i, row in enumerate(actions, 1):
        row.update(actionId=i, actionNumber=i)
    result = run(review=review)
    case = result.binding["games"][GAME]
    _case(case, None)
    assert case["kind"] == "event_lineup" and not result.ledger["changes"]
    players[0][field] += delta
    players[5][field] -= delta
    with pytest.raises(ValueError, match="Conflicting player"):
        run(review=review)


def test_previously_recovered_count_cannot_freeze_later_verified_clock_or_margin(tmp_path):
    from nbatools.operations.daily_evidence import _case
    from tools.daily_lines import Review

    run, players, _ = _counts(specimen(tmp_path / "old", gap=False))
    before = run()
    first = dict(recovery=before.binding)
    confirmed = run(first)
    prior = dict(recovery=confirmed.binding)
    review = Review()
    for i, n in ((0, -1), (5, 1)):
        row = players[i]
        for field in ("MIN", "PLUS_MINUS"):
            value = row[field]
            row[field] += n
            proof = dict(box=value, log=row[field], basis="player_season_totals", season=row[field])
            if field == "MIN":
                proof["original"] = value
            review.revisions[GAME, 1, row["PLAYER_ID"], field] = proof
    with pytest.raises(ValueError):
        run(prior)
    result = run(prior, review=review)
    updated = result.binding["games"][GAME]
    _case(updated, confirmed.binding["games"][GAME])
    assert updated["state"] == "superseded"
    assert updated["event_solution"] == before.binding["games"][GAME]["solution"]
    assert not result.ledger["changes"]
    assert result.players.MIN.sum() == 480
    assert result.players.set_index("PLAYER_ID").at[16, "MIN"] == 13
    again = run(dict(recovery=result.binding), review=review)
    assert again.binding["games"][GAME]["state"] == "confirmed"
    review.revisions[GAME, 1, 16, "MIN"]["original"] += 0.001
    with pytest.raises(ValueError, match="Competing"):
        run(prior, review=review)


def test_recurrent_lag_needs_new_positive_evidence_for_each_regression(tmp_path):
    from nbatools.operations.daily_evidence import _case
    from tools.daily_lines import Review

    run, players, base = _counts(specimen(tmp_path / "old", gap=False))
    players[5]["FGA"] = base[0]["FGA"] = 0
    before = run()
    players[5]["FGA"] = base[0]["FGA"] = 1
    confirmed = run(dict(recovery=before.binding))
    prior = dict(recovery=confirmed.binding)
    assert confirmed.binding["games"][GAME]["state"] == "confirmed"
    players[5]["FGA"] = base[0]["FGA"] = 0
    with pytest.raises(ValueError):
        run(prior)
    proof = dict(box=1, log=0, basis="player_season_totals", season=1)
    review = Review(disputed={(GAME, 1, 16, "FGA"): proof}, totals={(16, "FGA"): 1})
    result = run(prior, review=review)
    reopened = result.binding["games"][GAME]
    assert reopened["state"] == "reopened"
    _case(reopened, confirmed.binding["games"][GAME])
    assert result.players.FGA.sum() == 1
    assert reopened["provenance"]["reverified_fields"] == [dict(key=[GAME, 1, 16, "FGA"], **proof)]
    review.totals[16, "FGA"] = 2
    with pytest.raises(ValueError, match=GAME):
        run(prior, review=review)
    players[5]["FGM"] = 0
    with pytest.raises(ValueError, match="Unexplained"):
        run(prior, review=review)


def test_retained_proof_cannot_lose_review_scope_time_or_acquisition_lineage(tmp_path):
    from copy import deepcopy
    from datetime import timedelta

    from nbatools.operations.daily_evidence import _recovery

    run, docs, *_ = specimen(tmp_path / "proof")
    docs["identity"]["runs"] = dict.fromkeys(docs.keys() - {"identity"}, "a" * 32)
    first = run()
    prior = {"recovery": first.binding}
    docs["identity"]["runs"] = {}
    next_day = run(prior)
    pins = {f"boxscoretraditionalv3/2027/{GAME}.json": first.binding["games"][GAME]["traditional"]}

    def verify(proof, *, checked=STAMP, games=(GAME,)):
        report = dict(
            recovery=proof,
            player_rows=len(next_day.players),
            source_revision=REV,
            sources=dict(schedule=dict(checked_at=checked.isoformat())),
            player_check=dict(checked=games),
        )
        new = dict(recovery=dict(digest=recovery.fingerprint(proof), games=proof["games"]))
        _recovery(report, prior, new, pins, [])

    verify(next_day.ledger)
    with pytest.raises(ValueError, match="player verification"):
        verify(next_day.ledger, games=())
    with pytest.raises(ValueError, match="alternate revision"):
        verify(next_day.ledger, checked=STAMP - timedelta(seconds=1))
    changed = deepcopy(next_day.ledger)
    changed["policy"] = 2
    del changed["games"][GAME]["investigation_runs"]
    with pytest.raises(ValueError, match="investigation"):
        verify(changed)


def test_ephemeral_outage_does_not_charge_two_finished_investigations(tmp_path, monkeypatch):
    from nbatools.operations.daily_evidence import validate_investigations
    from tools.daily_handoff import _cache_files
    from tools.readiness_refresh import SourceCache

    sources = recovery.sources
    ids = [str(int(GAME) + i).zfill(10) for i in range(3)]
    calls = []

    def body(name, gid):
        return json.dumps(dict(boxScoreSummary=dict(gameId=gid, period=4), source=name)).encode()

    def get(repo, revision, path, limit, daily):
        name, _, key = path.split("/")[-3:]
        calls.append((name, key[:-5]))
        return body(name, key[:-5])

    def directory(revision, name, daily):
        return {
            gid + ".json": dict(
                type="blob", size=len(body(name, gid)), sha=sources.git_blob(body(name, gid))
            )
            for gid in ids
        }

    monkeypatch.setattr(sources, "_blob", get)
    monkeypatch.setattr(sources, "daily_directory", directory)

    def slot(rev, root):
        cache = SourceCache(root / "cache", daily=DailyTransport())
        return sources.Acquisition(rev, cache.daily, cache=cache)

    morning = slot(REV, tmp_path)
    for gid in ids[:2]:
        morning.acquire(tmp_path / "am" / gid, gid, DAY, {}, None, "counts")
    with pytest.raises(ValueError, match="budget"):
        morning.acquire(tmp_path / "am" / ids[2], ids[2], DAY, {}, None, "counts")
    # The disposable runner gets only the exact handoff inventory.
    restore = tmp_path / "separate"
    for member, data in _cache_files(tmp_path, None):
        _check_member(member)
        path = restore / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.read_bytes())
    # A new head may contain the exact same bytes. Only the third game is new work.
    revision = "b" * 40
    afternoon = slot(revision, restore)
    cases = {}
    for gid in ids:
        folder = tmp_path / "pm" / gid
        afternoon.acquire(folder, gid, DAY, {}, None, "counts")
        doc, pins = sources.load(folder, revision, STAMP)
        cases[gid] = dict(
            sources=pins,
            investigation_runs=doc["identity"]["runs"],
            summary_facts=sources.summary_facts(doc["boxscoresummaryv3"]),
        )
    assert len(calls) == len(set(calls)) == 6
    assert afternoon.investigations == {ids[-1]}
    validate_investigations(cases, {}, revision, None)
    active = dict(observation=dict(source_revision=revision, recovery=dict(games=cases)))
    saved = dict(_cache_files(restore, active))
    assert list(saved) == ["cache/ledger.json"]
    assert not json.loads(saved["cache/ledger.json"])["investigations"]
    cases[ids[-1]]["investigation_runs"] = cases[ids[0]]["investigation_runs"]
    with pytest.raises(ValueError, match="budget"):
        validate_investigations(cases, {}, revision, None)


def test_unaccepted_alternate_can_be_revised_without_restarting_verified_reads(
    tmp_path, monkeypatch
):
    from tools.readiness_refresh import SourceCache

    sample = specimen(tmp_path / "game")
    sources = recovery.sources
    documents = sample[1]
    commit = dict(
        sha="a" * 40, commit=dict(tree=dict(sha="d" * 40), committer=dict(date=STAMP.isoformat()))
    )
    calls = []

    def get(url, limit, daily, **kwargs):
        calls.append("locator" if kwargs.get("locator") else "revision")
        return b"index" if kwargs.get("locator") else [commit]

    def fetch(repo, ref, path, limit, daily):
        label = "espn" if repo == sources.ESPN else path.split("/")[-3]
        calls.append(label)
        return json.dumps(documents[label]).encode()

    def directory(revision, name, daily):
        raw = json.dumps(documents[name]).encode()
        return {GAME + ".json": dict(type="blob", size=len(raw), sha=sources.git_blob(raw))}

    monkeypatch.setattr(sources, "locate", lambda *a: EVENT)
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources, "_blob", fetch)
    monkeypatch.setattr(sources, "daily_directory", directory)

    def slot(label):
        cache = SourceCache(tmp_path / "cache", daily=DailyTransport())
        stage = sources.Acquisition(REV, cache.daily, cache=cache)
        folder = tmp_path / label / GAME
        stage.acquire(folder, GAME, DAY, sample[0].box, None, "clock")
        return stage, sources.load(folder, REV, STAMP)[0]["identity"]

    old, original = slot("first")
    calls.clear()
    assert slot("interrupted")[1] == original and not calls
    old.dispute_alternate(GAME)
    assert slot("still_missing")[1] == original and calls == ["revision"]
    commit["sha"] = "b" * 40
    assert slot("unchanged")[1] == original
    documents["espn"]["corrected"] = True
    commit["sha"] = "c" * 40
    new, revised = slot("revised")
    assert calls == ["revision", "revision", "espn", "revision", "espn"]
    assert new.investigations == {GAME} and revised["espn_source"]["revision"] == "c" * 40
    assert revised["runs"]["espn"] != original["runs"]["espn"]
    assert all(revised["runs"][name] == original["runs"][name] for name in sources.NBA)
    damaged = new.cache.data["investigations"][GAME]["espn"]
    damaged["revision"] = "d" * 40
    new.cache.save()
    with pytest.raises(ValueError, match="Alternate revision changed"):
        slot("wrong_pin")


def test_missing_source_after_a_private_recovery_needs_the_same_complete_proof(
    tmp_path, monkeypatch
):
    from nbatools.operations.daily_evidence import validate_investigations
    from tools.readiness_refresh import SourceCache

    sample = specimen(tmp_path / "fixture", gap=False)
    run, players, _ = _counts(sample)
    run()
    sources = recovery.sources
    raw = {name: json.dumps(sample[1][name]).encode() for name in sources.COUNTS}
    later = "a" * 40

    def fetch(repo, rev, path, limit, daily):
        assert rev == REV
        return raw[path.split("/")[-3]]

    monkeypatch.setattr(sources, "_blob", fetch)
    monkeypatch.setattr(sources, "daily_directory", lambda *a: {})

    def slot(revision, folder, *, diagnostics=False):
        cache = SourceCache(tmp_path / "cache", daily=DailyTransport())
        stage = sources.Acquisition(revision, cache.daily, cache=cache)
        stage.acquire(tmp_path / folder / GAME, GAME, DAY, run.box, None, "counts")
        result = recovery.Recovery(
            pd.DataFrame(sample[-1]),
            pd.DataFrame(players),
            run.inputs.__getitem__,
            {},
            tmp_path / folder,
            revision,
            STAMP,
            [GAME],
            diagnostics=diagnostics,
        )
        return stage, result.binding["games"]

    stage, first = slot(REV, "morning")
    with pytest.raises(ValueError, match="Missing verified earlier investigation"):
        slot(later, "incomplete")
    stage.retain_verified(first)
    retry, cases = slot(later, "retry")
    assert not retry.investigations
    case = cases[GAME]
    assert case["original_revisions"] == dict.fromkeys(sources.COUNTS, REV)
    assert case["solution"] == first[GAME]["solution"]
    for field in ("traditional", "solution", "inputs"):
        altered = dict(case, **{field: "b" * 64})
        with pytest.raises(ValueError, match="earlier investigation"):
            validate_investigations({GAME: altered}, {}, later, None)
    with pytest.raises(ValueError, match="original revision"):
        validate_investigations({GAME: dict(case, attempt_proofs={})}, {}, later, None)
    # A changed input on the next attempt fails even with the same player lines.
    players[0]["MIN"] -= 0.1 / 60
    players[5]["MIN"] += 0.1 / 60
    with pytest.raises(ValueError, match="earlier investigation"):
        slot(later, "changed")
    with pytest.raises(recovery.GameRecoveryError, match=GAME + "[.] A source revision"):
        slot(later, "identified", diagnostics=True)


def test_retained_evidence_absent_versus_changed(tmp_path, monkeypatch):
    sources = recovery.sources
    original = tmp_path / "capture"
    run, *_ = specimen(original)
    # Build a real deterministic identity and pin every retained member.
    case = run().binding["games"][GAME]
    folder = original / GAME
    target = original / "recovery" / GAME
    target.parent.mkdir()
    folder.rename(target)
    raw = {path.stem: path.read_bytes() for path in target.iterdir()}
    report = dict(source_revision=REV, recovery=dict(games={GAME: case}))
    revision = "b" * 40
    monkeypatch.setattr(sources, "daily_directory", lambda *args: {})
    calls = []

    def get(repo, rev, path, limit, daily):
        calls.append((repo, rev, path))
        name = "espn" if repo == sources.ESPN else path.split("/")[-3]
        return raw[name]

    monkeypatch.setattr(sources, "_blob", get)
    stage = sources.Acquisition(revision, DailyTransport(), target.parent, prior_revision=REV)
    stage.acquire(tmp_path / "restored" / GAME, GAME, DAY, run.box, case, "clock")
    doc, pins = sources.load(tmp_path / "restored" / GAME, revision, STAMP)
    assert not calls and not stage.investigations
    assert doc["identity"]["original_revisions"] == dict.fromkeys(sources.NBA, REV)
    assert all(pins[n] == case["sources"][n] for n in (*sources.NBA, "espn"))
    for name in ("playbyplayv3", "espn"):
        (target / (name + ".json")).unlink()
    sources.restore_missing(original, report, DailyTransport())
    assert {rev for _, rev, _ in calls} == {REV, case["espn_revision"]}
    assert {f.stem: f.read_bytes() for f in target.iterdir()} == raw
    (target / "espn.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match=GAME):
        sources.restore_missing(original, report, DailyTransport())
    assert len(calls) == 2 and (target / "espn.json").read_bytes() == b"{}"
    (target / "espn.json").unlink()
    monkeypatch.setattr(sources, "_blob", lambda *args: b"{}")
    with pytest.raises(ValueError, match=GAME):
        sources.restore_missing(original, report, DailyTransport())
    assert not (target / "espn.json").exists()
