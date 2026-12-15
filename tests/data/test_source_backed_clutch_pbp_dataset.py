from __future__ import annotations

import pandas as pd
import pytest

from nbatools.data.clutch import (
    load_player_game_clutch_stats_for_seasons,
    load_team_game_clutch_stats_for_seasons,
)
from nbatools.data.events import (
    load_play_by_play_events_for_seasons,
    select_trusted_play_by_play_events,
)
from nbatools.data.validation.source_invariants import (
    ExpectedGameTerminalState,
    apply_play_by_play_trust_decisions,
)
from nbatools.pipeline.build_clutch_stats import (
    build_clutch_stats_for_season,
    derive_player_game_clutch_stats,
    derive_team_game_clutch_stats,
)
from nbatools.pipeline.pull_play_by_play_events import (
    build_play_by_play_events_backfill,
    normalize_play_by_play_events,
    parse_clock_seconds_remaining,
)
from nbatools.pipeline.validate_raw import (
    validate_play_by_play_events_df,
    validate_player_game_clutch_stats_df,
)


def _source_row(
    *,
    game_id: str = "0029900001",
    action_number: int = 1,
    clock: str = "PT04M59.00S",
    period: int = 4,
    team_id: int = 1610612738,
    team_abbr: str = "BOS",
    player_id: int = 1628369,
    player_name: str = "Jayson Tatum",
    score_home: int = 100,
    score_away: int = 98,
    action_type: str = "2pt",
    sub_type: str = "Jump Shot",
) -> dict:
    return {
        "gameId": game_id,
        "actionNumber": action_number,
        "clock": clock,
        "period": period,
        "teamId": team_id,
        "teamTricode": team_abbr,
        "personId": player_id,
        "playerName": player_name,
        "actionType": action_type,
        "subType": sub_type,
        "description": "Tatum 15' pullup jump shot",
        "scoreHome": score_home,
        "scoreAway": score_away,
    }


def _trusted_normalized_events(rows: list[dict]) -> pd.DataFrame:
    normalized = normalize_play_by_play_events(
        pd.DataFrame(rows),
        season="2099-00",
        season_type="Regular Season",
        source_pull_date="2099-01-01",
    )
    states: dict[str, ExpectedGameTerminalState] = {}
    for game_id, group in normalized.groupby("game_id", sort=False):
        terminal = group.sort_values("action_number").iloc[-1]
        states[str(game_id)] = ExpectedGameTerminalState(
            final_scores=tuple(sorted((int(terminal["score_home"]), int(terminal["score_away"])))),
            final_period=int(terminal["period"]),
        )
    trusted, decisions = apply_play_by_play_trust_decisions(normalized, states)
    assert not [reasons for reasons in decisions.values() if reasons]
    return trusted


def _paired_team_rows(
    game_id: str,
    *,
    home_team_id: int = 1610612738,
    home_team_abbr: str = "BOS",
    away_team_id: int = 1610612743,
    away_team_abbr: str = "DEN",
    home_pts: int = 102,
    away_pts: int = 98,
    minutes: int = 240,
) -> list[dict]:
    margin = home_pts - away_pts
    return [
        {
            "season": "2099-00",
            "season_type": "Regular Season",
            "game_id": game_id,
            "team_id": home_team_id,
            "team_abbr": home_team_abbr,
            "team_name": home_team_abbr,
            "opponent_team_id": away_team_id,
            "opponent_team_abbr": away_team_abbr,
            "opponent_team_name": away_team_abbr,
            "is_home": 1,
            "is_away": 0,
            "wl": "W" if margin > 0 else "L",
            "minutes": minutes,
            "pts": home_pts,
            "plus_minus": margin,
        },
        {
            "season": "2099-00",
            "season_type": "Regular Season",
            "game_id": game_id,
            "team_id": away_team_id,
            "team_abbr": away_team_abbr,
            "team_name": away_team_abbr,
            "opponent_team_id": home_team_id,
            "opponent_team_abbr": home_team_abbr,
            "opponent_team_name": home_team_abbr,
            "is_home": 0,
            "is_away": 1,
            "wl": "L" if margin > 0 else "W",
            "minutes": minutes,
            "pts": away_pts,
            "plus_minus": -margin,
        },
    ]


