"""Named players resolve by ID, including aliases, accents and identity collisions."""

from __future__ import annotations

import pandas as pd
import pytest

from nbatools.data.identity import entity_resolution
from nbatools.data.identity.players import (
    canonicalize_player_names,
    player_game_ids,
    select_player_rows,
)

# (player_id, stored name) pairs in season order, as the index reads them.
ROSTER = [
    ("2229", "Mike James"),
    ("1628455", "Mike James"),
    ("121", "Patrick Ewing"),
    ("201607", "Patrick Ewing"),
    ("200766", "Marcus Williams"),
    ("201173", "Marcus Williams"),
    ("1626171", "Bobby Portis"),
    ("1626171", "Bobby Portis Jr."),
    ("202685", "Jonas Valančiūnas"),
    ("202685", "Jonas Valanciunas"),
    ("1631311", "Lester Quinones"),
    ("1631311", "Lester Quiñones"),
    ("1628973", "Jalen Brunson"),
    ("1628404", "Josh Hart"),
    ("1630166", "Deni Avdija"),
    ("201950", "Jrue Holiday"),
    ("202331", "Paul George"),
    ("2544", "LeBron James"),
    # Real players whose surnames are ordinary words, and a second Hart.
    ("2133", "Jason Hart"),
    ("203516", "Cleanthony Early"),
    ("1501", "Derek Strong"),
    ("201567", "Kevin Love"),
]


@pytest.fixture
def roster_index(monkeypatch, request):
    """Install the data-backed identity rows for ``ROSTER``."""
    entity_resolution.reset_player_index()
    request.addfinalizer(entity_resolution.reset_player_index)
    monkeypatch.setattr(entity_resolution, "data_source_cache_key", lambda: "roster-test")
    roster = pd.DataFrame(ROSTER, columns=["player_id", "player_name"])
    monkeypatch.setattr(entity_resolution, "_read_identity_rows", lambda: ([roster], None))


def _rows(player_id: int, name: str, team: str, seasons_games: dict[str, int]) -> list[dict]:
    rows = []
    for season, games in seasons_games.items():
        year = int(season[:4])
        for n in range(games):
            rows.append(
                {
                    "game_id": f"{player_id}-{season}-{n}",
                    "game_date": pd.Timestamp(year=year, month=11, day=1) + pd.Timedelta(days=n),
                    "season": season,
                    "player_id": player_id,
                    "player_name": name,
                    "team_abbr": team,
                    "team_name": team,
                    "pts": 10,
                }
            )
    return rows


