"""Compare derived context to original score chronology, role and roster rows."""

import csv
from itertools import groupby
from operator import itemgetter

import pytest

from nbatools.engine import EvidenceUnavailable, PlayerGameRequest, execute

pytestmark = pytest.mark.needs_data
MIA, CHI, LAL = 1610612748, 1610612741, 1610612747


def ask(**options):
    fields = dict(
        subject="team",
        season="2025-26",
        season_type="Regular Season",
        metric="pts",
        calculation="count",
    )
    return execute(PlayerGameRequest(**(fields | options)))


def records(root, folder, season, kind="regular_season"):
    suffix = season if folder == "rosters" else season + "_" + kind
    if season == "2026-27":
        root = root / "qualified_slices" / (season + "_" + kind)
    with (root / "raw" / folder / (suffix + ".csv")).open() as stream:
        yield from csv.DictReader(stream)


def test_maximal_runs_and_ranked_nonoverlap(restored_data):
    games = sorted(
        [
            r
            for r in records(restored_data, "team_game_stats", "2012-13")
            if r["team_abbr"] == "MIA"
        ],
        key=itemgetter("game_date", "game_id"),
    )
    runs = [list(run) for flag, run in groupby(games, key=itemgetter("wl")) if flag == "W"]
    options = dict(season="2012-13", team_ids=[MIA], steps=[{"wl": "W"}])
    result = ask(**options, sequence="runs")
    assert [r.game_ids for r in result.rows] == [
        tuple(g["game_id"] for g in run[::-1]) for run in runs[::-1]
    ]
    longest = ask(**options, sequence="longest").rows[0]
    assert (
        longest.value == 27
        and str(longest.sample.start_date) == "2013-02-03"
        and str(longest.sample.end_date) == "2013-03-25"
    )
    assert ask(**options, sequence="current").rows[0].value == len(runs[-1]) == 8
    assert ask(**options, sequence="run_count", minimum=3).rows[0].value == sum(
        len(r) >= 3 for r in runs
    )
    windows = [run[i : i + 3] for run in runs for i in range(len(run) - 2)]
    windows.sort(key=lambda w: (sum(int(g["pts"]) for g in w), w[-1]["game_date"]), reverse=True)
    occupied = set()
    expected = []
    for window in windows:
        ids = tuple(g["game_id"] for g in reversed(window))
        if occupied.isdisjoint(ids):
            occupied.update(ids)
            expected.append(ids)
    actual = ask(
        **options, sequence="rolling", width=3, rank="desc", calculation="total", overlap=False
    )
    assert [r.game_ids for r in actual.rows] == expected


def test_playoff_series_and_situations(restored_data):
    options = dict(season="1996-97", season_type="Playoffs", team_ids=[CHI])
    games = [
        r
        for r in records(restored_data, "team_game_stats", "1996-97", "playoffs")
        if r["team_abbr"] == "CHI"
    ]
    games.sort(key=itemgetter("game_date", "game_id"))
    closeouts = []
    for i, (_, series) in enumerate(groupby(games, key=itemgetter("opponent_team_id"))):
        wins = 0
        for g in series:
            if wins == (2 if i == 0 else 3):
                closeouts.append(g["game_id"])
            wins += g["wl"] == "W"
        assert wins == (3 if i == 0 else 4)
    assert ask(**options, steps=[{"field": "situation", "value": "closeout"}]).rows[
        0
    ].game_ids == tuple(reversed(closeouts))
    assert ask(**options, calculation="series_wins").rows[0].value == 4
    assert ask(**options, steps=[{"field": "round", "value": "Finals"}]).rows[0].value == 6
    for calc, value in [("titles", 2), ("series_count", 8), ("appearances", 2), ("drought", 1)]:
        assert ask(**options, end_season="1998-99", calculation=calc).rows[0].value == value
    recent = ask(season="2025-26", season_type="Playoffs", calculation="titles", rank="desc")
    assert sum(r.value for r in recent.rows) == 1
    deciding = ask(
        season="2025-26",
        season_type="Playoffs",
        steps=[{"field": "situation", "value": "deciding"}],
    )
    assert {g for r in deciding.rows for g in r.game_ids} == {
        g["game_id"]
        for g in records(restored_data, "games", "2025-26", "playoffs")
        if g["game_id"].endswith("7")
    }


