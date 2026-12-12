"""The Core-1 acceptance view scores against fixed expectations, never the run itself."""

import copy
import json

import pytest

from tools import core1_acceptance_view as view

SPEC = json.loads(view.MAP.read_bytes())
REGISTRY = json.loads((view.ROOT / ".github/data-publication-packages.json").read_bytes())


def test_map_covers_all_46_original_questions_once():
    original = json.loads((view.ROOT / SPEC["original46_source"]).read_bytes())["node_ids"]
    assert [e["id"] for e in SPEC["k08"]] == list(range(1, 47))
    assert [e["original_node_id"] for e in SPEC["k08"]] == original
    assert {e["expect"] for e in SPEC["k08"]} == {"pass", "live"}
    assert sum(len(e["queries"]) for e in SPEC["k08"]) == 49
    assert sorted(SPEC["groups"]) == [f"K{n:02d}" for n in range(1, 13)]
    for key, group in SPEC["groups"].items():
        assert bool(group["tests"]) is (key != "K08")
        for path in group["tests"]:
            assert (view.ROOT / path).is_file()


def test_answer_expectations_are_the_audited_live_checks():
    live = {
        c["query"]: c
        for name in ("participation-2025-durant-v1", "lakers-team-appearances-2025-v1")
        for c in REGISTRY["packages"][name]["deployed_checks"]
    }
    # Original wordings that reuse one specific audited live check.
    aliases = {
        "how many games did Tatum miss in 2024-25": (
            "how many games did Jayson Tatum miss in 2024-25"
        ),
        "Thunder record without Durant in 2007-08": (
            "Seattle SuperSonics record without Kevin Durant in 2007-08"
        ),
        "Lakers record without Davis": "Lakers record without Davis in 2025-26",
    }
    used = 0
    for entry in SPEC["k08"]:
        check = entry.get("check", {})
        for case in check.get("cases", []) if check.get("kind") == "answers" else []:
            assert case["query"] in entry["queries"]
            source = live[aliases.get(case["query"], case["query"])]
            assert dict(case, query=source["query"]) == source
            used += 1
        if "rest_count_case" in check:
            assert live[check["rest_count_case"]["query"]] == check["rest_count_case"]
    assert used == 7


def test_independent_oracle_is_pinned():
    cases = view._oracle_cases(SPEC["independent_oracle"])
    oracle_ids = [
        e["id"] for e in SPEC["k08"] if e.get("check", {}).get("kind") == "independent_oracle"
    ]
    assert sorted(cases) == oracle_ids == [7, 8, 23, 24, 25, 30, 31, 32, 41]
    damaged = dict(SPEC["independent_oracle"], sha256="0" * 64)
    with pytest.raises(ValueError):
        view._oracle_cases(damaged)


class _Client:
    def __init__(self, bodies):
        self.bodies = bodies

    def __call__(self, query):
        return self.bodies[query]


def _record(games, wins, losses, pts):
    return dict(
        result_status="ok",
        result_reason=None,
        route="team_record",
        result=dict(
            sections=dict(
                summary=[
                    dict(
                        team_name="Los Angeles Lakers",
                        season_start="2025-26",
                        season_end="2025-26",
                        season_type="Regular Season",
                        games=games,
                        wins=wins,
                        losses=losses,
                        pts_avg=pts,
                    )
                ]
            )
        ),
    )


def _entry(ordinal):
    return copy.deepcopy(next(e for e in SPEC["k08"] if e["id"] == ordinal))


def test_matching_answer_passes_and_changed_answer_is_a_software_failure():
    entry = _entry(35)
    good = _Client({"Lakers record without Reaves": _record(31, 17, 14, 114.419)})
    assert view._k08(entry, good, {}, [])["verdict"] == view.PASS
    bad = _Client({"Lakers record without Reaves": _record(31, 18, 13, 114.419)})
    row = view._k08(entry, bad, {}, [])
    assert row["verdict"] == view.FAIL and row["problems"]


def test_refusal_is_missing_data_but_a_numeric_answer_is_a_failure():
    query = "A question that still needs more evidence"
    entry = dict(id=1, queries=[query], expect="missing_data", reason="Missing evidence")
    refused = dict(result_status="no_result", result_reason="filter_not_supported", result={})
    assert view._k08(entry, _Client({query: refused}), {}, [])["verdict"] == view.MISSING
    invented = _Client({query: _record(5, 3, 2, 110.0)})
    assert view._k08(entry, invented, {}, [])["verdict"] == view.FAIL
    # "No games" is also a claim about absence, so it is not an honest refusal.
    empty = dict(result_status="no_result", result_reason="no_match", result={})
    assert view._k08(entry, _Client({query: empty}), {}, [])["verdict"] == view.FAIL


def test_lakers_record_preserves_selected_team_scope_and_actor():
    entry = _entry(33)
    body = _record(82, 53, 29, 116.341)
    body["result"]["metadata"] = {"participation_scope": "team", "without_player": "Anthony Davis"}
    client = _Client({"Lakers record without Davis": body})
    assert view._k08(entry, client, {}, [])["verdict"] == view.PASS
    body["result"]["metadata"]["participation_scope"] = "rostered"
    assert view._k08(entry, client, {}, [])["verdict"] == view.FAIL
    body["result"]["metadata"] = {"participation_scope": "team"}
    assert view._k08(entry, client, {}, [])["verdict"] == view.FAIL


