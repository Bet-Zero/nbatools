"""Controlled roles/coverage, not NBA membership or season evidence."""

import copy
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from nbatools.commands import _team_appearances as appearances
from nbatools.commands.pipeline.team_appearance_coverage import (
    qualify_retained_appearances,
    validate_complete_appearance_proof,
)
from tests.test_data_source import FakeR2Client, _configure_r2, published_generation_objects
from tests.test_qualified_played_pair import pair_sample as _pair_sample
from tests.test_structured_participation import run
from tests.test_structured_participation import source as _source

source = _source
pair_sample = _pair_sample
pytestmark = pytest.mark.engine


@pytest.mark.parametrize(
    "tail",
    [
        "Stephen Curry or LeBron James",
        "Stephen Curry unless LeBron James plays",
        "Stephen Curry during the first quarter",
        "Stephen Curry and LeBron James and Kevin Durant",
    ],
)
def test_unread_player_clause_cannot_clear_an_existing_boundary(tail):
    from nbatools.commands._team_participation_query import apply_team_participation_scope

    parsed = {
        "route": "team_record",
        "route_kwargs": {"unsupported_filters": ["unresolved_player_availability"]},
    }
    out = apply_team_participation_scope(f"Cavaliers record without {tail} in 2024-25", parsed)
    assert "unresolved_player_availability" in out["route_kwargs"]["unsupported_filters"]


def test_complete_name_clause_can_resolve_globally_without_presumed_membership():
    from nbatools.commands._team_participation_query import apply_team_participation_scope

    parsed = {
        "route": "team_record",
        "route_kwargs": {"unsupported_filters": ["unresolved_player_availability"]},
    }
    out = apply_team_participation_scope(
        "Cavaliers record without Stephen Curry in 2024-25", parsed
    )
    assert out["route_kwargs"]["without_player"] == "Stephen Curry"
    assert "unsupported_filters" not in out["route_kwargs"]


def test_single_catalog_surname_does_not_override_unresolved_team_context(monkeypatch):
    from types import SimpleNamespace

    from nbatools.commands import _team_participation_query as scope

    monkeypatch.setattr(
        scope,
        "resolve_player",
        lambda _: SimpleNamespace(resolved="John Smith", source="last_name"),
    )
    parsed = {
        "route": "team_record",
        "route_kwargs": {"unsupported_filters": ["unresolved_player_availability"]},
    }
    out = scope.apply_team_participation_scope("Cavaliers record without Smith in 2024-25", parsed)
    assert out["route_kwargs"]["unsupported_filters"] == ["unresolved_player_availability"]


@pytest.mark.parametrize(
    "clause,accepted",
    [
        ("without Davis in 2025-26", True),
        ("w/o Davis in 2025-26", True),
        ("without Davis or Smith in 2025-26", False),
        ("except without Davis in 2025-26", False),
        ("without Davis while rostered in 2025-26", False),
        ("without Davis anywhere in the game in 2025-26", False),
    ],
)
def test_contextual_name_requires_a_consumed_team_appearance_clause(monkeypatch, clause, accepted):
    from nbatools.commands._team_participation_query import apply_team_participation_scope
    from nbatools.commands.entity_resolution import ResolutionResult

    def resolve(name, team, season, kind):
        assert (name, team, season, kind) == ("davis", "LAL", "2025-26", "Regular Season")
        return ResolutionResult(resolved="First Davis", confidence="confident")

    monkeypatch.setattr(appearances, "resolve_complete_team_actor", resolve)
    parsed = {
        "route": "team_record",
        "route_kwargs": {
            "team": "LAL",
            "season": "2025-26",
            "unresolved_availability_player": "davis",
            "unsupported_filters": ["unresolved_player_availability"],
        },
        "entity_ambiguity": {"type": "player", "candidates": ["First Davis", "Second Davis"]},
    }
    apply_team_participation_scope(f"Lakers record {clause}", parsed)
    if accepted:
        assert parsed["entity_ambiguity"] is None
        assert parsed["route_kwargs"]["without_player"] == "First Davis"
        assert parsed["route_kwargs"]["participation_scope"] == "team"
        assert "unsupported_filters" not in parsed["route_kwargs"]
    else:
        assert parsed["entity_ambiguity"]
        assert not parsed["route_kwargs"].get("without_player")
        assert parsed["route_kwargs"]["unsupported_filters"]


