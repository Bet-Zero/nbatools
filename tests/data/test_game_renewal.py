"""Fictional score lines and dates. Only an explicitly observed high is a maximum."""

import hashlib
import json
from dataclasses import replace
from datetime import date

import pandas as pd
import pytest

from nbatools.data.game_evidence import REGULAR, Final, decode
from nbatools.pipeline.game_observations import break_dates, cup_stages, observe
from nbatools.pipeline.game_renewal import Inventory, digest, reconcile, target_from_tables
from nbatools.pipeline.official_schedule import normalize_official_schedule
from tools.readiness_refresh import git_blob

SEASON, REV = "2028-29", "a" * 40
BOS, LAL = 1610612738, 1610612747
FIRST, LAST, FUTURE = "0022800001", "0022800002", "0022800003"
PRE, EVENT, POST = date(2029, 2, 11), date(2029, 2, 16), date(2029, 2, 20)


def fixture(gid, day, *, neutral=False, home=110, away=102):
    return dict(
        gameId=gid,
        gameStatus=3,
        postponedStatus="N",
        gameStatusText="Final",
        gameDateTimeEst=f"{day}T13:00:00",
        gameDateTimeUTC=f"{day}T18:00:00Z",
        gameDateEst=str(day),
        gameCode=f"{day:%Y%m%d}/LALBOS",
        gameLabel="",
        gameSubLabel="",
        arenaName="Arena CDMX" if neutral else "TD Garden",
        arenaCity="Mexico City" if neutral else "Boston",
        homeTeam=dict(
            teamId=BOS, score=home, teamName="Celtics", teamCity="Boston", teamTricode="BOS"
        ),
        awayTeam=dict(
            teamId=LAL, score=away, teamName="Lakers", teamCity="Los Angeles", teamTricode="LAL"
        ),
        isNeutral=neutral,
    )


def event():
    return dict(fixture("0032800001", EVENT), gameLabel="All-Star Game")


def rows(g):
    for side, opp in (("homeTeam", "awayTeam"), ("awayTeam", "homeTeam")):
        points = g[side]["score"]
        margin = points - g[opp]["score"]
        yield dict(
            game_id=g["gameId"],
            game_date=g["gameDateEst"],
            season=SEASON,
            season_type=REGULAR,
            team_id=g[side]["teamId"],
            opponent_team_id=g[opp]["teamId"],
            pts=points,
            plus_minus=margin,
            wl="W" if margin > 0 else "L",
            minutes=240,
            is_home=int(side == "homeTeam" and not g["isNeutral"]),
            is_away=int(side == "awayTeam" and not g["isNeutral"]),
        )


def snapshot(*games, rev=REV):
    raw = json.dumps(
        dict(
            leagueSchedule=dict(
                seasonYear=SEASON,
                leagueId="00",
                gameDates=[dict(gameDate=g["gameDateEst"], games=[g]) for g in games],
            )
        )
    ).encode()
    calendar = normalize_official_schedule(raw, SEASON).to_csv(index=False).encode()
    stats = pd.DataFrame(
        [
            row
            for g in games
            if g["gameStatus"] == 3 and g["gameId"].startswith("002")
            for row in rows(g)
        ]
    )
    teams = stats.to_csv(index=False).encode()
    target = target_from_tables(
        SEASON, REGULAR, date.fromisoformat(stats.game_date.max()), rev, teams, calendar
    )
    return target, raw, teams, calendar