def test_verified_reserves_and_grains(restored_data):
    roles = {
        (r["game_id"].zfill(10), r["team_id"], r["player_id"]): int(r["starter_flag"])
        for r in records(restored_data, "player_game_starter_roles", "2025-26")
        if r["role_source_trusted"] == "1"
    }
    assert sum(roles.values()) == 12300
    rows = [
        r
        for r in records(restored_data, "player_game_stats", "2025-26")
        if r["team_abbr"] == "BOS"
        and int(r["pts"]) >= 20
        and not roles[(r["game_id"], r["team_id"], r["player_id"])]
    ]
    result = ask(
        subject="player",
        team_ids=[1610612738],
        steps=[{"field": "role", "value": "bench"}, {"stat": "pts", "min_value": 20}],
        calculation="total",
        group_by="team",
    )
    s = result.matched
    assert (s.performances, s.players, s.games, s.wins, s.losses, s.total) == (
        26,
        7,
        24,
        20,
        4,
        652,
    )
    assert sorted(r["game_id"] for r in rows) == sorted(result.rows[0].game_ids)
    with pytest.raises(EvidenceUnavailable):
        ask(subject="player", season="1996-97", steps=[{"field": "role", "value": "bench"}])


@pytest.mark.parametrize("season", ["1996-97", "2025-26", "2026-27"])
def test_pregame_quality_and_rest(restored_data, season):
    games = sorted(
        records(restored_data, "team_game_stats", season), key=itemgetter("game_date", "game_id")
    )
    prior = {}
    rest = set()
    from datetime import date

    for r in games:
        team = r["team_id"]
        day = date.fromisoformat(r["game_date"])
        if team == str(LAL):
            if team in prior and (day - prior[team]).days == 1:
                rest.add(r["game_id"])
        prior[team] = day
    # Evaluate from complete earlier dates to avoid any dependence on CSV side order.
    quality = {
        r["game_id"]
        for r in games
        if r["team_id"] == str(LAL)
        and (
            past := [
                p
                for p in games
                if p["team_id"] == r["opponent_team_id"] and p["game_date"] < r["game_date"]
            ]
        )
        and sum(p["wl"] == "W" for p in past) * 2 >= len(past)
    }
    for condition, expected in [
        ({"stat": "rest", "max_value": 0}, rest),
        ({"stat": "pregame_pct", "owner": "opponent", "min_value": 0.5}, quality),
    ]:
        result = ask(season=season, team_ids=[LAL], steps=[condition])
        assert set(result.rows[0].game_ids) == expected
    if season == "2026-27" and restored_data.name.startswith("qualified-current-core"):
        with pytest.raises(EvidenceUnavailable):
            ask(season=season, steps=[{"stat": "standing_pct", "min_value": 0.5}])
        return
    standings = {
        r["team_id"]
        for r in records(restored_data, "standings_snapshots", season)
        if int(r["wins"]) >= int(r["losses"])
    }
    result = ask(
        season=season,
        team_ids=[LAL],
        steps=[{"stat": "standing_pct", "owner": "opponent", "min_value": 0.5}],
    )
    assert set(result.rows[0].game_ids) == {
        r["game_id"]
        for r in games
        if r["team_id"] == str(LAL) and r["opponent_team_id"] in standings
    }
    assert any("standings" in n for n in result.notes)


def test_presence_split_and_broadcast(restored_data):
    split = ask(team_ids=[LAL], calculation="record", split_by_player=1628467)
    assert [(r.group["presence"], r.sample.wins, r.sample.losses) for r in split.rows] == [
        ("with", 20, 23),
        ("without", 33, 6),
    ]
    tv = ask(
        season="2026-27",
        steps=[{"field": "national_tv", "value": "yes"}],
        calculation="distinct_games",
        group_by="all",
    )
    final = {r["game_id"].zfill(10) for r in records(restored_data, "games", "2026-27")}
    networks = {
        r["game_id"].zfill(10)
        for r in records(restored_data, "schedule", "2026-27")
        if r["national_tv"].strip()
    }
    assert set(tv.rows[0].game_ids) == final & networks
    assert tv.rows[0].value == len(final & networks)
    other = ask(
        season="2026-27",
        steps=[{"field": "national_tv", "side": "opponent", "value": "yes"}],
        calculation="games",
        group_by="all",
    )
    assert other.rows[0].game_ids == tv.rows[0].game_ids
    assert all(g.stats["opp_national_tv"] == "yes" for g in other.rows[0].value)