def _frame(*groups: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([row for group in groups for row in group])


def test_shared_name_keeps_one_player_with_most_games_and_says_so(roster_index):
    df = _frame(
        _rows(2229, "Mike James", "DET", {"2005-06": 8, "2006-07": 6}),
        _rows(1628455, "Mike James", "PHX", {"2017-18": 4}),
    )
    notes: list[str] = []

    rows = select_player_rows(df, "mike james", notes=notes)

    assert set(rows["player_id"]) == {2229}
    assert len(rows) == 14
    assert len(notes) == 1
    assert "More than one player is named Mike James" in notes[0]
    assert "DET, 2005-06 to 2006-07, 14 games" in notes[0]
    assert "PHX, 2017-18, 4 games" in notes[0]


def test_shared_name_in_scope_of_one_player_is_unambiguous(roster_index):
    """A season where only one Mike James played answers about him, silently."""
    df = _frame(
        _rows(1628455, "Mike James", "PHX", {"2017-18": 4}),
        _rows(1628973, "Jalen Brunson", "DAL", {"2017-18": 5}),
    )
    notes: list[str] = []

    rows = select_player_rows(df, "Mike James", notes=notes)

    assert set(rows["player_id"]) == {1628455}
    assert notes == []


def test_team_narrows_a_shared_name_to_the_player_on_that_team(roster_index):
    df = _frame(
        _rows(200766, "Marcus Williams", "NJN", {"2007-08": 9}),
        _rows(201173, "Marcus Williams", "SAS", {"2007-08": 2}),
    )
    notes: list[str] = []

    spurs = select_player_rows(df, "Marcus Williams", team="SAS", notes=notes)
    default = select_player_rows(df, "Marcus Williams")

    assert set(spurs["player_id"]) == {201173}
    assert len(spurs) == 2
    assert "SAS, 2007-08, 2 games" in notes[0]
    assert set(default["player_id"]) == {200766}


def test_tie_on_games_goes_to_the_most_recent_player(roster_index):
    df = _frame(
        _rows(121, "Patrick Ewing", "NYK", {"2001-02": 3}),
        _rows(201607, "Patrick Ewing", "NOH", {"2010-11": 3}),
    )

    rows = select_player_rows(df, "Patrick Ewing")

    assert set(rows["player_id"]) == {201607}


@pytest.mark.parametrize(
    ("typed", "expected_games"),
    [
        ("Bobby Portis", 9),
        ("bobby portis jr", 9),
        ("Bobby Portis Jr.", 9),
    ],
)
def test_every_spelling_of_one_player_is_kept(roster_index, typed, expected_games):
    df = _frame(
        _rows(1626171, "Bobby Portis", "MIL", {"2024-25": 5}),
        _rows(1626171, "Bobby Portis Jr.", "MIL", {"2025-26": 4}),
    )

    rows = select_player_rows(df, typed)

    assert len(rows) == expected_games


def test_spelling_known_only_from_other_seasons_still_finds_the_player(roster_index):
    """Rows in scope are all "Bobby Portis Jr."; the typed name is the old one."""
    df = _frame(_rows(1626171, "Bobby Portis Jr.", "MIL", {"2025-26": 4}))

    assert len(select_player_rows(df, "Bobby Portis")) == 4


def test_accent_variants_of_one_player_are_one_player(roster_index):
    df = _frame(
        _rows(202685, "Jonas Valančiūnas", "TOR", {"2015-16": 3}),
        _rows(202685, "Jonas Valanciunas", "WAS", {"2024-25": 2}),
    )

    assert len(select_player_rows(df, "jonas valanciunas")) == 5
    assert len(select_player_rows(df, "Jonas Valančiūnas")) == 5


def test_canonical_name_is_the_latest_spelling_keeping_accents(roster_index):
    df = _frame(
        _rows(1626171, "Bobby Portis", "MIL", {"2024-25": 2}),
        _rows(1626171, "Bobby Portis Jr.", "MIL", {"2024-25": 1}),
        _rows(202685, "Jonas Valanciunas", "WAS", {"2024-25": 1}),
        _rows(1631311, "Lester Quinones", "GSW", {"2023-24": 1}),
        _rows(2229, "Mike James", "DET", {"2005-06": 1}),
    )

    out = canonicalize_player_names(df)

    names = out.groupby("player_id")["player_name"].unique().map(list).to_dict()
    assert names == {
        1626171: ["Bobby Portis Jr."],
        202685: ["Jonas Valančiūnas"],
        1631311: ["Lester Quiñones"],
        2229: ["Mike James"],
    }
    # One leaderboard row per player, not one per spelling.
    assert out.groupby(["player_id", "player_name"]).ngroups == 4
    assert df["player_name"].tolist()[0] == "Bobby Portis", "input frame is not mutated"


def test_cross_filters_use_the_same_single_player(roster_index):
    df = _frame(
        _rows(2229, "Mike James", "DET", {"2005-06": 8}),
        _rows(1628455, "Mike James", "PHX", {"2005-06": 2}),
    )

    pairs = player_game_ids(df, "Mike James")
    on_phx = player_game_ids(df, "Mike James", team="PHX")

    assert set(pairs["team_abbr"]) == {"DET"} and len(pairs) == 8
    assert set(on_phx["team_abbr"]) == {"PHX"} and len(on_phx) == 2


def test_frames_without_ids_still_filter_by_name(roster_index):
    df = pd.DataFrame({"player_name": ["Mike James", "Josh Hart"], "pts": [1, 2]})

    assert select_player_rows(df, "mike james")["pts"].tolist() == [1]


# ---------------------------------------------------------------------------
# Several players named in one question (lineups)
# ---------------------------------------------------------------------------


def test_float_ids_match_the_index(roster_index):
    df = _frame(_rows(1626171, "Bobby Portis Jr.", "MIL", {"2025-26": 3}))
    df["player_id"] = df["player_id"].astype(float)

    assert len(select_player_rows(df, "Bobby Portis")) == 3
    assert set(canonicalize_player_names(df)["player_name"]) == {"Bobby Portis Jr."}


def _patch_source(monkeypatch, published: pd.DataFrame | None, season_rows: list[pd.DataFrame]):
    entity_resolution.reset_player_index()
    monkeypatch.setattr(entity_resolution, "data_source_cache_key", lambda: "published-test")
    monkeypatch.setattr(entity_resolution, "served_paths", lambda: {})
    globbed: list[bool] = []

    def fake_exists(path):
        return published is not None and str(path) == str(entity_resolution.PLAYER_NAMES_PATH)

    def fake_glob(pattern):
        globbed.append(True)
        return [f"raw/player_game_stats/{n}.csv" for n in range(len(season_rows))]

    def fake_read(path, *args, **kwargs):
        if str(path) == str(entity_resolution.PLAYER_NAMES_PATH):
            return published.astype(str)
        frame = season_rows[int(str(path).rsplit("/", 1)[1].split(".")[0])].astype(str)
        usecols = kwargs.get("usecols")
        return frame[[c for c in frame.columns if usecols(c)]] if callable(usecols) else frame

    monkeypatch.setattr(entity_resolution, "data_exists", fake_exists)
    monkeypatch.setattr(entity_resolution, "data_glob", fake_glob)
    monkeypatch.setattr(entity_resolution, "data_read_csv", fake_read)
    return globbed


def test_published_name_list_replaces_the_full_scan(monkeypatch, request):
    request.addfinalizer(entity_resolution.reset_player_index)
    # Rows out of order on disk; first_seen gives game order. Within 2022-23 the
    # newer spelling ("Nic Claxton") sorts before the older one alphabetically.
    published = pd.DataFrame(
        {
            "player_id": [1629651, 1626171, 2229, 1628455, 1626171, 1629651],
            "player_name": [
                "Nic Claxton",
                "Bobby Portis",
                "Mike James",
                "Mike James",
                "Bobby Portis Jr.",
                "Nicolas Claxton",
            ],
            "season": ["2022-23", "2023-24", "2005-06", "2017-18", "2025-26", "2022-23"],
            "first_seen": [3, 4, 0, 1, 5, 2],
        }
    )
    globbed = _patch_source(monkeypatch, published, [])

    assert entity_resolution.player_ids_for_name("Mike James") == {"2229", "1628455"}
    assert entity_resolution.player_ids_for_name("bobby portis") == {"1626171"}
    names = entity_resolution.canonical_player_names_by_id()
    assert names["1626171"] == "Bobby Portis Jr."
    assert names["1629651"] == "Nic Claxton"
    assert globbed == []


def test_name_list_without_ids_falls_back_to_the_full_scan(monkeypatch, request):
    request.addfinalizer(entity_resolution.reset_player_index)
    published = pd.DataFrame({"player_name": ["Mike James"], "first_seen": [0]})
    season = pd.DataFrame({"player_id": [2229], "player_name": ["Mike James"], "pts": [1]})
    globbed = _patch_source(monkeypatch, published, [season])

    assert entity_resolution.player_ids_for_name("Mike James") == {"2229"}
    assert globbed == [True]


def test_name_list_without_game_order_falls_back_to_the_full_scan(monkeypatch, request):
    # A list sorted alphabetically within a season can't say which spelling is newer.
    request.addfinalizer(entity_resolution.reset_player_index)
    published = pd.DataFrame(
        {"player_id": [1629651], "player_name": ["Nicolas Claxton"], "season": ["2022-23"]}
    )
    season = pd.DataFrame(
        {"player_id": [1629651, 1629651], "player_name": ["Nicolas Claxton", "Nic Claxton"]}
    )
    globbed = _patch_source(monkeypatch, published, [season])

    assert entity_resolution.canonical_player_names_by_id()["1629651"] == "Nic Claxton"
    assert globbed == [True]


def test_omitted_suffix_is_bound_only_to_a_unique_data_identity(roster_index, monkeypatch):
    rows = pd.DataFrame(
        [
            ("1001", "Controlled Player III"),
            ("1002", "Another Player Jr."),
            ("1003", "Another Player Sr."),
            ("1004", "Exact Player"),
            ("1005", "Exact Player II"),
        ],
        columns=["player_id", "player_name"],
    )
    monkeypatch.setattr(entity_resolution, "_read_identity_rows", lambda: ([rows], None))
    assert entity_resolution.player_ids_for_name("Controlled Player") == {"1001"}
    assert entity_resolution.player_ids_for_name("Another Player") == {"1002", "1003"}
    assert entity_resolution.player_ids_for_name("Exact Player") == {"1004"}
    assert entity_resolution.player_ids_for_name("Exact Player II") == {"1005"}
    assert not entity_resolution.player_ids_for_name("Controlled Player Jr.")
    rows = _frame(_rows(1001, "Controlled Player III", "GSW", {"2024-25": 1}))
    assert select_player_rows(rows, "Controlled Player").player_id.tolist() == [1001]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Mike James", {"2005-06", "2017-18"}),
        ("Bobby Portis", {"2023-24", "2025-26"}),
        ("Unknown Player", None),
    ],
)
def test_published_seasons_preserve_all_ids_and_spellings(monkeypatch, request, name, expected):
    request.addfinalizer(entity_resolution.reset_player_index)
    published = pd.DataFrame(
        {
            "player_id": [2229, 1628455, 1626171, 1626171],
            "player_name": ["Mike James", "Mike James", "Bobby Portis", "Bobby Portis Jr."],
            "season": ["2005-06", "2017-18", "2023-24", "2025-26"],
            "first_seen": [0, 1, 2, 3],
        }
    )
    _patch_source(monkeypatch, published, [])
    available = published.season.tolist()
    assert entity_resolution.player_seasons_for_name(name, available) == expected
    # An available season missing from the published ledger invalidates exclusion.
    assert entity_resolution.player_seasons_for_name(name, [*available, "2026-27"]) is None