@pytest.mark.parametrize(
    "played,listed,covered,expected",
    [
        (set(), [], True, "Former Davis"),
        ({11}, [], True, "Recent Davis"),
        (set(), [11], True, "Recent Davis"),
        ({11}, [12], True, ["Other Davis", "Recent Davis"]),
        (set(), [], False, None),
    ],
)
def test_complete_team_name_context_keeps_missing_and_multiple_matches_unresolved(
    monkeypatch, played, listed, covered, expected
):
    from nbatools.commands import _teammate_resolution, data_utils

    games = pd.DataFrame(
        [dict(game_id=g, team_id=1, team_abbr="LAL", game_date=f"2026-01-0{g}") for g in (1, 2)]
    )
    observations = pd.DataFrame(
        [(1, 1, player_id) for player_id in listed], columns=["game_id", "team_id", "player_id"]
    )
    complete = {(1, 1): ("2026-01-01", played)}
    if covered:
        complete[2, 1] = ("2026-01-02", set())

    def previous_name(reference, *, team, season, **_):
        assert (reference, team, season) == ("Davis", "LAL", "2024-25")
        return "Former Davis"

    monkeypatch.setattr(appearances, "data_exists", lambda _: True)
    monkeypatch.setattr(data_utils, "load_team_games_for_seasons", lambda *_: games)
    monkeypatch.setattr(appearances, "combined_observations", lambda *_: (observations, {}))
    monkeypatch.setattr(appearances, "_coverage", lambda *_: complete)
    monkeypatch.setattr(
        _teammate_resolution, "teammate_reference_ids", lambda _: {"11", "12", "13"}
    )
    monkeypatch.setattr(_teammate_resolution, "resolve_teammate", previous_name)
    monkeypatch.setattr(
        appearances,
        "canonical_player_names_by_id",
        lambda: {"11": "Recent Davis", "12": "Other Davis"},
    )
    monkeypatch.setattr(
        appearances,
        "player_ids_for_name",
        lambda name: {"11" if name == "Recent Davis" else "13"},
    )
    resolution = appearances.resolve_complete_team_actor(
        "Davis", "LAL", "2025-26", "Regular Season"
    )
    if isinstance(expected, list):
        assert resolution.is_ambiguous and resolution.candidates == expected
    elif expected is not None:
        assert resolution.is_confident and resolution.resolved == expected
    else:
        assert resolution is None


def test_actual_unless_query_does_not_enable_an_unread_condition():
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query(
        "Cavaliers record without Stephen Curry unless LeBron James plays in 2024-25"
    )
    assert parsed["route"] == "team_record"
    assert "unread_participation_clause" in parsed["route_kwargs"]["unsupported_filters"]


@pytest.mark.parametrize(
    "query",
    [
        "With Stephen Curry playing and LeBron James not playing, what was the Lakers home record in 2025-26?",
        "Lakers home record in 2025-26 when Stephen Curry played but LeBron James did not play",
    ],
)
def test_explicit_played_conditions_keep_the_team_and_both_actor_states(query):
    from nbatools.commands.natural_query import parse_query

    parsed = parse_query(query)
    assert parsed["route"] == "team_record"
    request = parsed["route_kwargs"]
    assert not request.get("unsupported_filters")
    assert request["team"] == "LAL" and request["home_only"]
    assert request["with_player"] == "Stephen Curry"
    assert request["without_player"] == "LeBron James"
    assert request["participation_scope"] == "team"


def test_certified_team_namesake_collision_surfaces_the_scoped_candidates(monkeypatch):
    from nbatools.commands.entity_resolution import ResolutionResult
    from nbatools.query_service import execute_natural_query

    monkeypatch.setattr(
        appearances,
        "resolve_complete_team_actor",
        lambda *_: ResolutionResult(
            confidence="ambiguous", candidates=["Anthony Davis", "Baron Davis"]
        ),
    )
    result = execute_natural_query("What was the Lakers record with Davis in 2025-26?")
    assert result.route == "team_record" and result.result_reason == "ambiguous"
    assert not result.result.to_dict()["sections"]
    assert {
        actor["display_name"] for actor in result.metadata["entity_ambiguity"]["candidates"]
    } == {"Anthony Davis", "Baron Davis"}