def _normalized_pbp_df() -> pd.DataFrame:
    return _trusted_normalized_events(
        [
            _source_row(action_number=1, clock="PT05M00.00S"),
            _source_row(action_number=2, clock="PT04M45.00S", score_home=102),
            _source_row(
                action_number=3,
                clock="PT00M00.00S",
                team_id=0,
                team_abbr="",
                player_id=0,
                player_name="",
                score_home=102,
                action_type="period",
                sub_type="end",
            ),
        ]
    )


def _clutch_source_events_df() -> pd.DataFrame:
    return _trusted_normalized_events(
        [
            _source_row(action_number=1, clock="PT05M10.00S", score_home=100, score_away=98),
            _source_row(action_number=2, clock="PT04M59.00S", score_home=102, score_away=98),
            _source_row(
                action_number=3,
                action_type="3pt",
                clock="PT04M30.00S",
                team_id=1610612743,
                team_abbr="DEN",
                player_id=203999,
                player_name="Nikola Jokic",
                score_home=102,
                score_away=101,
            ),
            _source_row(
                action_number=4,
                clock="PT00M00.00S",
                team_id=0,
                team_abbr="",
                player_id=0,
                player_name="",
                score_home=102,
                score_away=101,
                action_type="period",
                sub_type="end",
            ),
        ]
    )


def _route_source_events_df() -> pd.DataFrame:
    return _trusted_normalized_events(
        [
            _source_row(
                game_id="G1",
                action_number=1,
                clock="PT05M01.00S",
                score_home=100,
                score_away=98,
            ),
            _source_row(
                game_id="G1",
                action_number=2,
                clock="PT04M30.00S",
                score_home=102,
                score_away=98,
            ),
            _source_row(
                game_id="G1",
                action_number=3,
                clock="PT00M00.00S",
                team_id=0,
                team_abbr="",
                player_id=0,
                player_name="",
                score_home=102,
                score_away=98,
                action_type="period",
                sub_type="end",
            ),
            _source_row(
                game_id="G2",
                action_number=1,
                clock="PT05M01.00S",
                score_home=110,
                score_away=103,
            ),
            _source_row(
                game_id="G2",
                action_number=2,
                clock="PT00M00.00S",
                team_id=0,
                team_abbr="",
                player_id=0,
                player_name="",
                score_home=110,
                score_away=103,
                action_type="period",
                sub_type="end",
            ),
        ]
    )