def test_interleaved_ledger_spells_keep_their_own_players_and_exact_seasons():
    ledger = pd.DataFrame(
        {
            "player_id": ["22", "2", "22", "21", "22", "2"],
            "season": ["2019-20", "2020-21", "2019-20", "2020-21", "2021-22", "2022-23"],
        },
        index=[4, 2, 7, 1, 9, 8],
    )
    original = ledger.copy()
    memberships, inventory = entity_resolution._player_ledger_seasons(ledger)
    assert list(memberships) == ["22", "2", "21"]
    assert memberships == {
        "22": frozenset({"2019-20", "2021-22"}),
        "2": frozenset({"2020-21", "2022-23"}),
        "21": frozenset({"2020-21"}),
    }
    assert all(isinstance(seasons, frozenset) for seasons in memberships.values())
    assert inventory == {"2019-20", "2020-21", "2021-22", "2022-23"}
    pd.testing.assert_frame_equal(ledger, original)


@pytest.mark.parametrize("season", [None, "bad", "2023-25"])
def test_unusable_published_seasons_keep_full_scan(monkeypatch, request, season):
    request.addfinalizer(entity_resolution.reset_player_index)
    published = pd.DataFrame(
        {"player_id": [121], "player_name": ["Patrick Ewing"], "first_seen": [0]}
    )
    if season is not None:
        published["season"] = season
    _patch_source(monkeypatch, published, [])
    assert entity_resolution.player_seasons_for_name("Patrick Ewing", ["1996-97"]) is None


