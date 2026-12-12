"""Who played, from box scores (query guide, "Who played"), on controlled data.

One player, Ann Able, plays for AAA on Oct 1 and Oct 5 and is traded to BBB,
first playing for them Oct 10. The expected games below follow from that
story and the rule, not from the engine's output.
"""

import pandas as pd
import pytest

from nbatools.commands import _box_score_participation as box
from nbatools.commands.team_record import build_team_record_result
from nbatools.data_source import reset_data_source_cache
from nbatools.dataframe_cache import FRAME_CACHE

pytestmark = pytest.mark.engine

TEAMS = {1: "AAA", 2: "BBB", 3: "CCC"}
ANN, BOB, BEN, CAL = 10, 20, 25, 30
NAMES = {ANN: "Ann Able", BOB: "Bob Bell", BEN: "Ben Burr", CAL: "Cal Cole"}
# game_id, date, team, opponent, team result, players (id, minutes, points) for team
GAMES = [
    (1, "2025-10-01", 1, 3, "W", [(ANN, 30, 10), (BOB, 30, 90)]),
    (2, "2025-10-03", 1, 3, "L", [(BOB, 30, 100)]),  # Ann didn't play
    (3, "2025-10-05", 1, 3, "W", [(ANN, 30, 10), (BOB, 30, 90)]),
    (4, "2025-10-07", 1, 3, "W", [(BOB, 30, 100)]),  # between teams: unknown
    (5, "2025-10-12", 1, 3, "L", [(BOB, 30, 100)]),  # Ann is on BBB
    (6, "2025-10-13", 1, 3, "W", [(BOB, 30, 90)]),  # incomplete: team scored 100
    (7, "2025-10-10", 2, 3, "W", [(ANN, 30, 10), (BEN, 30, 90)]),
    (8, "2025-10-14", 2, 3, "W", [(ANN, 30, 10), (BEN, 30, 90)]),
]