def _write_route_source_files(
    tmp_path,
    *,
    pbp_game_ids: set[str] | None = None,
    omit_player_clutch_game_id: str | None = None,
    omit_team_clutch_game_id: str | None = None,
) -> None:
    player_dir = tmp_path / "data/raw/player_game_stats"
    team_dir = tmp_path / "data/raw/team_game_stats"
    pbp_dir = tmp_path / "data/raw/play_by_play_events"
    clutch_player_dir = tmp_path / "data/processed/player_game_clutch_stats"
    clutch_team_dir = tmp_path / "data/processed/team_game_clutch_stats"
    player_dir.mkdir(parents=True)
    team_dir.mkdir(parents=True)
    pbp_dir.mkdir(parents=True)
    clutch_player_dir.mkdir(parents=True)
    clutch_team_dir.mkdir(parents=True)

    common_player = {
        "season": "2099-00",
        "season_type": "Regular Season",
        "player_id": 1628369,
        "player_name": "Jayson Tatum",
        "team_id": 1610612738,
        "team_abbr": "BOS",
        "team_name": "Boston Celtics",
        "minutes": 35,
        "fgm": 12,
        "fga": 24,
        "fg3m": 4,
        "fg3a": 9,
        "ftm": 12,
        "fta": 13,
        "oreb": 1,
        "dreb": 7,
        "reb": 8,
        "ast": 5,
        "stl": 1,
        "blk": 0,
        "tov": 2,
        "pf": 2,
        "plus_minus": 6,
    }
    player_rows = [
        {
            **common_player,
            "game_id": "G1",
            "game_date": "2099-01-01",
            "opponent_team_id": 1610612743,
            "opponent_team_abbr": "DEN",
            "opponent_team_name": "Denver Nuggets",
            "is_home": 1,
            "is_away": 0,
            "wl": "W",
            "pts": 40,
        },
        {
            **common_player,
            "game_id": "G2",
            "game_date": "2099-01-03",
            "opponent_team_id": 1610612747,
            "opponent_team_abbr": "LAL",
            "opponent_team_name": "Los Angeles Lakers",
            "is_home": 0,
            "is_away": 1,
            "wl": "L",
            "pts": 31,
        },
    ]
    common_team_stats = {
        "season": "2099-00",
        "season_type": "Regular Season",
        "minutes": 240,
        "fgm": 44,
        "fga": 90,
        "fg3m": 13,
        "fg3a": 35,
        "ftm": 17,
        "fta": 20,
        "oreb": 9,
        "dreb": 33,
        "reb": 42,
        "ast": 27,
        "stl": 7,
        "blk": 5,
        "tov": 11,
        "pf": 18,
    }
    paired_team_rows = [
        *_paired_team_rows("G1", home_pts=102, away_pts=98),
        *_paired_team_rows(
            "G2",
            home_team_id=1610612747,
            home_team_abbr="LAL",
            away_team_id=1610612738,
            away_team_abbr="BOS",
            home_pts=110,
            away_pts=103,
        ),
    ]
    game_dates = {"G1": "2099-01-01", "G2": "2099-01-03"}
    team_rows = [
        {**common_team_stats, **row, "game_date": game_dates[row["game_id"]]}
        for row in paired_team_rows
    ]
    pd.DataFrame(player_rows).to_csv(player_dir / "2099-00_regular_season.csv", index=False)
    pd.DataFrame(team_rows).to_csv(team_dir / "2099-00_regular_season.csv", index=False)
    events = _route_source_events_df()
    if pbp_game_ids is not None:
        events = events[events["game_id"].astype(str).isin(pbp_game_ids)].copy()
    events.to_csv(pbp_dir / "2099-00_regular_season.csv", index=False)

    player_clutch = derive_player_game_clutch_stats(_route_source_events_df())
    if omit_player_clutch_game_id is not None:
        player_clutch = player_clutch[
            player_clutch["game_id"].astype(str).ne(omit_player_clutch_game_id)
        ].copy()
    player_clutch.to_csv(clutch_player_dir / "2099-00_regular_season.csv", index=False)
    team_clutch = derive_team_game_clutch_stats(_route_source_events_df())
    if omit_team_clutch_game_id is not None:
        team_clutch = team_clutch[
            team_clutch["game_id"].astype(str).ne(omit_team_clutch_game_id)
        ].copy()
    team_clutch.to_csv(clutch_team_dir / "2099-00_regular_season.csv", index=False)


def test_parse_clock_seconds_remaining_accepts_iso_and_scoreboard_formats():
    assert parse_clock_seconds_remaining("PT04M59.00S") == 299.0
    assert parse_clock_seconds_remaining("4:59") == 299.0


def test_normalize_play_by_play_events_requires_terminal_reconciliation_for_trust():
    pending = normalize_play_by_play_events(
        pd.DataFrame([_source_row()]),
        season="2099-00",
        season_type="Regular Season",
        source_pull_date="2099-01-01",
    )
    assert pending["pbp_source_trusted"].eq(0).all()
    assert pending["pbp_validation_reason"].eq("expected_final_score_not_validated").all()

    df = _normalized_pbp_df()

    assert df["pbp_source_trusted"].eq(1).all()
    assert df["pbp_validation_reason"].fillna("").eq("").all()
    assert df["clock_seconds_remaining"].tolist() == [300.0, 285.0, 0.0]
    assert df["score_home"].tolist() == [100, 102, 102]
    assert df["score_away"].tolist() == [98, 98, 98]


def test_normalize_play_by_play_events_rejects_unparseable_clock():
    with pytest.raises(ValueError, match="clock"):
        normalize_play_by_play_events(
            pd.DataFrame([_source_row(clock="late")]),
            season="2099-00",
            season_type="Regular Season",
            source_pull_date="2099-01-01",
        )


def test_validate_play_by_play_events_rejects_duplicate_event_keys():
    df = pd.concat([_normalized_pbp_df(), _normalized_pbp_df()], ignore_index=True)

    with pytest.raises(ValueError, match="Duplicate"):
        validate_play_by_play_events_df(df)