def summary(g, *, high=15, home=(20, 30, 25, 35), away=(31, 20, 29, 22)):
    def periods(totals):
        return [
            dict(period=i, periodType="REGULAR" if i < 5 else "OVERTIME", score=n)
            for i, n in enumerate(totals, 1)
        ]

    def chart(score, lead):
        return dict(
            teamId=score["teamId"],
            statistics=dict(points=float(score["score"]), biggestLead=float(lead)),
        )

    return dict(
        boxScoreSummary=dict(
            gameId=g["gameId"],
            gameEt=g["gameDateEst"] + "T13:00:00",
            gameCode=g["gameCode"],
            gameStatus=3,
            gameStatusText="Final" if len(home) == 4 else "Final/OT",
            gameClock="PT00M00.00S",
            period=len(home),
            isNeutral=g["isNeutral"],
            gameLabel=g["gameLabel"],
            gameSubLabel=g["gameSubLabel"],
            homeTeamId=BOS,
            awayTeamId=LAL,
            arena=dict(
                arenaId=1000121 if g["isNeutral"] else 17,
                arenaName=g["arenaName"],
                arenaCity=g["arenaCity"],
            ),
            homeTeam=dict(g["homeTeam"], periods=periods(home)),
            awayTeam=dict(g["awayTeam"], periods=periods(away)),
            postgameCharts=dict(
                homeTeam=chart(g["homeTeam"], 12), awayTeam=chart(g["awayTeam"], high)
            ),
        )
    )


def body(box):
    return json.dumps(box).encode()


def tree(sources, revision=REV):
    nodes = {}
    content = b""
    for gid, raw in sorted(sources.items()):
        name = gid + ".json"
        nodes[name] = dict(path=name, mode="100644", type="blob", sha=git_blob(raw), size=len(raw))
        content += f"100644 {name}\0".encode() + bytes.fromhex(git_blob(raw))
    tree_id = hashlib.sha1(b"tree " + str(len(content)).encode() + b"\0" + content).hexdigest()
    return Inventory.from_entries(revision, tree_id, nodes), nodes


def build(source, blobs, *, previous=None, calls=None, skip=()):
    target, raw, *_ = source
    inventory, _ = tree(blobs, target.revision)

    def fetch(gid, box):
        if calls is not None:
            calls.append(gid)
        return blobs[gid] if gid not in skip else None

    return reconcile(target, schedule=raw, inventory=inventory, previous=previous, acquire=fetch)


def test_incremental_reconciliation_rechecks_membership_not_every_original():
    a, b = fixture(FIRST, PRE), fixture(LAST, POST, neutral=True)
    early = snapshot(a, event(), dict(b, gameStatus=1, gameStatusText=""))
    full = snapshot(a, event(), b, rev="b" * 40)
    bodies = {FIRST: body(summary(a)), LAST: body(summary(b)), FUTURE: b"not an eligible game"}
    calls = []
    first = build(early, bodies, calls=calls)
    assert first.through == PRE and first.boundary is None and calls == [FIRST]
    assert set(first.games) == {FIRST} and first.games[FIRST].observation.leads == (12, 15)
    assert first.games[FIRST].observation.quarters == (-11, -1, -5)
    second = build(full, bodies, previous=first, calls=calls)
    assert second.boundary == (PRE, EVENT, POST) and calls == [FIRST, LAST]
    assert second.games[LAST].arena == "Mexico City Arena" and second.games[LAST].final.neutral
    repeated = build(full, bodies, previous=second, calls=calls)
    assert repeated.encode() == second.encode() and calls == [FIRST, LAST]
    assert decode(second.encode()) == second
    # A source disappears. A known negative or the original pack must never fill it.
    with pytest.raises(ValueError, match="immutable revision"):
        build(full, {FIRST: bodies[FIRST]}, previous=second)
    gone = snapshot(a, event(), b, rev="c" * 40)
    withdrawn = build(gone, {FIRST: bodies[FIRST]}, previous=second, calls=calls)
    assert withdrawn.missing("leads") == [LAST] and withdrawn.missing("arena") == []
    pending = build(full, bodies, previous=withdrawn, skip=[LAST])
    assert pending.games[LAST].observation.status == "pending"
    restored = build(full, bodies, previous=pending, calls=calls)
    assert restored == second and calls == [FIRST, LAST, LAST]
    rolled = build(early, bodies, previous=restored, calls=calls)
    assert rolled == first and calls == [FIRST, LAST, LAST]