def test_multiseason_load_keeps_same_name_selection_and_notes(roster_index, monkeypatch):
    from nbatools.data import game_logs as data_utils

    seasons = ["1996-97", "2001-02", "2005-06", "2010-11"]
    frames = {}
    for index, season in enumerate(seasons):
        player_id = 201607 if season == "2010-11" else (121 if index < 2 else 999)
        frames[season] = pd.DataFrame(
            {
                "player_id": [player_id],
                "player_name": ["Other" if player_id == 999 else "Patrick Ewing"],
                "season": [season],
                "game_date": [season[:4] + "-12-01"],
                "team_abbr": ["NOH" if player_id == 201607 else "NYK"],
            }
        )
    loaded = []
    monkeypatch.setattr(data_utils, "data_exists", lambda path: True)
    monkeypatch.setattr(data_utils, "data_prefetch", lambda paths: list(paths))
    monkeypatch.setattr(
        data_utils,
        "_load_player_games_cached",
        lambda season, *args: loaded.append(season) or frames[season],
    )
    monkeypatch.setattr(
        entity_resolution,
        "player_seasons_for_name",
        lambda *args: {"1996-97", "2001-02", "2010-11"},
    )
    optimized = data_utils.load_player_games_for_seasons(
        seasons, "Regular Season", player="Patrick Ewing"
    )
    assert loaded == ["1996-97", "2001-02", "2010-11"]
    monkeypatch.setattr(entity_resolution, "player_seasons_for_name", lambda *args: None)
    baseline = data_utils.load_player_games_for_seasons(
        seasons, "Regular Season", player="Patrick Ewing"
    )
    for team in (None, "NOH"):
        before, after = [], []
        pd.testing.assert_frame_equal(
            select_player_rows(baseline, "Patrick Ewing", team=team, notes=before).reset_index(
                drop=True
            ),
            select_player_rows(optimized, "Patrick Ewing", team=team, notes=after).reset_index(
                drop=True
            ),
        )
        assert before == after
    assert "Another player" in before[0]