def test_validate_play_by_play_events_rejects_out_of_order_actions():
    df = _normalized_pbp_df().sort_values("action_number", ascending=False).reset_index(drop=True)

    with pytest.raises(ValueError, match="action_number order"):
        validate_play_by_play_events_df(df)


def test_load_play_by_play_events_for_seasons_requires_all_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(FileNotFoundError, match="play_by_play_events"):
        load_play_by_play_events_for_seasons(["2099-00"], "Regular Season")


def test_load_play_by_play_events_for_seasons_accepts_valid_dataset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out_dir = tmp_path / "data/raw/play_by_play_events"
    team_dir = tmp_path / "data/raw/team_game_stats"
    out_dir.mkdir(parents=True)
    team_dir.mkdir(parents=True)
    _normalized_pbp_df().to_csv(out_dir / "2099-00_regular_season.csv", index=False)
    pd.DataFrame(_paired_team_rows("0029900001")).to_csv(
        team_dir / "2099-00_regular_season.csv", index=False
    )

    loaded = load_play_by_play_events_for_seasons(["2099-00"], "Regular Season")

    assert len(loaded) == 3
    assert loaded["game_id"].astype(str).unique().tolist() == ["0029900001"]


def test_select_trusted_play_by_play_events_reports_coverage_failures():
    trusted = _normalized_pbp_df()
    untrusted = trusted.copy()
    untrusted["game_id"] = "0029900002"
    untrusted["pbp_source_trusted"] = 0
    untrusted["pbp_validation_reason"] = "missing_game_events"
    df = pd.concat([trusted, untrusted], ignore_index=True)

    selected, failures = select_trusted_play_by_play_events(
        df, game_ids={"0029900001", "0029900002"}
    )

    assert set(selected["game_id"].astype(str)) == {"0029900001"}
    assert len(failures) == 1
    assert "play_by_play_events coverage incomplete" in failures[0]
    assert "game_id=0029900002" in failures[0]
    assert "missing_game_events" in failures[0]


def test_select_trusted_play_by_play_events_reports_one_missing_requested_game():
    selected, failures = select_trusted_play_by_play_events(
        _normalized_pbp_df(),
        game_ids={"0029900001", "0029900002"},
    )

    assert set(selected["game_id"].astype(str)) == {"0029900001"}
    assert len(failures) == 1
    assert "missing_keys=[game_id=0029900002]" in failures[0]


def test_build_play_by_play_events_backfill_uses_game_sources(monkeypatch):
    from nbatools.pipeline import pull_play_by_play_events as puller

    monkeypatch.setattr(puller, "game_ids_for_season", lambda season, season_type: ["0029900001"])
    monkeypatch.setattr(
        puller,
        "expected_terminal_states_for_season",
        lambda season, season_type: {
            "29900001": ExpectedGameTerminalState(final_scores=(98, 100), final_period=4)
        },
    )
    monkeypatch.setattr(
        puller,
        "fetch_play_by_play_events_for_game",
        lambda game_id: pd.DataFrame([_source_row(game_id=game_id, clock="PT00M00.00S")]),
    )

    df = build_play_by_play_events_backfill("2099-00", "Regular Season")

    assert len(df) == 1
    assert df["game_id"].astype(str).tolist() == ["0029900001"]
    assert df["pbp_source_trusted"].tolist() == [1]


def test_derive_player_and_team_game_clutch_stats_from_trusted_events():
    events = _clutch_source_events_df()

    player = derive_player_game_clutch_stats(events)
    team = derive_team_game_clutch_stats(events)

    assert player["player_name"].tolist() == ["Jayson Tatum", "Nikola Jokic"]
    assert player["pts"].tolist() == [2, 3]
    assert player["clutch_events"].tolist() == [1, 1]
    assert team["team_abbr"].tolist() == ["BOS", "DEN"]
    assert team["pts"].tolist() == [2, 3]
    assert team["clutch_source_trusted"].eq(1).all()


def test_validate_player_game_clutch_stats_rejects_duplicate_keys():
    player = derive_player_game_clutch_stats(_clutch_source_events_df())
    duplicated = pd.concat([player, player.iloc[[0]]], ignore_index=True)

    with pytest.raises(ValueError, match="Duplicate"):
        validate_player_game_clutch_stats_df(duplicated)