@pytest.fixture
def data(tmp_path, monkeypatch):
    team_rows, player_rows = [], []
    for game, date, team, opponent, result, players in GAMES:
        other = "L" if result == "W" else "W"
        for side, against, wl, roster in (
            (team, opponent, result, players),
            (opponent, team, other, [(CAL, 30, 100)]),
        ):
            base = dict(
                game_id=f"{game:010d}",
                team_id=side,
                team_abbr=TEAMS[side],
                team_name=TEAMS[side],
                season="2025-26",
                season_type="Regular Season",
                game_date=date,
                opponent_team_id=against,
                opponent_team_abbr=TEAMS[against],
                opponent_team_name=TEAMS[against],
                is_home=side == team,
                is_away=side != team,
                wl=wl,
            )
            team_rows.append(dict(base, minutes=240, pts=100, reb=40, ast=20, plus_minus=0))
            for pid, minutes, points in roster:
                player_rows.append(
                    dict(
                        base,
                        player_id=pid,
                        player_name=NAMES[pid],
                        minutes=minutes,
                        pts=points,
                        reb=5,
                        ast=2,
                        plus_minus=0,
                    )
                )
    for kind, rows in (("team_game_stats", team_rows), ("player_game_stats", player_rows)):
        folder = tmp_path / "data" / "raw" / kind
        folder.mkdir(parents=True)
        pd.DataFrame(rows).to_csv(folder / "2025-26_regular_season.csv", index=False)
    monkeypatch.setenv("NBATOOLS_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(box, "player_ids_for_name", lambda name: frozenset())
    reset_data_source_cache()
    FRAME_CACHE.clear()
    yield
    reset_data_source_cache()
    FRAME_CACHE.clear()


def games(team, **kwargs):
    from nbatools.commands.data_utils import load_team_games_for_seasons

    frame = load_team_games_for_seasons(["2025-26"], "Regular Season")
    frame = frame.loc[frame.team_abbr.eq(team)]
    chosen = box.select_games(
        frame,
        box.conditions_from(kwargs.pop("with_", None), kwargs.pop("without", None)),
        ["2025-26"],
        "Regular Season",
        team_label=team,
        season_label="2025-26",
        **kwargs,
    )
    return sorted(int(g) for g in chosen.games.game_id), chosen.notes


def test_without_counts_complete_box_scores_that_do_not_list_the_player(data):
    ids, notes = games("AAA", without="Ann Able")
    assert ids == [2, 4, 5]
    assert notes == ["1 game left out: the box score is incomplete, so who played is unknown."]


def test_with_needs_minutes_in_the_team_box_score(data):
    ids, notes = games("AAA", with_="Ann Able")
    assert ids == [1, 3]
    assert len(notes) == 1  # game 6 doesn't list her and can't show she sat


def test_out_counts_only_games_missed_while_on_the_team(data):
    ids, notes = games("AAA", without="Ann Able", while_on_team=True)
    assert ids == [2]
    # Game 4 falls between her teams. Game 6's box is incomplete, but she was
    # already on BBB, so it isn't a game she missed and isn't unknown.
    assert notes == [
        "1 game left out: around a trade, signing or the end of the data, "
        "it isn't known which team the player was on."
    ]


def test_never_on_the_team_says_so_and_keeps_every_game(data):
    ids, notes = games("CCC", without="Ann Able", while_on_team=True)
    assert ids == [1, 2, 3, 4, 5, 6, 7, 8]
    assert notes == ["Ann Able didn't play for CCC in 2025-26."]


def test_opponent_side_reads_the_other_team_box_score(data):
    ids, _ = games("CCC", with_="Ann Able", side="opponent")
    assert ids == [1, 3, 7, 8]


def test_mixed_conditions_all_hold(data):
    ids, _ = games("AAA", with_="Bob Bell", without="Ann Able")
    assert ids == [2, 4, 5]


def test_rounded_zero_needs_a_same_side_report_even_in_a_complete_box(data, tmp_path):
    raw = tmp_path / "data/raw"
    path = raw / "player_game_stats/2025-26_regular_season.csv"
    players = pd.read_csv(path)
    listed = players.loc[players.player_id.eq(BOB) & players.game_id.isin([2, 4, 5])].assign(
        player_id=ANN, player_name=NAMES[ANN], minutes=0, pts=0
    )
    pd.concat([players, listed]).to_csv(path, index=False)
    columns = [
        "game_id",
        "team_id",
        "player_id",
        "player_name",
        "game_date",
        "season",
        "season_type",
    ]
    report = listed[columns].assign(
        participation_state=["played", "did_not_play", "played"],
        source_minutes=[1 / 60, 0, 9 / 60],
        coverage_scope="listed_player_rows_only",
        source="nba_official_finalbox:20251003_AAACCC",
        source_sha256="a" * 64,
    )
    report.loc[report.game_id.eq(5), "team_id"] = 3
    folder = raw / "player_game_availability"
    folder.mkdir()
    report.to_csv(folder / path.name, index=False)

    ids, notes = games("AAA", with_="Ann Able and Bob Bell")
    assert ids == [1, 2, 3]
    assert any(box.CLOCK_NOTE in note for note in notes)
    ids, notes = games("AAA", without="Ann Able")
    assert ids == [4]
    assert any(box.CLOCK_NOTE in note for note in notes)
    assert any("box score is incomplete" in note for note in notes)
    ids, _ = games("CCC", with_="Ann Able", side="opponent")
    assert ids == [1, 2, 3, 7, 8]


def test_unresolved_appearance_keeps_its_side_and_does_not_prove_never_on_team(data, tmp_path):
    from nbatools.commands.data_utils import load_team_games_for_seasons

    path = tmp_path / "data/raw/player_game_stats/2025-26_regular_season.csv"
    players = pd.read_csv(path)
    # Ann played for BBB. Her only AAA rows are rounded-zero minutes without reports.
    on_a = players.player_id.eq(ANN) & players.team_id.eq(1)
    players.loc[on_a, "minutes"] = 0
    players.to_csv(path, index=False)
    teams = load_team_games_for_seasons(["2025-26"], "Regular Season")
    one_game = teams.loc[teams.team_abbr.eq("CCC") & teams.game_id.astype(int).eq(1)]

    chosen = box.select_games(
        one_game, [("Ann Able", False)], ["2025-26"], "Regular Season", side="auto"
    )
    assert chosen.games.empty and chosen.left_out == 1
    assert box.CLOCK_NOTE in chosen.notes[0]

    aaa = teams.loc[teams.team_abbr.eq("AAA")]
    with box.collecting_notes() as notes:
        missed = box.missed_games(aaa, "Ann Able", ["2025-26"], "Regular Season", team_named=True)
    assert missed.empty
    assert any(box.CLOCK_NOTE in note for note in notes)
    assert all("didn't play for AAA" not in note for note in notes)


def test_unresolved_appearance_on_other_side_after_a_proven_appearance(data, tmp_path):
    from nbatools.commands.data_utils import load_team_games_for_seasons

    path = tmp_path / "data/raw/player_game_stats/2025-26_regular_season.csv"
    players = pd.read_csv(path)
    first_game = players.game_id.eq(1)
    players.loc[first_game & players.player_id.eq(BOB), "pts"] = 100
    players = players.loc[~(first_game & players.player_id.eq(ANN))].copy()
    cal = first_game & players.player_id.eq(CAL)
    players.loc[cal, ["player_id", "player_name"]] = [ANN, NAMES[ANN]]
    players.loc[players.game_id.eq(7) & players.player_id.eq(ANN), "minutes"] = 0
    players.to_csv(path, index=False)
    teams = load_team_games_for_seasons(["2025-26"], "Regular Season")
    candidates = teams.loc[teams.team_abbr.eq("CCC") & teams.game_id.astype(int).isin([1, 7])]

    chosen = box.select_games(
        candidates, [("Ann Able", False)], ["2025-26"], "Regular Season", side="auto"
    )
    assert chosen.games.empty and chosen.left_out == 1
    assert box.CLOCK_NOTE in chosen.notes[0]


def test_team_record_uses_box_scores_for_any_team(data):
    result = build_team_record_result(
        team="AAA", season="2025-26", without_player="Ann Able", participation_scope="team"
    ).to_dict()
    summary = result["sections"]["summary"][0]
    assert (summary["games"], summary["wins"], summary["losses"]) == (3, 1, 2)
    assert (
        "1 game left out: the box score is incomplete, so who played is unknown."
        in (result["caveats"])
    )


def test_team_record_never_on_team_gives_the_whole_record(data):
    result = build_team_record_result(
        team="BBB", season="2025-26", without_player="Bob Bell", participation_scope="legacy"
    ).to_dict()
    summary = result["sections"]["summary"][0]
    assert (summary["games"], summary["wins"]) == (2, 2)
    assert "Bob Bell didn't play for BBB in 2025-26." in result["caveats"]


def test_a_playoff_game_settles_the_team_after_the_last_regular_season_game(data, tmp_path):
    # Ann's last regular-season game is Oct 14 for BBB. A BBB playoff game on
    # Oct 20 shows she was still on BBB when she missed a BBB game on Oct 16.
    from nbatools.commands.data_utils import load_team_games_for_seasons

    folder = tmp_path / "data" / "raw"
    teams = pd.read_csv(folder / "team_game_stats/2025-26_regular_season.csv")
    players = pd.read_csv(folder / "player_game_stats/2025-26_regular_season.csv")
    extra = teams.loc[teams.game_id.eq(8)].assign(game_id=9, game_date="2025-10-16")
    teams = pd.concat([teams, extra])
    players = pd.concat(
        [
            players,
            players.loc[players.game_id.eq(8) & ~players.player_id.eq(ANN)].assign(
                game_id=9, game_date="2025-10-16", pts=lambda f: f.pts + 10 * f.team_id.eq(2)
            ),
        ]
    )
    teams.to_csv(folder / "team_game_stats/2025-26_regular_season.csv", index=False)
    players.to_csv(folder / "player_game_stats/2025-26_regular_season.csv", index=False)
    frame = load_team_games_for_seasons(["2025-26"], "Regular Season")
    frame = frame.loc[frame.team_abbr.eq("BBB")]
    chosen = box.select_games(
        frame, [("Ann Able", False)], ["2025-26"], "Regular Season", while_on_team=True
    )
    assert chosen.games.empty and len(chosen.notes) == 1  # no later game: unknown

    playoff = players.loc[players.game_id.eq(8)].assign(game_id=10, game_date="2025-10-20")
    playoff.assign(season_type="Playoffs").to_csv(
        folder / "player_game_stats/2025-26_playoffs.csv", index=False
    )
    teams.loc[teams.game_id.eq(8)].assign(
        game_id=10, game_date="2025-10-20", season_type="Playoffs"
    ).to_csv(folder / "team_game_stats/2025-26_playoffs.csv", index=False)
    reset_data_source_cache()
    FRAME_CACHE.clear()
    chosen = box.select_games(
        frame, [("Ann Able", False)], ["2025-26"], "Regular Season", while_on_team=True
    )
    assert sorted(int(g) for g in chosen.games.game_id) == [9]
    assert chosen.notes == []


def test_a_game_that_day_for_another_team_settles_the_team():
    dates = pd.Series(pd.to_datetime(["2025-10-05"]))
    history = pd.DataFrame(
        {
            "game_date": pd.to_datetime(["2025-10-01", "2025-10-05"]),
            "team_id": [1, 2],
            "played": [True, True],
        }
    )
    # On Oct 5 she played for team 2, so she was not on team 1 that day.
    assert box._team_on_dates(history, dates, 1).tolist() == [False]


def test_a_named_opponents_player_absent_from_these_games_stays_on_his_side(data):
    from nbatools.commands.data_utils import load_team_games_for_seasons

    frame = load_team_games_for_seasons(["2025-26"], "Regular Season")
    frame = frame.loc[frame.team_abbr.eq("CCC") & frame.game_id.astype(int).isin([2, 4, 5])]
    chosen = box.select_games(
        frame,
        [("Ann Able", False)],
        ["2025-26"],
        "Regular Season",
        side="auto",
        team_label="CCC",
    )
    assert sorted(int(g) for g in chosen.games.game_id) == [2, 4, 5]
    assert chosen.notes == []  # read on AAA's side, not "didn't play for CCC"


def test_never_on_the_team_keeps_games_with_incomplete_box_scores(data):
    ids, notes = games("AAA", without="Cal Cole")
    assert ids == [1, 2, 3, 4, 5, 6]
    assert notes == ["Cal Cole didn't play for AAA in 2025-26."]


def test_a_game_another_condition_rules_out_is_not_counted_unknown(data):
    ids, notes = games("AAA", with_="Ann Able", without="Bob Bell")
    assert ids == [] and notes == []  # Bob played every game, game 6 included


def test_an_empty_answer_still_says_what_was_left_out(data):
    result = build_team_record_result(
        team="AAA",
        season="2025-26",
        without_player="Ann Able",
        start_date="2025-10-13",
        end_date="2025-10-13",
    ).to_dict()
    assert result["result_reason"] == "no_match"
    assert (
        "1 game left out: the box score is incomplete, so who played is unknown."
        in (result["notes"])
    )


def test_the_real_data_oracle_reads_the_story_the_same_way(data, tmp_path):
    # tests/box_score_oracle.py checks real-data answers; on this story it must
    # give the expected games above: AAA without Ann is games 2, 4 and 5 (one
    # win) with game 6 left out; Cal never played for AAA.
    from tests.box_score_oracle import record_without

    root = tmp_path / "data"
    ann = record_without("AAA", "2025-26", ANN, root=root)
    assert (ann.games, ann.wins, ann.left_out, ann.never_on_team) == (3, 1, 1, False)
    assert ann.left_out_note == (
        "1 game left out: the box score is incomplete, so who played is unknown."
    )
    cal = record_without("AAA", "2025-26", CAL, root=root)
    assert (cal.games, cal.left_out, cal.never_on_team) == (6, 0, True)
    one_day = record_without("AAA", "2025-26", ANN, root=root, dates=("2025-10-13", "2025-10-13"))
    assert (one_day.games, one_day.left_out) == (0, 1)


def test_player_games_without_a_teammate_read_his_team_box_score(data):
    from nbatools.commands.data_utils import load_player_games_for_seasons

    rows = load_player_games_for_seasons(["2025-26"], "Regular Season")
    bob = rows.loc[rows.player_name.eq("Bob Bell")]
    with box.collecting_notes() as notes:
        chosen = box.filter_rows(bob, "Ann Able", ["2025-26"], "Regular Season", played=False)
    assert sorted(int(g) for g in chosen.game_id) == [2, 4, 5]
    assert notes == ["1 game left out: the box score is incomplete, so who played is unknown."]
    with box.collecting_notes() as notes:
        chosen = box.filter_rows(bob, "Ann Able", ["2025-26"], "Regular Season", played=True)
    assert sorted(int(g) for g in chosen.game_id) == [1, 3]


def test_missed_games_are_read_on_each_of_his_teams(data):
    from nbatools.commands.data_utils import load_team_games_for_seasons

    every = load_team_games_for_seasons(["2025-26"], "Regular Season")
    with box.collecting_notes() as notes:
        missed = box.missed_games(every, "Ann Able", ["2025-26"], "Regular Season")
    assert sorted(int(g) for g in missed.game_id) == [2]
    assert notes == [
        "1 game left out: around a trade, signing or the end of the data, "
        "it isn't known which team the player was on."
    ]
    ccc = every.loc[every.team_abbr.eq("CCC")]
    with box.collecting_notes() as notes:
        missed = box.missed_games(ccc, "Ann Able", ["2025-26"], "Regular Season", team_named=True)
    assert missed.empty and notes == ["Ann Able didn't play for CCC in 2025-26."]


def test_with_a_player_never_on_the_team_is_empty_and_says_so(data):
    # Cal never played for AAA, so no AAA game had him, incomplete game 6 included.
    ids, notes = games("AAA", with_="Cal Cole")
    assert ids == []
    assert notes == ["Cal Cole didn't play for AAA in 2025-26."]


def test_missing_a_whole_season_type_still_counts_while_on_the_team(data, tmp_path):
    # An AAA playoff game on Oct 4 (complete box) doesn't list Ann. She has no
    # playoff games at all, but her regular-season games on Oct 1 and Oct 5
    # are for AAA, so she missed it while on AAA (query guide, "Who played").
    from nbatools.commands.data_utils import load_team_games_for_seasons

    folder = tmp_path / "data" / "raw"
    teams = pd.read_csv(folder / "team_game_stats/2025-26_regular_season.csv")
    players = pd.read_csv(folder / "player_game_stats/2025-26_regular_season.csv")
    game = {"game_id": 11, "game_date": "2025-10-04", "season_type": "Playoffs"}
    teams.loc[teams.game_id.eq(2)].assign(**game).to_csv(
        folder / "team_game_stats/2025-26_playoffs.csv", index=False
    )
    players.loc[players.game_id.eq(2)].assign(**game).to_csv(
        folder / "player_game_stats/2025-26_playoffs.csv", index=False
    )
    reset_data_source_cache()
    FRAME_CACHE.clear()
    playoffs = load_team_games_for_seasons(["2025-26"], "Playoffs")
    for named, candidates in [
        (True, playoffs.loc[playoffs.team_abbr.eq("AAA")]),
        (False, playoffs),
    ]:
        with box.collecting_notes() as notes:
            missed = box.missed_games(
                candidates, "Ann Able", ["2025-26"], "Playoffs", team_named=named
            )
        assert sorted(int(g) for g in missed.game_id) == [11]
        assert notes == []


def test_a_window_after_she_left_is_not_never_on_the_team(data):
    # Ann played for AAA on Oct 1 and 5, so she was on AAA this season. AAA's
    # games from Oct 12 come after she left: none is a game she missed, and
    # "didn't play for AAA" would be false.
    from nbatools.commands.data_utils import load_team_games_for_seasons

    frame = load_team_games_for_seasons(["2025-26"], "Regular Season")
    late = frame.loc[frame.team_abbr.eq("AAA") & frame.game_date.ge("2025-10-12")]
    assert len(late) == 2
    chosen = box.select_games(
        late, [("Ann Able", False)], ["2025-26"], "Regular Season", while_on_team=True
    )
    assert chosen.games.empty and chosen.notes == []
    with box.collecting_notes() as notes:
        missed = box.missed_games(late, "Ann Able", ["2025-26"], "Regular Season", team_named=True)
    assert missed.empty and notes == []


def test_a_season_missing_its_team_file_still_gives_his_history(data, tmp_path):
    # A 2024-25 player file with no team file beside it (as a staged copy may
    # have) must not blank her 2025-26 games, and its own rows still count.
    folder = tmp_path / "data" / "raw" / "player_game_stats"
    rows = pd.read_csv(folder / "2025-26_regular_season.csv")
    rows.loc[rows.game_id.eq(1)].assign(game_id=99, season="2024-25").to_csv(
        folder / "2024-25_regular_season.csv", index=False
    )
    reset_data_source_cache()
    FRAME_CACHE.clear()
    history = box._history(ANN, ["2025-26"])
    assert set(history.game_id) >= {1, 3, 7, 8, 99}