def test_season_candidates_follow_generation_and_keep_no_overlap_fallback(monkeypatch, request):
    request.addfinalizer(entity_resolution.reset_player_index)
    published = pd.DataFrame(
        {
            "player_id": [121, 999],
            "player_name": ["Patrick Ewing", "Other"],
            "season": ["1996-97", "2010-11"],
            "first_seen": [0, 1],
        }
    )
    _patch_source(monkeypatch, published, [])
    available = ["1996-97", "2010-11"]
    assert entity_resolution.player_seasons_for_name("Patrick Ewing", available) == {"1996-97"}
    assert entity_resolution.player_seasons_for_name("Patrick Ewing", ["2010-11"]) is None
    # A new generation changes this same displayed name's identity and season.
    published["player_id"] = [999, 201607]
    published["player_name"] = ["Other", "Patrick Ewing"]
    monkeypatch.setattr(entity_resolution, "data_source_cache_key", lambda: "published-next")
    assert entity_resolution.player_seasons_for_name("Patrick Ewing", available) == {"2010-11"}


def test_single_season_player_load_does_not_consult_membership(roster_index, monkeypatch):
    from nbatools.data import game_logs as data_utils

    monkeypatch.setattr(
        entity_resolution,
        "player_seasons_for_name",
        lambda *args: pytest.fail("Single-season path changed"),
    )
    monkeypatch.setattr(data_utils, "data_exists", lambda path: True)
    monkeypatch.setattr(data_utils, "data_prefetch", lambda paths: list(paths))
    frame = pd.DataFrame({"player_id": [121], "player_name": ["Patrick Ewing"]})
    monkeypatch.setattr(data_utils, "_load_player_games_cached", lambda *args: frame)
    assert (
        len(
            data_utils.load_player_games_for_seasons(
                ["1996-97"], "Regular Season", player="Patrick Ewing"
            )
        )
        == 1
    )


def test_verified_slice_adds_labels_once_without_excluding_historical_names(monkeypatch, request):
    request.addfinalizer(entity_resolution.reset_player_index)
    closed = pd.DataFrame(
        {
            "player_id": ["1", "2"],
            "player_name": ["Avery Riley", "Al Taylor"],
            "season": ["2025-26", "2025-26"],
            "first_seen": [0, 1],
        }
    )
    scans = _patch_source(monkeypatch, closed, [])
    path = "raw/player_game_stats/2026-27_regular_season.csv"
    monkeypatch.setattr(
        entity_resolution,
        "served_paths",
        lambda: {path: "checked", "raw/rosters/2026-27.csv": "other"},
    )
    reads = []

    def labels(source, usecols, dtype):
        reads.append(source)
        assert set(usecols) == {"season", "season_type", "player_id", "player_name"}
        assert dtype is str
        return pd.DataFrame(
            {
                "player_id": ["3", "3", "4", "5"],
                "player_name": ["New Player Jr.", "New Player Jr.", "Casey Riley", "Al Taylor"],
                "season": "2026-27",
                "season_type": "Regular Season",
            }
        )

    monkeypatch.setattr(entity_resolution, "read_verified_csv", labels)
    assert entity_resolution.resolve_player("new player jr").resolved == "New Player Jr."
    assert entity_resolution.player_ids_for_name("New Player") == {"3"}
    assert entity_resolution.player_ids_for_name("Al Taylor") == {"2", "5"}
    assert entity_resolution.resolve_player("riley").is_ambiguous
    assert set(entity_resolution.player_last_name_candidates("riley")) == {
        "Avery Riley",
        "Casey Riley",
    }
    assert entity_resolution.player_seasons_for_name("Avery Riley", ["2026-27"]) is None
    assert entity_resolution.player_seasons_for_name("Al Taylor", ["2025-26"]) is None
    assert reads == [path] and not scans


@pytest.mark.parametrize("field", ["season", "season_type", "player_name", "player_id"])
def test_slice_labels_require_matching_scope_and_verified_identity(monkeypatch, field):
    path = "raw/player_game_stats/2026-27_regular_season.csv"
    monkeypatch.setattr(entity_resolution, "served_paths", lambda: {path: "checked"})
    frame = pd.DataFrame(
        [
            dict(
                season="2026-27",
                season_type="Regular Season",
                player_id="1",
                player_name="First Last",
            )
        ]
    )
    frame[field] = ""
    monkeypatch.setattr(entity_resolution, "read_verified_csv", lambda *a, **kw: frame)
    with pytest.raises(entity_resolution.DataSourceError):
        list(entity_resolution._slice_labels())
