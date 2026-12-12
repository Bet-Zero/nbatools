"""Shared statistical meanings of the original 46 cases, checked from raw boxes.

Case numbers refer to the archived Core-1 participation map. Equivalent wording
has one calculation here. "Out" requires a roster date even if its historical
example treated a whole-season absence as a missed game.
"""

import csv
from collections import Counter, defaultdict

import pytest

from nbatools.data.player_games import EvidenceUnavailable
from nbatools.engine import PlayerGameRequest, execute

pytestmark = pytest.mark.needs_data
LAL, BOS, NYK, SEA, PHI = 1610612747, 1610612738, 1610612752, 1610612760, 1610612755
JAMES, DAVIS, REAVES, DONCIC, TATUM, DURANT = 2544, 203076, 1630559, 1629029, 1628369, 201142


def presence(player, state="without", side="team", **kwargs):
    return dict(player_id=player, state=state, side=side, **kwargs)


class Boxes:
    """Score and appearance checks independent of normalized engine rows."""

    def __init__(self, root, team, season, players):
        self.team, self.season = team, season
        name = season + "_regular_season"
        if season == "2026-27":
            root = root / "qualified_slices" / name

        def read(kind):
            with (root / "raw" / kind / (name + ".csv")).open() as stream:
                for row in csv.DictReader(stream):
                    yield row["game_id"].zfill(10), row

        schedule = dict(read("games"))
        self.cutoff = max(r["game_date"] for r in schedule.values())
        assert all(r["is_final"] == "1" for r in schedule.values())
        self.box = {gid: r for gid, r in read("team_game_stats") if int(r["team_id"]) == team}
        self.ids = set(self.box)
        assert self.ids == {
            gid
            for gid, r in schedule.items()
            if str(team) in (r["home_team_id"], r["away_team_id"])
        }

        self.played = defaultdict(dict)
        points = Counter()
        for gid, r in read("player_game_stats"):
            if gid in self.ids:
                side, player = int(r["team_id"]), int(r["player_id"])
                points[gid, side] += int(r["pts"])
                if player in players:
                    # These specific examples don't depend on rounded-zero interpretation.
                    assert float(r["minutes"]) > 0 and gid not in self.played[side, player]
                    self.played[side, player][gid] = r
        self.wins = set()
        for gid, r in self.box.items():
            ours = points[gid, team]
            theirs = points[gid, int(r["opponent_team_id"])]
            assert ours == int(r["pts"]) and theirs > 0 and ours != theirs
            if ours > theirs:
                self.wins.add(gid)

    def run(self, steps, player=None, calculation="record", **scope):
        result = execute(
            PlayerGameRequest(
                season=self.season,
                season_type="Regular Season",
                subject="player" if player else "team",
                player_ids=[player] if player else None,
                team_ids=[self.team],
                metric="pts",
                calculation=calculation,
                steps=steps,
                **scope,
            )
        )
        assert result.cutoff.isoformat() == self.cutoff
        return result

    def check(self, ids, steps, player=None, calculation="record", **scope):
        result = self.run(steps, player, calculation, **scope)
        rows = self.played[self.team, player] if player else self.box
        n, wins = len(ids), len(ids & self.wins)
        sample = result.matched
        assert result.complete and not result.excluded and result.qualified == sample
        assert sample.games == sample.performances == sample.team_games == n
        assert (sample.wins, sample.losses) == (wins, n - wins)
        for stat in ("pts", "reb", "ast"):
            assert sample.totals[stat] == sum(int(rows[i][stat]) for i in ids)
        assert sample.total == sample.totals["pts"]
        assert sample.average == (sample.total / n if n else None)
        if n:
            (row,) = result.rows
            ordered = sorted(ids, key=lambda i: (rows[i]["game_date"], i), reverse=True)
            assert row.game_ids == tuple(ordered) and row.sample == sample
            if calculation == "games":
                assert [g.game_id for g in row.value] == ordered
                assert [g.pts for g in row.value] == [int(rows[i]["pts"]) for i in ordered]
            else:
                assert (
                    row.value
                    == {"average": sample.average, "record": wins / n, "count": n}[calculation]
                )
        else:
            assert not result.rows
        return result

    def context_only(self, ids, *steps, player=None):
        result = self.run([presence(DAVIS, "missed"), *steps], player)
        assert not result.rows and not result.matched.games
        wins = len(ids & self.wins)
        assert any(
            "context" in note and f"{wins}–{len(ids) - wins}" in note for note in result.notes
        )
        assert any("Anthony Davis" in note and "no appearance" in note for note in result.notes)
        if result.excluded:
            assert not result.complete and any(
                str(result.excluded) in note for note in result.notes
            )
        return result