@pytest.mark.parametrize(
    "season,person,minimum",
    [
        ("1996-97", 893, 20),
        ("2025-26", 203999, 20),
        ("2026-27", 1641705, 20),
        ("2026-27", 1641705, 0),
    ],
)
def test_filtered_advanced_inputs(restored_data, season, person, minimum):
    # These players have strictly positive box clocks without overrides.
    players = [
        r
        for r in records(restored_data, "player_game_stats", season)
        if int(r["player_id"]) == person and int(r["pts"]) >= minimum
    ]
    assert players and all(float(p["minutes"]) > 0 for p in players)
    ids = {p["game_id"] for p in players}
    team = {
        (r["game_id"], r["team_id"]): r for r in records(restored_data, "team_game_stats", season)
    }
    home = [team[p["game_id"], p["team_id"]] for p in players]
    opposition = [team[p["game_id"], p["opponent_team_id"]] for p in players]

    def total(boxes, name):
        return sum(float(r[name]) for r in boxes)

    def actions(boxes):
        return total(boxes, "fga") + 0.44 * total(boxes, "fta") + total(boxes, "tov")

    folder = restored_data
    if season == "2026-27":
        folder = folder / "qualified_slices/2026-27_regular_season"
    clock = folder / "raw/team_game_advanced" / f"{season}_regular_season.csv"
    team_minutes = total(home, "minutes")
    if clock.is_file():
        with clock.open() as inputs:
            elapsed = {r["game_id"]: float(r["minutes"]) for r in csv.DictReader(inputs)}
        team_minutes = 5 * sum(elapsed[gid] for gid in ids)
    minute_ratio = 5 * total(players, "minutes") / team_minutes
    sample = dict(
        season=season,
        subject="player",
        player_ids=[person],
        calculation="rate",
        steps=[{"stat": "pts", "min_value": minimum}] if minimum else [],
    )
    pairs = {
        "ast_pct": (
            total(players, "ast"),
            minute_ratio * total(home, "fgm") - total(players, "fgm"),
        ),
        "tov_pct": (total(players, "tov"), actions(players)),
        "reb_pct": (
            total(players, "reb"),
            minute_ratio * (total(home, "reb") + total(opposition, "reb")),
        ),
    }
    current = restored_data / "raw/team_game_turnovers/2026-27_regular_season.csv"
    if season == "2026-27" and not current.exists():
        with pytest.raises(EvidenceUnavailable):
            ask(**sample, metric="usg_pct")
    else:
        if season == "2026-27":
            import json

            source = restored_data / "raw/team_turnover_sources/2026-27_regular_season/base.json"
            official = json.loads(source.read_bytes())["resultSets"][0]
            bases = [
                dict(zip(official["headers"], line, strict=True)) for line in official["rowSet"]
            ]
            counts = {(r["GAME_ID"], str(r["TEAM_ID"])): r["TOV"] for r in bases}
            home = [{**r, "tov": counts[r["game_id"], r["team_id"]]} for r in home]
        pairs["usg_pct"] = (actions(players), minute_ratio * actions(home))
    for stat, (num, den) in pairs.items():
        result = ask(**sample, metric=stat)
        (row,) = result.rows
        assert result.complete and set(row.game_ids) == ids
        assert (row.sample.numerator, row.sample.denominator) == pytest.approx((num, den))
        assert row.value == pytest.approx(100 * num / den)


