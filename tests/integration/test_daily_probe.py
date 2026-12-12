from copy import deepcopy

import pytest

from tools.daily_probe import _check_answer, reference_samples


@pytest.mark.needs_data
def test_daily_reference_samples_use_raw_box_lines_and_opposing_scores(restored_data):
    actual = reference_samples(restored_data)
    historical = actual["historical"]
    assert historical["total"] == 2085
    assert historical["games"] == 79 and historical["wins"] == 55
    if restored_data.name == "qualified-current-core-2026-v2-20261205":
        assert actual["current_blocks"]["total"] == 82
        assert actual["current_blocks"]["games"] == 22
        assert actual["current_record"]["wins"] == 17
        assert actual["current_record"]["losses"] == 5
        assert actual["current_assists"]["total"] == 45


def test_probe_verifies_every_id_qualification_and_answer():
    expected = dict(
        total=216, games=2, wins=1, losses=1, game_ids=["a", "b"], value=0.5, cutoff="2026-12-04"
    )
    response = dict(
        ok=True,
        result=dict(
            generation="current",
            complete=True,
            cutoff=expected["cutoff"],
            matched=dict(total=216, games=2, wins=1, losses=1, totals={"tov": None}),
            rows=[dict(team_id=1610612747, game_ids=["b", "a"], value=0.5)],
        ),
    )
    assert _check_answer(response, expected, "current_record", "current") == expected
    for path, wrong in (
        (("complete",), 1),
        (("generation",), "old"),
        (("matched", "totals", "tov"), 0),
        (("matched", "wins"), True),
        (("rows", 0, "game_ids"), ["a", "a"]),
        (("rows", 0, "value"), 1),
        (("rows", 0, "team_id"), 1610612748),
    ):
        document = deepcopy(response)
        target = document["result"]
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = wrong
        with pytest.raises(ValueError, match="Served answer"):
            _check_answer(document, expected, "current_record", "current")