def test_same_final_revised_high_and_changed_final_without_revised_summary():
    a = fixture(FIRST, PRE)
    old = snapshot(a)
    active = build(old, {FIRST: body(summary(a))})
    calls = []
    new = snapshot(a, rev="c" * 40)
    boxes = {FIRST: body(summary(a, high=19))}
    pending = build(new, boxes, previous=active, skip=[FIRST])
    assert pending.games[FIRST].observation.leads is None
    corrected = build(new, boxes, previous=pending, calls=calls)
    assert corrected.games[FIRST].observation.leads == (12, 19)
    edit = fixture(FIRST, PRE, home=111)
    final = snapshot(edit, rev="d" * 40)
    stale = build(final, boxes, previous=corrected, calls=calls)
    assert stale.games[FIRST].observation.status == "rejected" and calls == [FIRST, FIRST]
    revised = build(
        snapshot(edit, rev="e" * 40),
        {FIRST: body(summary(edit, home=(21, 30, 25, 35)))},
        previous=stale,
    )
    assert revised.games[FIRST].observation.quarters == (-10, 0, -4)
    assert revised.games[FIRST].observation.leads == (12, 15)
    assert active.games[FIRST].observation.quarters == (-11, -1, -5)
    # A later revision can invalidate a known venue without invalidating scores.
    moved = summary(edit, home=(21, 30, 25, 35))
    moved["boxScoreSummary"]["arena"]["arenaCity"] = "Seattle"
    conflict = build(snapshot(edit, rev="f" * 40), {FIRST: body(moved)}, previous=revised)
    assert conflict.games[FIRST].arena is None and conflict.coverage()["quarters"] == 1


@pytest.mark.parametrize(
    "mutation",
    [
        lambda b: b.update(gameStatus=2),
        lambda b: b.update(gameId=FUTURE),
        lambda b: b.update(gameClock="PT01M00.00S"),
        lambda b: b.update(gameEt="2029-02-14"),
        lambda b: b.update(awayTeamId=BOS),
        lambda b: b.update(isNeutral=True),
        lambda b: b.update(period=5, gameStatusText="Final/OT"),
        lambda b: b["homeTeam"]["periods"].pop(1),
        lambda b: b["awayTeam"]["periods"][0].update(period=2),
        lambda b: b["homeTeam"]["periods"][0].update(score=30),
        lambda b: b["awayTeam"]["periods"][2].update(score=True),
        lambda b: b["homeTeam"]["periods"][3].update(periodType="OVERTIME"),
    ],
)
def test_bad_summary_cannot_establish_either_score_column(mutation):
    a = fixture(FIRST, PRE)
    final = Final(home=BOS, away=LAL, day=PRE, points=(110, 102), periods=4, neutral=False)
    box = summary(a)
    mutation(box["boxScoreSummary"])
    raw = body(box)
    observation = observe(raw, FIRST, final, git_blob(raw))
    assert observation.status == "rejected" and observation.leads is observation.quarters is None


@pytest.mark.parametrize("high", [0, 10, 112, -1, 1.5, True, None])
def test_missing_or_impossible_lead_preserves_verified_quarters(high):
    a = fixture(FIRST, PRE)
    final = Final(home=BOS, away=LAL, day=PRE, points=(110, 102), periods=4, neutral=False)
    box = summary(a)
    box["boxScoreSummary"]["postgameCharts"]["awayTeam"]["statistics"]["biggestLead"] = high
    raw = body(box)
    observation = observe(raw, FIRST, final, git_blob(raw))
    assert observation.status == "partial" and observation.quarters == (-11, -1, -5)
    assert observation.leads is None


def test_zero_is_real_with_consistent_source_and_ot_requires_a_tie():
    a = fixture(FIRST, PRE)
    final = Final(home=BOS, away=LAL, day=PRE, points=(110, 102), periods=5, neutral=False)
    raw = body(summary(a, home=(25, 25, 25, 25, 10), away=(25, 25, 25, 25, 2), high=0))
    assert observe(raw, FIRST, final, git_blob(raw)).leads == (12, 0)
    untied = body(summary(a, home=(25, 25, 25, 26, 9), away=(25, 25, 25, 25, 2)))
    assert observe(untied, FIRST, final, git_blob(untied)).status == "rejected"