def test_empty_lakers_rest_query_preserves_canonical_actor_and_reported_reason():
    entry = _entry(18)
    check = entry["check"]
    record = {
        "route": "team_record",
        "result_status": "no_result",
        "result_reason": "no_match",
        "result": {
            "metadata": {"without_player": "Luka Dončić", "without_player_reason": "reported_rest"},
            "sections": {},
        },
    }
    rest = {
        "result_status": "ok",
        "route": "game_finder",
        "result": {"sections": {"count": [{"count": 0}]}},
    }
    client = _Client({entry["queries"][0]: record, check["rest_count_case"]["query"]: rest})
    assert view._k08(entry, client, {}, [])["verdict"] == view.PASS
    record["result"]["metadata"]["without_player_reason"] = None
    assert view._k08(entry, client, {}, [])["verdict"] == view.FAIL


def test_original_tatum_union_requires_both_opponents_and_the_opponent_role():
    entry = _entry(26)
    assert entry["original_query"] == "Lakers record vs Celtics and Knicks without Tatum"
    samples = SPEC["box_score_expectations"]["samples"]
    bodies = {}
    for question, scope in [(entry["queries"][0], "opponent"), (entry["original_query"], "team")]:
        body = _record(4, 1, 3, 101.0)
        body["result"]["metadata"] = dict(
            team="LAL",
            opponents=["BOS", "NYK"],
            participation_scope=scope,
            without_player="Jayson Tatum",
            season="2025-26",
        )
        body["result"]["sections"]["game_log"] = [
            {"game_id": game} for game in (22500338, 22500708, 22500823, 22500922)
        ]
        bodies[question] = body
    client = _Client(bodies)
    assert view._k08(entry, client, {}, [], box_samples=samples)["verdict"] == view.PASS
    bodies[entry["queries"][0]]["result"]["metadata"]["opponents"] = ["BOS"]
    assert view._k08(entry, client, {}, [], box_samples=samples)["verdict"] == view.FAIL


def test_a_skipped_or_absent_verifier_never_counts_as_passing():
    assert view._verdict_from_counts(dict(passed=3, failed=0, skipped=0)) == view.PASS
    assert view._verdict_from_counts(dict(passed=3, failed=0, skipped=1)) == view.FAIL
    assert view._verdict_from_counts(dict(passed=0, failed=0, skipped=0)) == view.FAIL
    entry = _entry(45)
    assert view._k08(entry, _Client({}), {}, [])["verdict"] == view.FAIL


def test_junit_matching_is_exact_per_module_and_node():
    results = [
        ("", "tests.test_c2_franchise_identity_real_data", "test_x", "failed"),
        ("", "tests.test_c2_franchise_identity", "test_x", "passed"),
        ("", "tests.test_record_queries.TestBuildTeamRecordResult", "test_y", "passed"),
        ("", "tests.test_record_queries.Other", "test_y", "failed"),
    ]
    assert view._tally(results, "tests/test_c2_franchise_identity.py::test_x") == dict(
        passed=1, failed=0, skipped=0
    )
    assert view._tally(results, "tests/test_c2_franchise_identity.py") == dict(
        passed=1, failed=0, skipped=0
    )
    node = "tests/test_record_queries.py::TestBuildTeamRecordResult::test_y"
    assert view._tally(results, node) == dict(passed=1, failed=0, skipped=0)


@pytest.mark.needs_data
@pytest.mark.query
def test_original_davis_and_tatum_samples_from_published_box_scores():
    from nbatools.api_handlers import natural_query_payload

    samples = SPEC["box_score_expectations"]["samples"]
    for entry in SPEC["k08"]:
        if entry.get("check", {}).get("kind") != "box_score":
            continue
        score = view._k08(
            entry,
            natural_query_payload,
            {},
            [],
            season=SPEC["historical_season"],
            box_samples=samples,
        )
        assert score["verdict"] in {view.PASS, view.LIVE}, score


@pytest.mark.needs_data
@pytest.mark.query
@pytest.mark.served_seasons
def test_literal_current_variants_use_the_published_current_sample():
    from datetime import date

    from nbatools.api_handlers import natural_query_payload
    from nbatools.commands._seasons import request_calendar
    from nbatools.data_source import data_read_csv

    season = "2026-27"
    suffix = f"{season}_regular_season.csv"
    players = data_read_csv(f"raw/player_game_stats/{suffix}")
    teams = data_read_csv(f"raw/team_game_stats/{suffix}")
    lebron = players.loc[players.player_id.eq(2544)]
    davis = players.loc[players.player_id.eq(203076)]
    lakers = teams.loc[teams.team_abbr.eq("LAL")]
    sixers = teams.loc[teams.team_abbr.eq("PHI")]
    assert set(lebron.team_abbr) == {"PHI"} and set(davis.team_abbr) == {"WAS"}
    assert (lebron.game_date.min(), lebron.game_date.max()) == (
        sixers.game_date.min(),
        sixers.game_date.max(),
    )
    missed = sixers.loc[~sixers.game_id.isin(lebron.game_id)]
    through = str(teams.game_date.max())[:10]

    for case_id in (4, 5, 19, 38, 40):
        question = _entry(case_id)["queries"][0]
        with request_calendar(date(2026, 12, 12)):
            body = natural_query_payload(question)
        assert body["result_status"] == "ok", body["result"]["notes"]
        metadata, sections = (body["result"][key] for key in ("metadata", "sections"))
        assert metadata["season"] == season and metadata["current_through"] == through
        if case_id == 5:
            assert sections["count"] == [{"count": len(missed)}]
            assert {int(row["game_id"]) for row in sections["finder"]} == set(missed.game_id)
        else:
            assert metadata["without_player"] == "Anthony Davis"
            sample = lakers if case_id in (4, 40) else lebron
            assert {int(row["game_id"]) for row in sections["game_log"]} == set(sample.game_id)
            (summary,) = sections["summary"]
            assert summary["games"] == len(sample)
            assert summary["pts_avg"] == pytest.approx(sample.pts.mean(), abs=0.001)
