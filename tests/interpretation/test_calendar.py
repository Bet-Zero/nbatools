"""Meaning checks for dates, inclusive ranges and relative games versus days."""

from datetime import date

import pytest

from nbatools.data.seasons import request_calendar
from nbatools.interpretation import Clarification, Unsupported, interpret, translate


def parse(text):
    with request_calendar(date(2026, 12, 12)):
        return translate("Luka total points " + text, resolver={"luka": 1}.get)


@pytest.mark.parametrize(
    ("phrase", "start", "end", "season"),
    [
        ("today", "2026-12-12", "2026-12-12", "2026-27"),
        ("yesterday", "2026-12-11", "2026-12-11", "2026-27"),
        ("over the last ten days", "2026-12-03", "2026-12-12", "2026-27"),
        ("in the past two weeks", "2026-11-29", "2026-12-12", "2026-27"),
        ("last month", "2026-11-01", "2026-11-30", "2026-27"),
        ("this week", "2026-12-07", "2026-12-12", "2026-27"),
        ("in Feb. in 2023-24", "2024-02-01", "2024-02-29", "2023-24"),
        ("in March 2025", "2025-03-01", "2025-03-31", "2024-25"),
        ("on 12/4/2026", "2026-12-04", "2026-12-04", "2026-27"),
        ("on 2026-12-04", "2026-12-04", "2026-12-04", "2026-27"),
        ("through December 4, 2026", None, "2026-12-04", "2026-27"),
        ("before December 4th 2026", None, "2026-12-03", "2026-27"),
        ("in 2023–24 after Jan 1, 2024", "2024-01-02", None, "2023-24"),
        ("between October 21 and December 4, 2025", "2025-10-21", "2025-12-04", "2025-26"),
        ("from November to January 2024", "2023-11-01", "2024-01-31", "2023-24"),
    ],
)
def test_exact_calendar_scope(phrase, start, end, season):
    result = parse(phrase)
    assert result.start_date == (date.fromisoformat(start) if start else None)
    assert result.end_date == (date.fromisoformat(end) if end else None)
    assert result.season == season and result.end_season is None and result.steps == ()


def test_delayed_2019_20_season_covers_the_restart_and_finals():
    august = parse("in August 2020")
    assert august.season == "2019-20" and august == parse("in 2019-20 in August")
    finals = parse("in the playoffs in October 2020")
    assert finals.season == "2019-20" and finals.end_season is None
    assert finals == parse("in the 2019-20 playoffs in October")
    assert parse("in 2019-20 in October").start_date == date(2019, 10, 1)
    assert parse("in the playoffs between August 17 and October 11 2020").start_date == date(
        2020, 8, 17
    )
    assert parse("from October 2020 through December 2020").end_season == "2020-21"
    assert parse("in August 2021").season == "2021-22"
    with request_calendar(date(2020, 10, 11)):
        assert parse("in the playoffs today").season == "2019-20"


def test_recent_games_apply_after_date_scope():
    result = parse("in his last 5 games in 2025–26 through January 1, 2026")
    assert result.season == "2025-26" and result.start_date is None
    assert result.end_date == date(2026, 1, 1) and result.steps[0].last == 5


@pytest.mark.parametrize(
    ("phrase", "first", "last"),
    [
        ("from 2020–21 through 2023–24", "2020-21", "2023-24"),
        ("between 2021–22 and 2024–25", "2021-22", "2024-25"),
        ("since 2020", "2020-21", "2026-27"),
        ("in the last five seasons", "2022-23", "2026-27"),
        ("career", "1996-97", "2026-27"),
        ("all-time in the playoffs", "1996-97", "2025-26"),
        ("in the playoffs this season", "2026-27", None),
        ("since 2024-01-01", "2023-24", "2026-27"),
        ("from Jan 1, 2024 through March 2025", "2023-24", "2024-25"),
    ],
)
def test_seasons_and_ranges(phrase, first, last):
    result = parse(phrase)
    assert (result.season, result.end_season) == (first, last)


def test_calendar_replay_keeps_explicit_days_and_moves_relative_dates():
    explicit = parse("through December 4, 2026")
    with request_calendar(date(2027, 1, 1)):
        assert explicit == parse("through December 4, 2026")
        assert parse("yesterday").start_date == date(2026, 12, 31)
        assert parse("last month").start_date == date(2026, 12, 1)
        _, notes = interpret("career points leaders", resolver=lambda _: None)
        assert any("1996-97" in n for n in notes)


@pytest.mark.parametrize(
    "words",
    [
        "in the last zero days",
        "between January 2026 and November 2025",
        "yesterday and today",
        "in both January and December",
        "in 2025-26 on January 12, 2023",
        "on 2025-02-29",
        "this season and last season",
        "in the 2024-26 season",
    ],
)
def test_non_contiguous_or_invalid_calendar_scope(words):
    with pytest.raises((Clarification, Unsupported)):
        parse(words)


def test_unspecified_year_uses_the_competition_scope_without_losing_repeated_months():
    q = parse("in the playoffs in May")
    assert q.season == "2025-26" and q.start_date == date(2026, 5, 1)
    q = parse("since January 2020 in the playoffs")
    assert q.start_date == date(2020, 1, 1) and q.end_season == "2025-26" and q.end_date is None
    q = parse("since January")
    assert q.start_date == date(2026, 1, 1) and q.end_season == "2026-27"
    q = parse("in May in the last 2 seasons")
    assert (q.season, q.end_season) == ("2025-26", "2026-27")
    assert q.steps[0].field == "calendar_month" and q.steps[0].value == "May"
    with pytest.raises(Clarification):
        parse("in May through June in the last 2 seasons")


def test_single_season_records_rank_the_subject_season():
    with request_calendar(date(2026, 12, 12)):
        q = translate("Who had the most assists in a season since 2015?", resolver=lambda _: None)
        assert q.season == "2015-16" and q.end_season == "2026-27"
        assert q.groups == ("player", "season") and q.calculation == "total"
        q = translate("Luka's highest PPG season", resolver={"luka": 1}.get)
        assert q.season == "1996-97" and q.end_season == "2026-27"
        assert q.groups == ("player", "season") and q.calculation == "average" and q.limit == 1
        q = translate("Top 3 seasons by total rebounds since 2023–24", resolver=lambda _: None)
        assert q.groups == ("player", "season") and q.rank == "desc" and q.limit == 3
        q = translate("Luka career highs in points", resolver={"luka": 1}.get)
        assert q.groups == ("player", "game") and q.limit == 1
        with pytest.raises(Clarification):
            translate("Luka best scoring season", resolver={"luka": 1}.get)


def test_open_calendar_boundaries_share_the_same_end_season():
    after = parse("after December 31, 2025")
    assert after == parse("since January 1, 2026")
    assert after.start_date == date(2026, 1, 1) and after.end_season == "2026-27"
    assert parse("after January") == parse("since February 2026")
    assert parse("after January 2024 in the playoffs").end_season == "2025-26"
    scoped = parse("in 2025-26 after December 31, 2025")
    assert scoped == parse("in 2025-26 since January 1, 2026")
    assert scoped.season == "2025-26" and scoped.end_season is None