def test_schedule_binding_event_cancellation_and_changed_format():
    a, b = fixture(FIRST, PRE), fixture(LAST, POST)
    target, raw, teams, schedule = snapshot(a, b, event())
    assert break_dates([event()], target.finals, SEASON) == (PRE, EVENT, POST)
    for events in (
        [],
        [dict(event(), gameStatus=1)],
        [dict(event(), gameStatusText="Cancelled")],
        [dict(event(), gameDateEst=str(POST))],
        [event(), dict(event(), gameId="0032800003", gameLabel="All-Star Championship")],
    ):
        assert break_dates(events, target.finals, SEASON) is None
    changed = dict(
        event(), gameDateEst="2029-02-18", gameId="0032800004", gameLabel="All-Star Championship"
    )
    assert break_dates([changed], target.finals, SEASON) == (PRE, date(2029, 2, 18), POST)
    with pytest.raises(ValueError, match="original"):
        reconcile(target, schedule=raw + b" ")
    with pytest.raises(ValueError, match="cutoff"):
        target_from_tables(SEASON, REGULAR, PRE, REV, teams, schedule)
    with pytest.raises(ValueError, match="revision"):
        reconcile(target, schedule=raw, inventory=tree({}, "f" * 40)[0])
    with pytest.raises(ValueError, match="scope"):
        target_from_tables("2029-30", REGULAR, POST, REV, teams, schedule)
    with pytest.raises(ValueError, match="competition"):
        reconcile(
            replace(target, kind="Playoffs"),
            schedule=None,
            previous=reconcile(target, schedule=raw),
        )


def test_complete_tagged_cup_program_only_includes_requested_finals():
    labels = [
        f"{side} {label}"
        for side in ("East", "West")
        for label in ["Group A", "Group B", "Group C"] * 10 + ["Quarterfinal"] * 2 + ["Semifinal"]
    ]
    games = [
        dict(gameId=f"00228{i:05d}", gameLabel="Sponsor NBA Cup", gameSubLabel=label)
        for i, label in enumerate(labels, 1)
    ]
    games += [
        dict(gameId=FUTURE[:-2] + "87", gameLabel="", gameSubLabel=""),
        dict(gameId="0062800001", gameLabel="Sponsor NBA Cup", gameSubLabel="Championship"),
    ]
    active = {FIRST, "0022800032", "0022800033", "0022800087"}
    assert cup_stages(games, active) == {
        FIRST: "group",
        "0022800032": "quarterfinal",
        "0022800033": "semifinal",
        "0022800087": "non_cup",
    }
    assert not cup_stages(games[1:], active)
    assert not cup_stages(games + games[:1], active)
    games[0]["gameSubLabel"] = "Play-In"
    assert not cup_stages(games, active)


def test_conflicting_or_partial_metadata_and_cache_never_become_a_valid_source():
    a = fixture(FIRST, PRE)
    source = snapshot(a)
    t, raw, *_ = source
    inv, entries = tree({FIRST: body(summary(a)), LAST: b"{}"})
    with pytest.raises(ValueError, match="directory"):
        Inventory.from_entries(REV, inv.tree, {FIRST + ".json": entries[FIRST + ".json"]})
    with pytest.raises(ValueError, match="blob"):
        reconcile(t, schedule=raw, inventory=inv, acquire=lambda *_: b"corrupt")
    ok = build(source, {FIRST: body(summary(a))})
    held = reconcile(t, previous=ok, schedule=raw)
    assert held.missing("leads") == [FIRST] and held.coverage()["arena"] == 1
    assert build(source, {FIRST: body(summary(a))}, previous=held) == ok
    raw = ok.encode()
    assert digest(decode(raw).encode()) == digest(raw)
    with pytest.raises(ValueError):
        decode(raw.replace(b'"leads":[12,15]', b'"leads":[0,0]'))


def test_highs_must_be_possible_in_the_same_game():
    g = fixture(FIRST, PRE)
    # Only the first quarter permits either 35-point high. A 70-point
    # swing within that quarter is impossible for both teams.
    box = summary(g, home=(40, 20, 20, 30), away=(40, 20, 20, 22), high=35)
    chart = box["boxScoreSummary"]["postgameCharts"]["homeTeam"]["statistics"]
    chart["biggestLead"] = 35
    partial = build(snapshot(g), {FIRST: body(box)}).games[FIRST].observation
    assert partial.status == "partial" and partial.quarters == (0, 0, 0)
    chart["biggestLead"] = 25
    assert build(snapshot(g), {FIRST: body(box)}).coverage()["leads"] == 1