def test_load_clutch_stats_for_seasons_accepts_valid_processed_datasets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    player_dir = tmp_path / "data/processed/player_game_clutch_stats"
    team_dir = tmp_path / "data/processed/team_game_clutch_stats"
    player_dir.mkdir(parents=True)
    team_dir.mkdir(parents=True)
    player = derive_player_game_clutch_stats(_clutch_source_events_df())
    team = derive_team_game_clutch_stats(_clutch_source_events_df())
    player.to_csv(player_dir / "2099-00_regular_season.csv", index=False)
    team.to_csv(team_dir / "2099-00_regular_season.csv", index=False)

    loaded_player = load_player_game_clutch_stats_for_seasons(["2099-00"], "Regular Season")
    loaded_team = load_team_game_clutch_stats_for_seasons(["2099-00"], "Regular Season")

    assert len(loaded_player) == 2
    assert len(loaded_team) == 2


def test_build_clutch_stats_for_season_uses_trusted_raw_events(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data/raw/play_by_play_events"
    team_dir = tmp_path / "data/raw/team_game_stats"
    raw_dir.mkdir(parents=True)
    team_dir.mkdir(parents=True)
    _clutch_source_events_df().to_csv(raw_dir / "2099-00_regular_season.csv", index=False)
    pd.DataFrame(_paired_team_rows("0029900001", home_pts=102, away_pts=101)).to_csv(
        team_dir / "2099-00_regular_season.csv", index=False
    )

    player, team = build_clutch_stats_for_season("2099-00", "Regular Season")

    assert player["pts"].sum() == 5
    assert team["pts"].sum() == 5


def test_obsolete_post_action_processed_stats_cannot_be_loaded_or_revalidated(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "data/processed/player_game_clutch_stats"
    folder.mkdir(parents=True)
    fresh = derive_player_game_clutch_stats(_clutch_source_events_df())
    assert fresh.clutch_source.eq("play_by_play_events.pre_action.v2").all()
    old = fresh.assign(clutch_source="play_by_play_events")
    old.to_csv(folder / "2099-00_regular_season.csv", index=False)
    with pytest.raises(ValueError, match="Obsolete"):
        validate_player_game_clutch_stats_df(old)
    with pytest.raises(ValueError, match="Obsolete"):
        load_player_game_clutch_stats_for_seasons(["2099-00"], "Regular Season")


@pytest.mark.parametrize(
    "change",
    [
        {"clutch_source": "play_by_play_events"},
        {"clutch_window": 2},
        {"clutch_time_remaining_start": 301},
        {"clutch_score_margin_max": 6},
    ],
)
def test_prepared_clutch_receipt_requires_the_current_definition(change):
    from nbatools.data.validation.validation_control import validate_raw_coverage

    stats = derive_player_game_clutch_stats(_clutch_source_events_df())
    validate_raw_coverage({"player_game_clutch_stats": stats})
    incompatible = stats.assign(**change)
    with pytest.raises(ValueError, match="Obsolete"):
        validate_raw_coverage({"player_game_clutch_stats": incompatible})
    with pytest.raises(ValueError, match="Obsolete"):
        validate_player_game_clutch_stats_df(incompatible)


def test_prepared_credits_keep_clock_resets_and_identity_separate():
    events = _trusted_normalized_events(
        [
            _source_row(action_number=1, clock="PT05M01.00S", score_home=98),
            _source_row(action_number=2, clock="PT00M12.00S", score_home=98),
            _source_row(action_number=3, clock="PT00M00.00S", score_home=98),
            _source_row(action_number=4, clock="PT05M00.00S", period=5, score_home=100),
            _source_row(action_number=5, clock="PT04M58.00S", period=5, score_home=102),
            _source_row(
                action_number=6,
                clock="PT00M00.00S",
                period=5,
                score_home=102,
                action_type="period",
                sub_type="end",
                team_id=0,
                player_id=0,
            ),
        ]
    )
    events.loc[events.action_number.eq(5), "player_name"] = "J. Tatum"
    for derive in (derive_player_game_clutch_stats, derive_team_game_clutch_stats):
        (row,) = derive(events).itertuples()
        assert (row.clutch_events, row.clutch_seconds, row.pts) == (4, 14, 4)