@pytest.mark.parametrize(
    "clause,kwargs",
    [
        (
            "without Caris LeVert when opponent Stephen Curry plays",
            {"without_player": "Caris LeVert"},
        ),
        ("with Caris LeVert when opponent Stephen Curry plays", {"with_player": "Caris LeVert"}),
        (
            "without Stephen Curry when opponent Stephen Curry plays",
            {"without_player": "Stephen Curry"},
        ),
        ("with Stephen Curry when opponent Stephen Curry plays", {"with_player": "Stephen Curry"}),
        (
            "without Stephen Curry anywhere in the game and with Caris LeVert",
            {"without_player": "Stephen Curry", "with_player": "Caris LeVert"},
        ),
        (
            "with Stephen Curry when opponent Stephen Curry plays while rostered",
            {"with_player": "Stephen Curry"},
        ),
    ],
)
def test_global_role_cannot_retarget_or_drop_another_clause(clause, kwargs):
    from nbatools.commands._team_participation_query import apply_team_participation_scope

    original = copy.deepcopy(kwargs)
    parsed = {"route": "team_record", "route_kwargs": kwargs}
    out = apply_team_participation_scope(
        f"Cavaliers record {clause} vs Warriors in 2024-25", parsed
    )
    assert "mixed_participation_roles" in out["route_kwargs"]["unsupported_filters"]
    for key, value in original.items():
        assert out["route_kwargs"][key] == value


@pytest.mark.parametrize(
    "clause,scope,kwargs",
    [
        ("when opponent Stephen Curry plays", "opponent", {"with_player": "Stephen Curry"}),
        (
            "with 120 points when opponent Stephen Curry plays",
            "opponent",
            {"with_player": "Stephen Curry"},
        ),
        ("without Stephen Curry anywhere in the game", "game", {"without_player": "Stephen Curry"}),
        ("with Stephen Curry playing on either team", "game", {"with_player": "Stephen Curry"}),
    ],
)
def test_scalar_role_keeps_complete_actor_and_numeric_primary_bound(clause, scope, kwargs):
    from nbatools.commands._team_participation_query import apply_team_participation_scope

    out = apply_team_participation_scope(
        f"Cavaliers record {clause} vs Warriors in 2024-25",
        {"route": "team_record", "route_kwargs": kwargs},
    )
    assert not out["route_kwargs"].get("unsupported_filters")
    assert out["route_kwargs"]["participation_scope"] == scope


@pytest.mark.parametrize("prefix", ["not", "except", "excluding", "except for", "never"])
@pytest.mark.parametrize(
    "condition,field",
    [
        ("when opponent Stephen Curry plays", "with_player"),
        ("without Stephen Curry anywhere in the game", "without_player"),
    ],
)
def test_negation_cannot_disappear_before_a_scoped_clause(prefix, condition, field):
    from nbatools.commands._team_participation_query import apply_team_participation_scope

    out = apply_team_participation_scope(
        f"Cavaliers record {prefix} {condition} vs Warriors in 2024-25",
        {"route": "team_record", "route_kwargs": {field: "Stephen Curry"}},
    )
    assert "mixed_participation_roles" in out["route_kwargs"]["unsupported_filters"]


# Every sample reads box scores, where a listing's "unknown" state means nothing.
@pytest.mark.parametrize("break_box", [False, True])
def test_original_window_mixed_scope_reads_box_scores(pair_sample, break_box):
    from nbatools.query_service import execute_structured_query
    from tests.test_qualified_played_pair import BOS, TATUM

    rows = pair_sample["ledger"]
    rows.loc[
        rows.game_id.eq(pair_sample["ids"][2]) & rows.player_id.eq(TATUM), "participation_state"
    ] = "unknown"
    if break_box:
        # Neither is listed in the newest game; with its Celtics box short a
        # scorer, whether Tatum played is unknown, so it is left out and counted.
        path = (
            Path(os.environ["NBATOOLS_DATA_ROOT"])
            / "data/raw/player_game_stats/2023-24_regular_season.csv"
        )
        box = pd.read_csv(path)
        latest = pair_sample["ids"][-1]
        scorer = box.index[box.game_id.eq(latest) & box.team_id.eq(BOS) & box.pts.gt(0)][0]
        box.drop(index=scorer).to_csv(path, index=False)
    result = execute_structured_query(
        "team_record",
        team="LAL",
        opponent="BOS",
        season="2023-24",
        with_player="Jayson Tatum",
        without_player="Austin Reaves",
        participation_scope="team",
        last_n=4,
        last_n_scope="original_window",
    )
    # The fixture's boxes have Tatum in and Reaves out only in the second game.
    assert result.result_status == "ok", result.metadata
    rows = result.result.to_dict()["sections"]["game_log"]
    assert [int(row["game_id"]) for row in rows] == [pair_sample["ids"][1]]
    notes = [*result.result.notes, *result.result.caveats]
    assert any("1 game left out" in note for note in notes) == break_box, notes