@pytest.mark.parametrize("season", ["1996-97", "2025-26", "2026-27"])
def test_ratings_basis(restored_data, season):
    options = dict(season=season, team_ids=[LAL], calculation="rate")
    raw = list(records(restored_data, "team_game_stats", season))
    if (
        season != "2026-27"
        and not (
            restored_data / "raw/team_game_advanced" / f"{season}_regular_season.csv"
        ).is_file()
    ):
        source = next(
            r
            for r in records(restored_data, "team_season_advanced", season)
            if int(r["team_id"]) == LAL
        )
        ids = {g["game_id"] for g in raw if int(g["team_id"]) == LAL}
        for metric in ["off_rating", "def_rating", "net_rating", "pace"]:
            result = ask(**options, metric=metric)
            assert result.complete and set(result.rows[0].game_ids) == ids
            assert result.rows[0].value == float(source[metric])
        with pytest.raises(EvidenceUnavailable):
            ask(**options, metric="pace", steps=[{"wl": "W"}])
        return
    if restored_data.name.startswith("qualified-current-core"):
        with pytest.raises(EvidenceUnavailable):
            ask(**options, metric="pace")
        return
    wins = {r["game_id"] for r in raw if int(r["team_id"]) == LAL and r["wl"] == "W"}
    points = [
        sum(
            int(r["pts"]) for r in raw if r["game_id"] in wins and (int(r["team_id"]) == LAL) == own
        )
        for own in [True, False]
    ]
    boxes = [
        r for r in records(restored_data, "team_game_advanced", season) if r["game_id"] in wins
    ]
    possessions = [
        sum(int(r["possessions"]) for r in boxes if (int(r["team_id"]) == LAL) == own)
        for own in [True, False]
    ]
    minutes = sum(float(r["minutes"]) for r in boxes) / 2
    offense, defense = [100 * p / n for p, n in zip(points, possessions)]
    for metric, expected in dict(
        off_rating=offense,
        def_rating=defense,
        net_rating=offense - defense,
        pace=24 * sum(possessions) / minutes,
    ).items():
        result = ask(**options, metric=metric, steps=[{"wl": "W"}])
        assert result.complete and set(result.rows[0].game_ids) == wins
        assert result.rows[0].value == pytest.approx(expected)


@pytest.mark.parametrize(
    "season,kind,code,family,window,subject",
    [
        ("2024-25", "regular_season", "Q1", "quarter", "1", "player"),
        ("2025-26", "regular_season", "H2", "half", "second", "player"),
        ("2025-26", "playoffs", "Q4", "quarter", "4", "team"),
        ("2025-26", "regular_season", "OT", "overtime", "ot", "team"),
    ],
)
def test_periods_reconcile_scope_and_clock(
    restored_data, season, kind, code, family, window, subject
):
    player = subject == "player"
    source = records(restored_data, subject + "_game_period_stats", season, kind)
    selected = {
        r["game_id"].zfill(10): float(r["pts"])
        for r in source
        if r["period_family"] == family
        and r["period_value"].lower() == window
        and (int(r["player_id"]) == 203999 if player else int(r["team_id"]) == 1610612743)
        and float(r["minutes"]) > 0
    }
    options = dict(
        season=season,
        season_type="Regular Season" if kind == "regular_season" else "Playoffs",
        subject=subject,
        period=code,
        calculation="total",
        team_ids=[1610612743],
        player_ids=[203999] if player else None,
    )
    result = ask(**options)
    assert selected and result.complete and set(result.rows[0].game_ids) == set(selected)
    assert sum(selected.values()) == result.rows[0].value
    focused = list(selected)[:3]
    assert ask(**options, game_ids=focused).matched.total == sum(selected[i] for i in focused)


def test_unavailable_period_and_known_empty():
    for season, kind in [("1996-97", "Regular Season"), ("2024-25", "Playoffs")]:
        with pytest.raises(EvidenceUnavailable):
            ask(season=season, season_type=kind, period="Q2")
    count = ask(season_type="Playoffs", period="OT", subject="player", player_ids=[203999])
    assert count.complete and not count.rows and count.matched.performances == 0
    with pytest.raises(EvidenceUnavailable):
        ask(season_type="Playoffs", period="OT", subject="player", player_ids=[1234567])
    # Counting a box needs no role, season rating or experience.
    assert ask(season="1996-97", metric="experience_years", team_ids=[LAL]).rows[0].value == 82


def test_credited_rebound_at_zero_period_clock(restored_data):
    row = next(
        r
        for r in records(restored_data, "player_game_period_stats", "2024-25")
        if r["game_id"].zfill(10) == "0022400143"
        and r["player_id"] == "1626168"
        and r["period_family"] == "overtime"
    )
    assert float(row["minutes"]) == 0 and float(row["reb"]) == 1
    result = ask(
        subject="player",
        season="2024-25",
        game_ids=["0022400143"],
        player_ids=[1626168],
        calculation="total",
        metric="reb",
        period="OT",
    )
    assert result.complete and result.rows[0].value == 1