def test_venue_alias_needs_verified_city_and_compatible_identity():
    for name, city, arena_id, expected in [
        ("TD Garden", "Boston", 17, "TD Garden"),
        ("TD Garden", "Cambridge", 17, None),
        ("TD Garden", "Boston", 18, None),
        ("Staples Center", "Los Angeles", 1000069, "Crypto.com Arena"),
        ("The Forum", "Los Angeles", 1000069, None),
        ("Unreviewed Arena", "Los Angeles", 1000069, None),
    ]:
        g = dict(fixture(FIRST, PRE), arenaName=name, arenaCity=city)
        box = summary(g)
        box["boxScoreSummary"]["arena"]["arenaId"] = arena_id
        one = build(snapshot(g), {FIRST: body(box)})
        assert one.games[FIRST].arena == expected
        assert one.coverage()["leads"] == 1


def test_provenance_conflicts_and_invalid_scope_are_not_restorable():
    g = fixture(FIRST, PRE)
    one = build(snapshot(g), {FIRST: body(summary(g))})
    for field, value in [
        ("status", "missing"),
        ("blob", None),
        ("quarters", None),
        ("sha256", None),
    ]:
        data = json.loads(one.encode())
        data["games"][FIRST]["observation"][field] = value
        with pytest.raises(ValueError, match="provenance"):
            decode(body(data))
    with pytest.raises(ValueError, match="season|competition|cutoff"):
        decode(one.encode().replace(b'"2028-29"', b'"2028-30"'))


def test_bootstrap_requires_whole_day_and_unchanged_source_pins(monkeypatch):
    from nbatools.pipeline import game_renewal
    from tools.compile_game_reference import pack

    first, second = fixture(FIRST, PRE), fixture(LAST, POST)
    target, raw, *_ = snapshot(first, second)
    baseline, _ = tree({FIRST: body(summary(first))})
    days = {
        f.day.isoformat(): pack([f.key(gid)], {}, {gid: {BOS: 12, LAL: 18}}, {gid: [-11, -1, -5]})
        for gid, f in target.finals.items()
    }
    ref = {"games": {SEASON: {REGULAR: {"days": days}}}}
    monkeypatch.setattr(game_renewal, "reference", lambda: ref)
    monkeypatch.setattr(game_renewal, "SEED_SCOPE", target.scope)
    monkeypatch.setattr(game_renewal, "SEED_TREE", baseline.tree)
    old = reconcile(target, schedule=raw, inventory=baseline, baseline=baseline)
    assert old.coverage()["leads"] == 2
    assert old.games[FIRST].observation.leads == (12, 18)
    # The second source was absent on the audited date. A later inventory
    # lacking it cannot reassert its coverage. The first changed in place.
    later = snapshot(first, second, rev="7" * 40)
    changed = {FIRST: body(summary(first, high=16))}
    new = build(later, changed, previous=old)
    assert new.games[FIRST].observation.leads == (12, 16)
    assert new.missing("leads") == [LAST]
    # Do not keep the prior day's positions after an official final changes.
    edited, schedule, *_ = snapshot(fixture(FIRST, PRE, home=114), second)
    test = reconcile(edited, schedule=schedule, inventory=baseline, baseline=baseline)
    assert test.missing("quarters") == [FIRST]
    assert test.games[FIRST].observation.status == "pending"


def test_empty_or_oversized_sources_never_consume_an_acquisition():
    from nbatools.pipeline.game_renewal import MAX_BOX_BYTES

    calls = []
    value = build(
        snapshot(fixture(FIRST, PRE), fixture(LAST, POST)),
        {FIRST: b"", LAST: b"x" * (1 + MAX_BOX_BYTES)},
        calls=calls,
    )
    assert not calls and {g.observation.status for g in value.games.values()} == {"invalid"}
    assert value.coverage() == dict(leads=0, quarters=0, arena=2, cup_stage=0)