@pytest.fixture
def sample(monkeypatch):
    games = pd.DataFrame(
        [
            dict(game_id=g, team_id=1, opponent_team_id=2, game_date=f"2025-01-0{g}")
            for g in range(1, 6)
        ]
    )
    # Stipulated facts include a side change; no tenure is inferred.
    rows = pd.DataFrame(
        [
            dict(
                game_id=1,
                team_id=1,
                player_id=11,
                player_name="Transfer Player",
                game_date="2025-01-01",
                participation_state="played",
            ),
            dict(
                game_id=2,
                team_id=2,
                player_id=11,
                player_name="Transfer Player",
                game_date="2025-01-02",
                participation_state="played",
            ),
            dict(
                game_id=3,
                team_id=1,
                player_id=11,
                player_name="Transfer Player",
                game_date="2025-01-03",
                participation_state="did_not_play",
            ),
        ]
    )
    monkeypatch.setattr(appearances, "combined_observations", lambda *a: (rows, {11}))
    monkeypatch.setattr(
        appearances, "player_ids_for_name", lambda n: {"33"} if n == "Catalog Player" else set()
    )
    monkeypatch.setattr(
        appearances,
        "_coverage",
        lambda *a: {(g, t): (f"2025-01-0{g}", set()) for g in range(1, 5) for t in (1, 2)},
    )
    return games


def selected(games, name="Transfer Player", played=False, scope="team"):
    return set(
        appearances.select_appearances(
            games, name, ["2024-25"], "Regular Season", played=played, scope=scope
        ).game_id
    )


def test_team_without_includes_opponent_appearance_and_unlisted_complete_game(sample):
    assert selected(sample.iloc[:4]) == {2, 3, 4}
    assert selected(sample.iloc[:4], played=True) == {1}


def test_explicit_opponent_and_anywhere_keep_distinct_roles(sample):
    assert selected(sample.iloc[:4], played=True, scope="opponent") == {2}
    assert selected(sample.iloc[:4], scope="game") == {3, 4}


def test_own_side_exact_fact_needs_no_opponent_but_other_side_scope_does(sample):
    own = sample.iloc[:1].drop(columns="opponent_team_id")
    assert selected(own, played=True) == {1}
    with pytest.raises(ValueError, match="opponent identity"):
        selected(own, scope="opponent")
    with pytest.raises(ValueError, match="Conflicting"):
        selected(sample.iloc[1:2].drop(columns="opponent_team_id"))


def test_verified_catalog_identity_can_have_no_season_appearances(sample):
    assert selected(sample.iloc[:4], "Catalog Player") == {1, 2, 3, 4}
    assert selected(sample.iloc[:4], "Catalog Player", played=True) == set()


def test_missing_complete_list_blocks_negative_and_does_not_change_identity(sample):
    with pytest.raises(ValueError, match="Incomplete team appearance coverage"):
        selected(sample)
    with pytest.raises(ValueError, match="identity"):
        selected(sample.iloc[:4], "Invented Person")


def test_pair_checks_unknown_even_when_first_predicate_is_false(sample):
    with pytest.raises(ValueError, match="Incomplete team appearance coverage"):
        selected(sample, "Transfer Player and Catalog Player", played=True)


def test_another_game_on_the_same_date_does_not_fill_a_missing_list(sample):
    sample.loc[4, "game_date"] = "2025-01-01"
    with pytest.raises(ValueError, match="Incomplete team appearance coverage"):
        selected(sample.iloc[4:])


def test_retained_full_container_produces_complete_side_proof(source):
    run(source)
    proof = qualify_retained_appearances(source[0], "2025-26", "Regular Season")
    assert {(s["team_id"], tuple(s["played_ids"])) for s in proof["sides"]} == {
        (1, (11,)),
        (2, (21,)),
    }
    assert proof["source_requests"] == 0 and proof["unqualified"] == []