def test_failed_opponent_interrupts_sequence(restored_data):
    raw = sorted(
        (
            r
            for r in records(restored_data, "team_game_stats", "2012-13")
            if int(r["team_id"]) == MIA
        ),
        key=itemgetter("game_date", "game_id"),
    )
    opponents = {int(r["opponent_team_id"]) for r in raw[:4]}
    flags = [int(r["opponent_team_id"]) in opponents for r in raw]
    spans = [len(list(span)) for match, span in groupby(flags) if match]
    result = ask(
        season="2012-13", team_ids=[MIA], opponent_ids=sorted(opponents), sequence="longest"
    )
    assert result.rows[0].value == max(spans) < sum(flags)


def test_completed_series_only_across_both_sides(restored_data):
    rows = list(records(restored_data, "team_game_stats", "2024-25", "playoffs"))
    pairs = {}
    for r in rows:
        if r["game_id"].startswith("004"):
            pair = tuple(sorted((r["team_id"], r["opponent_team_id"])))
            pairs.setdefault(pair, set()).add(r["game_id"])
    assert len(pairs) == 15 and all(4 <= len(ids) <= 7 for ids in pairs.values())
    scope = dict(season="2024-25", season_type="Playoffs", group_by="all")
    assert ask(**scope, calculation="series_count").rows[0].value == len(pairs)
    rounds = ask(**(scope | {"group_by": "round"}), calculation="series_count")
    assert sorted(r.value for r in rounds.rows) == [1, 2, 4, 8]
    for calc, day in [("series_count", "2025-04-21"), ("titles", "2025-06-05")]:
        earlier = ask(**scope, calculation=calc, end_date=day)
        assert earlier.rows[0].value == 0 and earlier.matched.games > 0
    assert ask(**scope, calculation="titles", end_date="2025-06-30").complete
    assert ask(season="2024-25", end_date="2025-04-30").complete


def test_drought_includes_franchises_with_no_playoff_games(restored_data):
    seasons = ["2023-24", "2024-25"]
    eligible = {int(r["team_id"]) for r in records(restored_data, "team_game_stats", seasons[-1])}
    participants = [
        {
            int(r["team_id"])
            for r in records(restored_data, "team_game_stats", season, "playoffs")
            if r["game_id"].startswith("004")
        }
        for season in seasons
    ]
    expected = {team: sum(team not in field for field in participants) for team in eligible}
    options = dict(
        season=seasons[0], end_season=seasons[-1], season_type="Playoffs", calculation="drought"
    )
    result = ask(**options, rank="desc")
    assert result.group_count == len(eligible) == 30
    assert {r.team_id: r.value for r in result.rows} == expected
    assert result.rows[0].rank == 1 and result.rows[0].tied == 10
    sacramento = 1610612758
    (row,) = ask(**options, team_ids=[sacramento]).rows
    assert row.value == 2 and not row.game_ids
    zero = ask(**(options | {"calculation": "appearances"}), team_ids=[sacramento])
    assert zero.complete and zero.rows[0].value == 0


def test_presence_condition_resolves_its_own_pregame_basis(restored_data):
    denver = 1610612743
    games = sorted(
        [
            r
            for r in records(restored_data, "team_game_stats", "2025-26")
            if int(r["team_id"]) == denver
        ],
        key=itemgetter("game_date", "game_id"),
    )
    ids = {
        r["game_id"]
        for r in records(restored_data, "player_game_stats", "2025-26")
        if r["player_id"] == "203999"
    }
    expected = {
        g["game_id"]
        for i, g in enumerate(games)
        if i and g["game_id"] in ids and 2 * sum(r["wl"] == "W" for r in games[:i]) >= i
    }
    actual = ask(
        team_ids=[denver],
        steps=[{"player_id": 203999, "conditions": [{"stat": "pregame_pct", "min_value": 0.5}]}],
    )
    assert set(actual.rows[0].game_ids) == expected