@pytest.fixture(scope="module")
def lakers(restored_data):
    return Boxes(restored_data, LAL, "2025-26", {JAMES, DAVIS, REAVES, DONCIC, TATUM})


def test_never_on_this_side_and_other_teammates(lakers):
    # 1–4, 9–14, 33–35, 40, 42, 46. A game against Davis stays eligible.
    b = lakers
    assert not b.played[LAL, DAVIS] and len(b.ids) == 82 and len(b.wins) == 53
    assert "0022500078" in b.played[1610612742, DAVIS]
    result = b.check(b.ids, [presence(DAVIS)])
    assert any("Anthony Davis" in note and "no appearance" in note for note in result.notes)
    assert b.context_only(b.ids).excluded > 0
    missing = b.ids - b.played[LAL, REAVES].keys()
    assert len(missing) == 31 and len(missing & b.wins) == 17
    b.check(missing, [presence(REAVES)])
    b.check(missing, [presence(DAVIS), presence(REAVES)])
    b.context_only(missing, presence(REAVES, "missed"))


def test_missed_games_and_selected_schedule(lakers, restored_data):
    # 5–8, 45. The full-season proof uses appearances across playoff boundaries.
    b = lakers
    played = set(b.played[LAL, JAMES])
    missed = b.ids - played
    home = {i for i in missed if b.box[i]["is_home"] == "1"}
    assert len(missed) == 22 and len(home) == 11
    b.check(missed, [presence(JAMES, "missed")], calculation="games")
    b.check(home, [presence(JAMES, "missed"), {"venue": "home"}], calculation="count")
    subset = sorted(played)[:5] + sorted(missed)[:2]
    b.check(set(subset) - played, [presence(JAMES)], game_ids=subset)
    b = Boxes(restored_data, BOS, "2024-25", {TATUM})
    missed = b.ids - b.played[BOS, TATUM].keys()
    assert len(missed) == 10
    b.check(missed, [presence(TATUM, "missed")], calculation="count")


def test_reported_rest_needs_coverage(lakers):
    # 16, 18. All 18 dated absences have official non-Rest reasons.
    missing = lakers.ids - lakers.played[LAL, DONCIC].keys()
    assert len(missing) == 18
    lakers.check(missing, [presence(DONCIC, "missed")])
    lakers.check(set(), [presence(DONCIC, "missed", reason="reported_rest")])
    with pytest.raises(EvidenceUnavailable, match="report"):
        lakers.run([presence(JAMES, "missed", reason="reported_rest")])