def test_published_complete_lists_use_verified_rows_without_fetching_originals(
    source, tmp_path, monkeypatch
):
    from nbatools.commands._participation_observations import load_observations
    from nbatools.data_source import data_generation_context

    run(source)
    root = source[0]
    season, kind = "2025-26", "Regular Season"
    proof = qualify_retained_appearances(root, season, kind)
    path = "raw/team_game_appearances/2025-26_regular_season.json"
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    files[path] = json.dumps(proof).encode()
    objects, _ = published_generation_objects("appearance-proof", files)
    prefix = "generations/appearance-proof/"
    original_paths = {prefix + p for side in proof["sides"] for p in side["source_files"]}
    client = FakeR2Client(objects)
    _configure_r2(monkeypatch, tmp_path, client)

    with data_generation_context():
        observed = load_observations([season], kind)
        complete = appearances._coverage([season], kind, observed)

    assert {(team, tuple(players)) for (_, team), (_, players) in complete.items()} == {
        (1, (11,)),
        (2, (21,)),
    }
    assert prefix + path in client.get_calls
    assert not original_paths.intersection(client.get_calls)
    assert not any(p.endswith(".imports.json") for p in client.get_calls)


def test_full_snapshot_publication_replays_only_frozen_dependency_context(source):
    from nbatools.commands.pipeline.generation_publication import _validate_staged_appearance_proof

    run(source)
    root = source[0]
    proof = qualify_retained_appearances(root, "2025-26", "Regular Season")
    frozen = copy.deepcopy(proof)
    # Full snapshots have additional optional identity inputs absent from the
    # original bounded qualification. They cannot silently alter that proof.
    extra = root / "raw/player_game_stats/2024-25_regular_season.csv"
    extra.write_bytes((root / "raw/player_game_stats/2025-26_regular_season.csv").read_bytes())
    with pytest.raises(ValueError, match="dependencies differ"):
        validate_complete_appearance_proof(root, proof)
    _validate_staged_appearance_proof(root, proof)
    assert proof == frozen
    dependency = root / next(iter(proof["dependencies"]))
    dependency.write_bytes(dependency.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="Stale or altered"):
        _validate_staged_appearance_proof(root, proof)


def test_precise_positive_source_clock_overrides_rounded_canonical_zero(source):
    path = source[0] / "raw/player_game_stats/2025-26_regular_season.csv"
    frame = pd.read_csv(path)
    frame["minutes"] = [0, 11]
    frame.to_csv(path, index=False)
    source[3]["boxScoreTraditional"]["homeTeam"]["players"][0]["statistics"]["minutes"] = "0:01"
    run(source)
    proof = qualify_retained_appearances(source[0], "2025-26", "Regular Season")
    assert next(s for s in proof["sides"] if s["team_id"] == 1)["played_ids"] == [11]


@pytest.mark.parametrize("clock", ["0:00", None])
def test_ambiguous_zero_or_blank_row_cannot_close_an_appearance_list(source, clock):
    player = source[3]["boxScoreTraditional"]["homeTeam"]["players"][1]
    player["statistics"]["minutes"] = clock
    player["comment"] = ""
    run(source)
    proof = qualify_retained_appearances(source[0], "2025-26", "Regular Season")
    assert not any(s["team_id"] == 1 for s in proof["sides"])
    assert any(s.get("team_id") == 1 for s in proof["unqualified"])


@pytest.mark.parametrize("damage", ["dependencies", "source", "subset", "game", "side"])
def test_completeness_claim_must_replay_its_original_container(source, damage):
    run(source)
    proof = qualify_retained_appearances(source[0], "2025-26", "Regular Season")
    validate_complete_appearance_proof(source[0], proof)
    wrong = copy.deepcopy(proof)
    if damage == "dependencies":
        wrong["dependencies"] = {}
    elif damage == "source":
        wrong["sides"][0]["source_files"] = {}
    elif damage == "subset":
        wrong["sides"][0]["played_ids"] = []
    else:
        wrong["sides"][0]["game_id" if damage == "game" else "team_id"] = 999
    with pytest.raises(ValueError):
        validate_complete_appearance_proof(source[0], wrong)