def test_missing_position_is_unranked_and_visible(restored_data):
    import json
    from collections import Counter

    positions = {
        r["player_id"]: r["position"] for r in records(restored_data, "rosters", "2025-26")
    }
    source = restored_data / "raw/player_directory/playerindex-2027.json"
    if source.is_file():
        table = json.loads(source.read_bytes())["resultSets"][0]
        for raw in table["rowSet"]:
            player = dict(zip(table["headers"], raw, strict=True))
            if player["TO_YEAR"] == "2025" and player["POSITION"]:
                positions.setdefault(str(player["PERSON_ID"]), player["POSITION"])
    games = [
        r for r in records(restored_data, "player_game_stats", "2025-26") if int(r["pts"]) >= 7
    ]
    frequency = Counter(r["player_id"] for r in games)
    totals, counts = Counter(), Counter()
    for game in games:
        pid = game["player_id"]
        if frequency[pid] >= 3:
            position = positions.get(pid)
            totals[position] += int(game["ast"])
            counts[position] += 1
    missing = counts.pop(None)
    totals.pop(None)
    assert missing == (42 if source.is_file() else 202)
    result = ask(
        subject="player",
        steps=[{"stat": "pts", "min_value": 7}],
        metric="ast",
        group_by="position",
        calculation="total",
        rank="asc",
        minimum=3,
    )
    assert not result.complete and result.excluded == missing
    assert {r.group["position"]: r.value for r in result.rows} == totals
    assert {r.group["position"]: r.sample.performances for r in result.rows} == counts
    assert all(r.rank == 1 + sum(t < r.value for t in totals.values()) for r in result.rows)
    assert any(str(missing) in n and "position" in n for n in result.notes)
    assert sum(r.sample.performances for r in result.rows) == result.qualified.performances


def test_period_measurement_precision_and_equal_fractions():
    known = dict(
        season="2025-26",
        period="OT",
        subject="player",
        game_ids=["0022500013"],
        player_ids=[202685],
    )
    assert ask(**known, metric="plus_minus", calculation="total").rows[0].value == 2
    zero = ask(**known, steps=[{"stat": "minutes", "max_value": 0}])
    assert not zero.complete and zero.excluded == 1
    # A credited 0:00 is a real period, with unavailable minutes on
    # both interfaces. The original advanced rate still requires a clock.
    timed = ask(**known, metric="minutes", calculation="total")
    assert not timed.complete and timed.rows[0].value is None
    assert timed.rows[0].sample.performances == 1
    assert timed.rows[0].evidence.missing == ("total_minutes",)
    usage = ask(**known, metric="usg_pct", calculation="rate")
    assert not usage.complete and usage.excluded == 1 and not usage.rows
    assert ask(**known, metric="pace").matched.performances == 1
    result = ask(
        subject="player",
        season_type="Playoffs",
        period="Q4",
        metric="usg_pct",
        calculation="rate",
        rank="desc",
        group_by=["player", "game"],
    )
    tied = [r for r in result.rows if r.value == 180 / 7]
    assert len(tied) == 4 and all((r.rank, r.tied) == (448, 4) for r in tied)
    assert {(1631199, "0042500112"), (1642278, "0042500213")} <= {
        (r.player_id, r.game_ids[0]) for r in tied
    }


def test_close_finals_and_close_quarters_are_different_samples(restored_data):
    from collections import Counter

    scores = {}
    for g in records(restored_data, "team_game_stats", "2024-25"):
        scores.setdefault(g["game_id"], []).append(int(g["pts"]))
    close = {gid for gid, (a, b) in scores.items() if abs(a - b) <= 5}
    expected = Counter()
    selected = set()
    for p in records(restored_data, "player_game_period_stats", "2024-25"):
        gid = p["game_id"].zfill(10)
        if (
            gid in close
            and p["period_family"] == "quarter"
            and p["period_value"] == "3"
            and float(p["minutes"]) > 0
        ):
            expected[int(p["player_id"])] += int(float(p["pts"]))
            selected.add((int(p["player_id"]), gid))
    options = dict(
        subject="player", season="2024-25", period="Q3", rank="desc", calculation="total"
    )
    result = ask(**options, steps=[{"stat": "final_abs_margin", "max_value": 5}])
    assert result.complete and result.rows[0].value == 177
    assert {r.player_id: r.value for r in result.rows} == expected
    assert {(r.player_id, g) for r in result.rows for g in r.game_ids} == selected
    assert ask(**options, steps=[{"stat": "abs_margin", "max_value": 5}]).rows[0].value == 344