def test_player_games_and_teammate_conditions(lakers):
    # 15, 17, 19–22, 27–29, 36–39, 43. Context honors sibling filters.
    b = lakers
    games = b.played[LAL, JAMES]
    all_ids = set(games)
    missing = all_ids - b.played[LAL, REAVES].keys()
    assert len(all_ids) == 60 and "0022500078" in all_ids and len(missing) == 25
    b.check(all_ids, [presence(DAVIS)], JAMES, "average")
    b.context_only(all_ids, player=JAMES)
    b.context_only(missing, presence(REAVES, "missed"), player=JAMES)
    neither = [presence(DAVIS), presence(REAVES)]
    b.check(missing, neither, JAMES, "average")
    twenty = {i for i in missing if int(games[i]["pts"]) >= 20}
    thirty = {i for i in games if int(games[i]["pts"]) >= 30}
    assert (len(twenty), len(thirty)) == (20, 6)
    b.check(twenty, [*neither, {"stat": "pts", "min_value": 20}], JAMES, "games")
    bound = {"stat": "pts", "min_value": 30}
    b.check(thirty, [presence(DAVIS), bound], JAMES, "games")
    b.check(set(), [presence(DAVIS, "with"), bound], JAMES, "games")
    b.context_only(thirty, bound, player=JAMES)


def test_opponent_absence_and_union(lakers):
    # 23–26, 30–32, 40, 41. The Knicks stay in the union for "without".
    b = lakers
    boston = {i for i, r in b.box.items() if int(r["opponent_team_id"]) == BOS}
    knicks = {i for i, r in b.box.items() if int(r["opponent_team_id"]) == NYK}
    assert boston == {"0022500338", "0022500823"} and not b.played[BOS, TATUM]
    assert len(knicks) == 2 and not b.played[NYK, TATUM]
    against = dict(opponent_ids=[BOS])
    without = presence(TATUM, "without", "opponent")
    for condition in (without, presence(TATUM, "missed", "opponent")):
        b.check(boston, [condition], **against)
        b.check(
            set(), [condition, {"stat": "pts", "min_value": 120}], calculation="games", **against
        )
    b.check(boston, [presence(DAVIS)], **against)
    assert b.check(boston, [without], calculation="average", **against).matched.average == 97
    b.check(boston | knicks, [without], opponent_ids=[BOS, NYK])
    b.check(boston, [presence(TATUM, "missed", "opponent")], opponent_ids=[BOS, NYK])
    b.check(boston & b.played[LAL, JAMES].keys(), [without], JAMES, "average", **against)


def test_presence_and_window_order(lakers):
    b = lakers
    order = sorted(b.ids, key=lambda i: (b.box[i]["game_date"], i), reverse=True)
    mixed = set(b.played[LAL, JAMES]) - b.played[LAL, DONCIC].keys()
    filters = [presence(JAMES, "with"), presence(DONCIC)]
    window = {"last": 10}
    first = mixed.intersection(order[:10])
    last = set([i for i in order if i in mixed][:10])
    assert first != last
    b.check(first, [window, *filters], calculation="games")
    b.check(last, [*filters, window], calculation="games")


def test_franchise_before_move(restored_data):
    # 44. Same franchise ID, contemporary team name.
    b = Boxes(restored_data, SEA, "2007-08", {DURANT})
    played = set(b.played[SEA, DURANT])
    assert len(played) == 80 and len(b.ids - played) == 2
    for ids, state in [(played, "with"), (b.ids - played, "without")]:
        result = b.check(ids, [presence(DURANT, state)])
        assert result.rows[0].team_name == "Seattle SuperSonics"


def test_moving_season_separate_from_dated_examples(restored_data):
    # 4, 5, 19, 38. Read the qualified slate, including corrections, at its own cutoff.
    lal = Boxes(restored_data, LAL, "2026-27", {DAVIS})
    phi = Boxes(restored_data, PHI, "2026-27", {DAVIS, JAMES})
    assert not lal.played[LAL, DAVIS] and not phi.played[PHI, DAVIS]
    lal.context_only(lal.ids)
    played = set(phi.played[PHI, JAMES])
    dates = [phi.box[i]["game_date"] for i in played]
    missed = phi.ids - played
    assert all(min(dates) < phi.box[i]["game_date"] < max(dates) for i in missed)
    phi.check(missed, [presence(JAMES, "missed")], calculation="count")
    phi.context_only(played, player=JAMES)
    phi.check(played, [presence(DAVIS)], JAMES, "average")
