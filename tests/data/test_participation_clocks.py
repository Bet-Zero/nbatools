"""Match same-side clock evidence separately from rounded player game logs."""

import pandas as pd
import pytest

from nbatools.data.participation.clocks import _period_witnesses, attach_clocks, report_clocks
from nbatools.data.participation.observations import box_nonparticipants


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


def test_listed_nonparticipants_only_extend_a_matching_box():
    players = listed(20).assign(team_abbr="AAA", participation="played")
    missing = report(
        participation_state="did_not_play", player_id=10, source_minutes=None, player_name="X"
    )
    assert box_nonparticipants(players, missing) == {1: {10: ("X", "did_not_play")}}
    for comment, state in [
        ("INACTIVE - BoxScoreSummaryV2 explicit listed row", "inactive"),
        ("DND - report", "did_not_dress"),
        ("NWT", "not_with_team"),
        ("Unverified inactive", "did_not_play"),
    ]:
        rows = missing.assign(source_comment=comment)
        assert box_nonparticipants(players, rows) == {1: {10: ("X", state)}}
    assert not box_nonparticipants(players, missing.assign(game_id=22500000))
    assert not box_nonparticipants(players, missing.assign(participation_state="unknown"))
    assert not box_nonparticipants(
        players.assign(participation="did_not_play"), missing.assign(player_id=9)
    )
    for invalid in [
        missing.assign(player_id=9),
        missing.assign(team_id=2),
        missing.assign(team_abbr="BBB"),
        missing.assign(game_date="2025-11-02"),
        missing.assign(source_minutes=1),
        missing.assign(player_name=None),
        pd.concat([missing, missing]),
    ]:
        with pytest.raises(ValueError):
            box_nonparticipants(players, invalid)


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


@pytest.mark.needs_data
def test_playoff_appearances_require_independent_clocks_when_periods_repeat(restored_data):
    import json
    from hashlib import sha256

    raw = restored_data / "raw"
    name = "2024-25_playoffs.csv"
    players = pd.read_csv(
        raw / "player_game_stats" / name, dtype={"game_id": str}, parse_dates=["game_date"]
    )
    players["game_id"] = players.game_id.str.zfill(10)
    keys = ["game_id", "team_id", "player_id"]
    zeros = players.loc[players.minutes.eq(0), keys]
    assert len(zeros) == 11 and zeros.game_id.nunique() == 9
    periods = pd.read_csv(raw / "player_game_period_stats" / name, dtype={"game_id": str})
    periods["game_id"] = periods.game_id.str.zfill(10)
    # This historical acquisition duplicated the same duration in mutually
    # exclusive windows. A positive number there cannot qualify an appearance.
    repeated = periods.merge(zeros, on=keys).groupby(keys).minutes
    assert len(repeated) == 11 and repeated.size().eq(7).all() and repeated.nunique().eq(1).all()
    result = attach_clocks(players, "2024-25", "Playoffs")
    selected = result.merge(zeros, on=keys, validate="one_to_one")
    assert selected.exact_minutes.isna().all()
    reports = raw / "player_game_availability" / name
    if not reports.exists():
        assert selected.participation.eq("unknown").all()
        return

    # Check the separate qualification against each retained Traditional V3
    # packet directly, not just the derived participation column.
    coverage = pd.read_csv(reports, dtype={"game_id": str})
    coverage["game_id"] = coverage.game_id.str.zfill(10)
    folder = raw / "player_game_availability_sources"

    def source(digest, suffix):
        assert len(digest) == 64 and bytes.fromhex(digest)
        payload = (folder / f"{digest}{suffix}").read_bytes()
        assert sha256(payload).hexdigest() == digest
        return json.loads(payload)

    joined = selected.merge(coverage[[*keys, "source_sha256"]], on=keys, validate="one_to_one")
    assert len(joined) == 11
    for row in joined.itertuples():
        packet = source(row.source_sha256, ".structured.json")
        ref = packet["sources"]["boxscoretraditionalv3"]
        box = source(ref["sha256"], ".json")["boxScoreTraditional"]
        assert int(box["gameId"]) == int(row.game_id) == packet["game_id"]
        (person,) = [
            p
            for side in ("homeTeam", "awayTeam")
            if box[side]["teamId"] == row.team_id
            for p in box[side]["players"]
            if p["personId"] == row.player_id
        ]
        minutes, seconds = map(int, person["statistics"]["minutes"].split(":"))
        assert minutes == 0 and 1 <= seconds <= 59 and row.participation == "played"


def test_current_player_log_needs_a_matching_clock_on_both_sides():
    from nbatools.data.ratings import precise_player_clocks

    values = [48.0, 48, 48, 48, 33, 15, 0] + [48] * 5
    frame = pd.DataFrame(
        dict(
            game_id="g",
            team_id=[1] * 7 + [2] * 5,
            reported_minutes=values,
            minutes=values,
            exact_minutes=float("nan"),
            elapsed=48,
        )
    )
    frame.loc[0, "exact_minutes"] = 47 + 59 / 60
    matched, changed = precise_player_clocks(frame)
    assert changed and matched.loc[0, "minutes"] == frame.loc[0, "exact_minutes"]
    assert matched.loc[5, "exact_minutes"] == 15
    assert pd.isna(matched.loc[6, "exact_minutes"])
    assert pd.isna(frame.loc[5, "exact_minutes"])
    for value in (47.9, 47.99999):
        inconsistent = frame.copy()
        inconsistent.loc[11, "reported_minutes"] = value
        unchanged, changed = precise_player_clocks(inconsistent)
        assert not changed and unchanged.exact_minutes.isna().sum() == len(frame) - 1