def test_current_roles_and_service_are_bound_to_actual_player_games(restored_data):
    source = restored_data / "raw/player_game_starter_roles/2026-27_regular_season.csv"
    opts = dict(season="2026-27", subject="player", calculation="total", rank="desc")
    role = {"field": "role", "value": "starter"}
    if not source.is_file():
        with pytest.raises(EvidenceUnavailable):
            ask(**opts, steps=[role])
        return
    with source.open() as stream:
        starters = {
            (r["game_id"].zfill(10), r["team_id"], r["player_id"])
            for r in csv.DictReader(stream)
            if r["starter_position_raw"].strip()
        }
    boxes = list(records(restored_data, "player_game_stats", "2026-27"))
    dates = {r["game_id"]: r["game_date"] for r in boxes}
    assert sum(dates[gid] <= "2026-12-10" for gid, _, _ in starters) == 3550
    assert len(starters) == 10 * len(dates)
    # The most recent roster can omit players with earlier appearances. Only
    # the season-wide service evidence is complete for this population.
    with (restored_data / "raw/player_service/2026-27.csv").open() as stream:
        service = list(csv.DictReader(stream))
    years = {int(r["player_id"]): int(r["experience_years"]) for r in service}
    assert len(years) == len(service)
    assert set(years) == {int(r["player_id"]) for r in boxes}
    measured = ask(**(opts | dict(metric="experience_years", calculation="average")))
    assert measured.complete and not measured.excluded
    assert measured.matched.performances == len(boxes)
    assert {row.player_id: row.value for row in measured.rows} == years
    for first in (True, False):
        expected = {}
        for r in boxes:
            if ((r["game_id"], r["team_id"], r["player_id"]) in starters) == first:
                expected.setdefault(int(r["player_id"]), {})[r["game_id"]] = int(r["pts"])
        step = role if first else {"field": "role", "value": "bench"}
        result = ask(**opts, steps=[step, {"stat": "experience_years", "min_value": 0}])
        assert result.complete and not result.excluded
        assert result.group_count == len(expected)
        assert result.matched.performances == (
            len(starters) if first else len(boxes) - len(starters)
        )
        totals = {who: sum(games.values()) for who, games in expected.items()}
        for row in result.rows:
            assert set(row.game_ids) == set(expected[row.player_id])
            assert row.value == totals[row.player_id]
            assert row.rank == 1 + sum(n > row.value for n in totals.values())
            assert row.tied == sum(n == row.value for n in totals.values())


def test_standings_and_pregame_measures_count_each_side_once(restored_data):
    from collections import defaultdict
    from fractions import Fraction

    from nbatools.engine.selection import UnsupportedOperation
    from nbatools.engine.summary import unit

    season = "2025-26"
    standings = {
        int(row["team_id"]): Fraction(int(row["wins"]), int(row["wins"]) + int(row["losses"]))
        for row in records(restored_data, "standings_snapshots", season)
    }
    games = sorted(records(restored_data, "team_game_stats", season), key=itemgetter("game_date"))
    prior = defaultdict(list)
    percentages = {}
    for row in games:
        team = int(row["team_id"])
        if prior[team]:
            percentages[team, row["game_id"]] = Fraction(sum(prior[team]), len(prior[team]))
        prior[team].append(row["wl"] == "W")
    # Uneven player weights would change the answer to the same question.
    selected = [
        (int(r["team_id"]), r["game_id"])
        for r in records(restored_data, "player_game_stats", season)
        if int(r["pts"]) >= 26
    ]
    options = dict(
        subject="player",
        group_by="all",
        calculation="average",
        steps=[dict(stat="pts", min_value=26)],
    )
    for metric, label in [
        ("standing_pct", "Standings win %"),
        ("pregame_pct", "Pregame win %"),
    ]:
        answer = ask(**options, metric=metric)
        assert answer.complete and unit(answer.request) == label
        (row,) = answer.rows
        eligible = [s for s in selected if metric == "standing_pct" or s in percentages]
        expected = [
            standings[s[0]] if metric == "standing_pct" else percentages[s] for s in set(eligible)
        ]
        assert answer.excluded == len(selected) - len(eligible)
        assert row.sample.performances == len(eligible) > row.sample.team_games == len(expected)
        assert row.value == pytest.approx(float(sum(expected) / len(expected)))
        assert row.sample.total is None and metric not in row.sample.totals
        for calc in ("rate", "total"):
            with pytest.raises(UnsupportedOperation, match="average"):
                ask(metric=metric, calculation=calc)
    board = ask(metric="standing_pct", calculation="average", rank="desc")
    order = sorted(standings.values(), reverse=True)
    for row in board.rows:
        value = standings[row.team_id]
        assert row.value == float(value)
        assert (row.rank, row.tied) == (1 + order.index(value), order.count(value))
    opening = next(g["game_id"] for g in games if int(g["team_id"]) == LAL)
    for clause in (dict(stat="pregame_pct", min_value=0), dict(stat="pregame_pct", max_value=0)):
        for step in (clause, dict(op="not", conditions=[clause])):
            answer = ask(team_ids=[LAL], game_ids=[opening], steps=[step])
            assert answer.complete and not answer.rows


