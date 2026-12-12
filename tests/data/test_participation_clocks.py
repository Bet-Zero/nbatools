"""Match same-side clock evidence separately from rounded player game logs."""

import pandas as pd
import pytest

from nbatools.data.participation.clocks import _period_witnesses, attach_clocks, report_clocks


def listed(minutes=0, pts=0):
    return pd.DataFrame(
        [
            dict(
                game_id="0022500010",
                game_date=pd.Timestamp("2025-11-01"),
                team_id=1,
                player_id=9,
                minutes=minutes,
                pts=pts,
            )
        ],
        index=[53],
    )


def report(**overrides):
    return pd.DataFrame(
        [
            dict(
                game_id=22500010,
                game_date="2025-11-01",
                team_id=1,
                player_id=9,
                source_minutes=2 / 60,
                participation_state="played",
                source="nba_official_finalbox:20251101_BBBAAA",
            )
            | overrides
        ]
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(game_id=22500011),
        dict(team_id=2),
        dict(player_id=10),
        dict(game_date="2025-11-02"),
        dict(source_minutes=0),
        dict(source_minutes=None),
        dict(source_minutes=1),
        dict(source_minutes=0.1 / 60),
    ],
)
def test_wrong_scope_or_nonpositive_or_unsupported_clock_stays_unknown(change):
    row = report_clocks(listed(), report(**change)).loc[53]
    assert row.participation == "unknown" and pd.isna(row.exact_minutes)


def test_distinct_authority_for_timing_and_appearance():
    person = listed()
    scorer = report_clocks(person, report()).loc[53]
    rotation = report_clocks(
        person,
        report(source_minutes=0.1 / 60, source_comment="PLAYED - NBA GameRotation precise clock"),
    ).loc[53]
    structured = report_clocks(
        person, report(source=f"nba_stats_structured_archive:{'a' * 40}:0022500010")
    ).loc[53]
    assert scorer.participation == rotation.participation == structured.participation == "played"
    assert scorer.exact_minutes == 2 / 60 and rotation.exact_minutes == 0.1 / 60
    assert pd.isna(structured.exact_minutes)
    assert scorer.minutes == rotation.minutes == structured.minutes == 0
    assert "participation" not in person
    dnp = report(participation_state="did_not_play", source_minutes=None)
    assert report_clocks(person, dnp).loc[53, "participation"] == "did_not_play"
    with pytest.raises(ValueError, match="Nonparticipant"):
        report_clocks(listed(pts=1), dnp)


def test_only_consistent_official_periods_can_establish_short_appearance():
    clocks = [
        ("quarter", "1", 1, 1, 13),
        ("quarter", "2", 2, 2, 0),
        ("quarter", "3", 3, 3, 0),
        ("quarter", "4", 4, 4, 0),
        ("half", "first", 1, 2, 13),
        ("half", "second", 3, 4, 0),
    ]
    periods = pd.concat(
        [
            listed(minutes=sec / 60).assign(
                period_family=k, period_value=v, source_start_period=a, source_end_period=b
            )
            for k, v, a, b, sec in clocks
        ],
        ignore_index=True,
    )
    assert len(_period_witnesses(periods)) == 1
    assert _period_witnesses(periods.iloc[:-1]).empty
    assert _period_witnesses(periods.assign(minutes=0)).empty
    assert _period_witnesses(periods.assign(minutes=20)).empty
    with pytest.raises(ValueError, match="Duplicate"):
        _period_witnesses(pd.concat([periods, periods]))
    periods.loc[4, "team_id"] = 2
    assert _period_witnesses(periods).empty


@pytest.mark.needs_data
def test_clock_evidence_agrees_with_source_rows(restored_data):
    raw = restored_data / "raw"
    name = "2025-26_regular_season.csv"
    players = pd.read_csv(
        raw / "player_game_stats" / name, dtype={"game_id": str}, parse_dates=["game_date"]
    )
    result = attach_clocks(players, "2025-26", "Regular Season")
    assert result.game_id.equals(players.game_id)
    assert result.minutes.equals(players.minutes)
    unknown = result[result.participation.eq("unknown")]
    rotation = {
        f.name[:10]
        for f in (raw / "rotation_evidence" / "2025-26_regular_season").glob("*-gamerotation.json")
    }
    expected_unresolved = {
        ("0022500568", 203482),
        ("0022500641", 1628396),
    }
    assert set(zip(unknown.game_id, unknown.player_id)) == {
        k for k in expected_unresolved if k[0] not in rotation
    }
    verified = result[result.game_id.isin(rotation) & result.minutes.eq(0)]
    assert verified.exact_minutes.eq(0).all() and verified.participation.eq("played").all()
    keys = ["game_id", "team_id", "player_id", "game_date"]
    reports = pd.read_csv(
        raw / "player_game_availability" / name, dtype={"game_id": str}, parse_dates=["game_date"]
    )
    reports.game_id = reports.game_id.str.zfill(10)
    exact = result[result.exact_minutes.notna() & ~result.game_id.isin(rotation)].merge(
        reports, on=keys, how="left", validate="one_to_one"
    )
    assert exact.source.str.startswith("nba_official_finalbox:").all()
    assert exact.exact_minutes.sub(exact.source_minutes).abs().lt(1e-8).all()
    assert (exact.exact_minutes * 60).min() == pytest.approx(0.1)
    zeros = result[result.minutes.eq(0) & result.participation.eq("played")]
    kleber = zeros[zeros.player_id.eq(1628467)].merge(reports, on=keys)
    assert dict(zip(kleber.game_id, (kleber.source_minutes * 60).round())) == {
        "0022500855": 1,
        "0022501038": 9,
    }
    # Independent half+overtime check for clocks without whole-game reports.
    others = zeros[~zeros.game_id.isin(reports.game_id) & ~zeros.game_id.isin(rotation)]
    assert len(others) > 40
    periods = pd.read_csv(
        raw / "player_game_period_stats" / name,
        dtype={"game_id": str},
        parse_dates=["game_date"],
        usecols=keys + ["period_family", "minutes"],
    )
    periods.game_id = periods.game_id.str.zfill(10)
    seconds = (
        periods[periods.period_family.ne("quarter")].groupby(keys).minutes.sum() * 60
    ).round()
    assert seconds.reindex(pd.MultiIndex.from_frame(others[keys])).between(1, 59).all()
