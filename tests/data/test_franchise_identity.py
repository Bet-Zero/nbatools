"""Current franchise IDs include previous cities. Historical abbreviations remain exact."""

from __future__ import annotations

import pandas as pd

from nbatools.data.identity.franchise import franchise_caveat, franchise_team_id, team_value_mask
from nbatools.statistics.opponents import build_opponent_mask

OKC, BKN, MEM = 1610612760, 1610612751, 1610612763


def _rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # team, name, id, opponent, opponent id
            ("SEA", "Seattle SuperSonics", OKC, "NJN", BKN),
            ("OKC", "Oklahoma City Thunder", OKC, "BKN", BKN),
            ("NJN", "New Jersey Nets", BKN, "SEA", OKC),
            ("VAN", "Vancouver Grizzlies", MEM, "SEA", OKC),
            ("MEM", "Memphis Grizzlies", MEM, "OKC", OKC),
        ],
        columns=["team_abbr", "team_name", "team_id", "opponent_team_abbr", "opponent_team_id"],
    ).assign(opponent_team_name="")


def test_current_abbreviation_names_the_franchise_id():
    assert franchise_team_id("OKC") == OKC
    assert franchise_team_id("bkn") == BKN
    # A historical abbreviation names only its own era.
    assert franchise_team_id("SEA") is None
    assert franchise_team_id("Oklahoma City Thunder") is None


def test_team_mask_keeps_earlier_names_of_the_franchise():
    rows = _rows()
    assert rows[team_value_mask(rows, "OKC")]["team_abbr"].tolist() == ["SEA", "OKC"]
    assert rows[team_value_mask(rows, "MEM")]["team_abbr"].tolist() == ["VAN", "MEM"]
    # "SEA" alone stays the Seattle era.
    assert rows[team_value_mask(rows, "SEA")]["team_abbr"].tolist() == ["SEA"]


def test_opponent_masks_keep_earlier_names():
    rows = _rows()
    by_prefix = rows[team_value_mask(rows, "OKC", prefix="opponent_")]
    assert by_prefix["team_abbr"].tolist() == ["NJN", "VAN", "MEM"]
    shared = rows[build_opponent_mask(rows, "OKC")]
    assert shared["team_abbr"].tolist() == ["NJN", "VAN", "MEM"]
    assert rows[build_opponent_mask(rows, ["BKN"])]["team_abbr"].tolist() == ["SEA", "OKC"]


def test_caveat_names_the_earlier_seasons():
    rows = _rows()
    assert franchise_caveat(rows[team_value_mask(rows, "OKC")], "OKC") == (
        "includes the franchise's seasons as the Seattle SuperSonics"
    )
    assert franchise_caveat(rows[team_value_mask(rows, "SEA")], "SEA") is None


def test_name_by_latest_franchise_merges_earlier_names():
    from nbatools.data.identity.franchise import name_by_latest_franchise

    rows = _rows().assign(
        season=["2007-08", "2008-09", "2011-12", "2000-01", "2001-02"],
        game_date=["2008-01-01", "2009-01-01", "2012-01-01", "2001-01-01", "2002-01-01"],
    )
    named = name_by_latest_franchise(rows)
    assert named["team_abbr"].tolist() == ["OKC", "OKC", "NJN", "MEM", "MEM"]
    assert named["team_name"].tolist()[:2] == ["Oklahoma City Thunder"] * 2
    # A frame without team ids is left as it is.
    assert name_by_latest_franchise(rows.drop(columns="team_id")).equals(
        rows.drop(columns="team_id")
    )