def test_rest_measurements_keep_covered_games_and_opener_gaps(restored_data):
    from datetime import date

    previous, days = {}, {}
    sides = sorted(
        records(restored_data, "team_game_stats", "2025-26"), key=itemgetter("game_date")
    )
    for row in sides:
        team = int(row["team_id"])
        played = date.fromisoformat(row["game_date"])
        if team in previous:
            days[row["game_id"], team] = (played - previous[team]).days - 1
        previous[team] = played
    for metric in ["rest", "rest_advantage"]:
        expected = {}
        for row in sides:
            gid, team, opponent = row["game_id"], int(row["team_id"]), int(row["opponent_team_id"])
            if (gid, team) not in days:
                continue
            if metric == "rest":
                expected[gid, team] = days[gid, team]
            elif (gid, opponent) in days:
                expected[gid, team] = days[gid, team] - days[gid, opponent]
        result = ask(metric=metric, calculation="average", rank="desc")
        assert not result.complete and result.excluded == len(sides) - len(expected)
        assert result.matched.team_games == len(expected)
        assert {r.team_id for r in result.rows} == set(previous)
        for group in result.rows:
            records_for_team = {
                gid: v for (gid, team), v in expected.items() if team == group.team_id
            }
            assert set(group.game_ids) == set(records_for_team)
            assert group.value == sum(records_for_team.values()) / len(records_for_team)


def test_missing_player_service_cannot_cancel_another_players_measurement(restored_data):
    ids = [2544, 1628366]
    service = {
        int(r["player_id"]): int(r["experience_years"])
        for r in records(restored_data, "rosters", "2025-26")
        if int(r["player_id"]) in ids
    }
    assert service == {2544: 22}
    lines = [
        r
        for r in records(restored_data, "player_game_stats", "2025-26")
        if int(r["player_id"]) in ids and int(r["pts"]) >= 5
    ]
    options = dict(subject="player", player_ids=ids, steps=[dict(stat="pts", min_value=5)])
    result = ask(**options, metric="experience_years", calculation="average")
    (row,) = result.rows
    assert row.player_id == 2544 and row.value == service[2544]
    assert set(row.game_ids) == {line["game_id"] for line in lines if line["player_id"] == "2544"}
    assert not result.complete and result.excluded == len(lines) - len(row.game_ids)
    counted = ask(**options, metric="experience_years", calculation="count")
    assert counted.complete and counted.qualified.performances == len(lines)


@pytest.mark.parametrize("subject,ids", [("player", [203999, 1628973]), ("team", [LAL, MIA, CHI])])
def test_missing_pregame_means_name_the_actual_sample_without_changing_values(
    restored_data, subject, ids
):
    from nbatools.notes import note_info

    games = sorted(
        records(restored_data, "team_game_stats", "2025-26"), key=itemgetter("game_date")
    )
    openers = {}
    for g in games:
        openers.setdefault(g["team_id"], g["game_id"])
    boxes = games if subject == "team" else records(restored_data, "player_game_stats", "2025-26")
    missed = {i: 0 for i in ids}
    for b in boxes:
        who = int(b[subject + "_id"])
        if who in missed and openers[b["team_id"]] == b["game_id"]:
            missed[who] += 1
    response = ask(
        subject=subject,
        **{subject + "_ids": ids},
        group_by=subject,
        metric="pregame_pct",
        calculation="average",
        rank=None,
    )
    assert response.complete and response.excluded == sum(missed.values()) > 0
    (info,) = [n for n in note_info(response.notes) if n and n["code"] == "excluded_context"]
    assert info["by_subject"] == tuple(sorted(missed.items()))
    assert info["count"] == sum(missed.values())
