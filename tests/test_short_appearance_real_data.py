"""The published 2025–26 Lakers split, checked against source game IDs."""

import pytest

from nbatools.query_service import execute_natural_query

pytestmark = [pytest.mark.needs_data, pytest.mark.query]


@pytest.mark.parametrize(
    ("mode", "wins", "losses"),
    [("with", 20, 23), ("without", 33, 6)],
)
def test_kleber_lakers_record_includes_both_short_appearances(mode, wins, losses):
    result = execute_natural_query(f"Lakers record {mode} Maxi Kleber in 2025-26")
    assert result.result_status == "ok"
    sections = result.result.to_dict()["sections"]
    row = sections["summary"][0]
    assert (row["wins"], row["losses"], row["games"]) == (wins, losses, wins + losses)
    games = {int(row["game_id"]): row["wl"] for row in sections["game_log"]}
    assert len(games) == wins + losses
    for game in (22500855, 22501038):
        assert games.get(game) == ("L" if mode == "with" else None)
