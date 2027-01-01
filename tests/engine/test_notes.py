"""Explanations retain their meaning across independent wording releases."""

import copy
import json

from nbatools.notes import Note, note_info, without_default_season


def test_annotations_are_positional_and_independent_of_wording():
    expected = [
        {"code": "excluded_conditions", "count": 2},
        None,
        {"code": "no_appearance", "player_id": 7},
    ]
    for message in ("Two exclusions.", "We could not verify two games."):
        notes = [
            Note("excluded_conditions", message, count=2),
            "More context.",
            Note("no_appearance", "No games.", player_id=7),
        ]
        assert json.loads(json.dumps(notes)) == [message, "More context.", "No games."]
        assert note_info(copy.deepcopy(notes)) == expected


def test_missing_group_attributes_retain_the_dimension_and_number_separately():
    import pandas as pd

    from nbatools.engine.models import PlayerGameRequest
    from nbatools.engine.qualification import eligible_rows
    from nbatools.engine.selection import Selection

    query = PlayerGameRequest.model_validate(
        dict(
            season="2025-26",
            season_type="Regular Season",
            subject="player",
            metric="pts",
            calculation="average",
            group_by="position",
        )
    )
    rows = pd.DataFrame(
        dict(player_id=[4, 4, 5], game_id=["a", "b", "c"], position=["F", None, None])
    )
    selection = Selection(rows)
    chosen = eligible_rows(query, rows, selection)
    assert chosen.game_id.tolist() == ["a"]
    assert selection.excluded == 2
    assert note_info(selection.notes) == [{"code": "excluded_group", "key": "position", "count": 2}]


def test_missing_box_identity_survives_copy_changes_without_guessing_from_text(monkeypatch):
    from nbatools.data.player_games import CoverageGap
    from nbatools.http import search

    request = dict(
        season="2025-26",
        season_type="Regular Season",
        subject="player",
        metric="ast",
        calculation="average",
        group_by="player",
    )

    def execute(message):
        def unavailable(page):
            raise CoverageGap(message)

        monkeypatch.setattr(search, "_serve_page", unavailable)
        status, data = search.run_search("/structured-query", {"request": request})
        assert (
            status == 422 and data["error"] == "missing_evidence" and data["detail"] == str(message)
        )
        return data["problem"]

    for subject in ("player", "team"):
        assert execute(Note("missing_boxes", "Different wording", key=subject)) == {
            "kind": "evidence",
            "missing_boxes": subject,
        }
    assert execute("No boxes for selected player IDs in this season and competition.") == {
        "kind": "evidence"
    }
    assert execute(Note("other", "Unavailable.", key="team")) == {"kind": "evidence"}
    assert execute(Note("missing_boxes", "Unavailable.", key="group")) == {"kind": "evidence"}


def test_rescoping_preserves_unrelated_messages_even_after_a_copy_change():
    unrelated = "Default season: still applies to the reference only."
    keep = Note("default_regular", "Default season type: regular season.")
    notes = [unrelated, Note("default_season", "Used the current year."), keep]
    assert without_default_season(notes) == [unrelated, keep]
    assert note_info(without_default_season(notes)) == [None, {"code": "default_regular"}]


def test_combined_club_samples_keep_the_explanation_and_identify_its_basis():
    from datetime import date

    from nbatools.data.seasons import request_calendar
    from nbatools.interpretation import interpret

    with request_calendar(date(2026, 12, 25)):
        for question, method, average in (
            ("Lakers bench points 2025-26", "combined_appearances", "team_average"),
            ("Lakers assists allowed 2025-26", "opponent_box", "allowed_average"),
            ("Lakers bench FG% min 500 attempts 2025-26", "combined_appearances", None),
        ):
            _, notes = interpret(question, resolver=lambda _: None)
            details = note_info(notes)
            assert len(details) == len(notes)
            assert {"code": method} in details
            if average:
                assert {"code": average} in details
            else:
                assert not any(d and d["code"].endswith("_average") for d in details)
            assert json.loads(json.dumps(notes)) == list(notes)


def test_scope_explanations_keep_their_codes_from_resolution():
    from nbatools.interpretation import interpret

    for query, code, previous_text in [
        (
            "Top 5 players by Q4 eFG% in wins after losing the third quarter, minimum 32 attempts in 2025-26",
            "period_link",
            "Match the qualifying team and game before calculating the selected period.",
        ),
        (
            "Who averaged a triple-double in 2023-24 minimum 20 games?",
            "qualifications",
            "At least 10 per game in three of points, rebounds, assists, steals and blocks, across at least 20 qualifying appearances.",
        ),
    ]:
        _, notes = interpret(query)
        # Existing clients and files see exactly the same text.
        assert note_info(notes)[notes.index(previous_text)] == {"code": code}
