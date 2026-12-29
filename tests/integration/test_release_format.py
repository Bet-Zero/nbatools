"""Format 1 is the installed writer's protocol. Keep drift review in Foundation CI."""

import ast
import hashlib
import json
import shutil
import zipfile
from functools import lru_cache
from pathlib import Path

import pytest

from tools import release_contract as model

ROOT = model.ROOT
# Each new writer format needs its own independently reviewed layout and reader tests.
LAYOUTS = {1: "0988228abf777864193753699e2954adc870f8489d8c418b30cde6759e11beba"}
# Ordered headers from the installed predecessor's verified 477-game generation.
# This independent wire example must not be inferred from today's column lists.
HEADERS = model.document(Path(__file__).with_name("release_format_1.json").read_bytes())
# Review format changes against existing generations and both directions of rollout.
# Deliberately exclude presentation, search, data caching and transport internals.
SURFACE = {
    "src/nbatools/data/generation_manifest.py": (
        "GENERATIONS_DIR",
        "LEGACY_GENERATION",
        "MANIFEST_PATH",
        "STANDALONE_SCHEMA",
        "REUSE_SCHEMA",
        "_GENERATION_ID",
        "_SHA256",
        "GenerationFile",
        "parse_generation_files",
        "manifest_bytes",
        "with_reused_files",
    ),
    "src/nbatools/data/schemas.py": (
        "PLAYER_GAME_STARTER_ROLE_REQUIRED_COLUMNS",
        "PLAYER_GAME_STARTER_ROLE_OPTIONAL_COLUMNS",
        "TEAM_PLAYER_ON_OFF_REQUIRED_COLUMNS",
        "LEAGUE_LINEUP_VIZ_REQUIRED_COLUMNS",
        "PLAY_BY_PLAY_EVENT_REQUIRED_COLUMNS",
        "PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS",
        "TEAM_GAME_CLUTCH_REQUIRED_COLUMNS",
        "PLAYER_GAME_PERIOD_REQUIRED_COLUMNS",
        "PLAYER_GAME_PERIOD_OPTIONAL_COLUMNS",
        "TEAM_GAME_PERIOD_REQUIRED_COLUMNS",
        "TEAM_GAME_PERIOD_OPTIONAL_COLUMNS",
        "SCHEDULE_CONTEXT_REQUIRED_COLUMNS",
        "TEAM_CONFERENCE_MEMBERSHIP_REQUIRED_COLUMNS",
        "PERIOD_DESCRIPTOR_LOOKUP",
        "normalize_season_type",
    ),
    "src/nbatools/data/validation/validation_control.py": (
        "MANIFEST_SCHEMA_VERSION",
        "MANIFEST_DIR",
        "DatasetSpec",
        "TEAM_GAME_ADVANCED",
        "DATASET_SPECS",
        "safe_season_type",
        "dataset_path",
        "manifest_path",
        "_record",
        "build_slice_manifest",
        "validate_manifest_document",
    ),
    "src/nbatools/data/qualified_slices.py": (
        "ROOT",
        "RECEIPT",
        "SEASON_TYPES",
        "CONTEXT_TABLES",
        "ANCHORS",
        "directory",
        "_specs",
        "_validate_receipt",
        "_all_files",
        "read_slice",
        "_SLICE_DIR",
        "logical_slice_paths",
        "build_receipt",
    ),
    "src/nbatools/data/data_source.py": (
        "ACTIVE_GENERATION_PATH",
        "GENERATION_MANIFEST_PATH",
        "PLAYER_NAMES_PATH",
        "_GENERATION_PATTERN",
        "_SHA256_PATTERN",
        "_Generation",
        "_stored_path",
        "_logical_relative_path",
        "_R2DataSource._fetch",
        "_parse_generation_pointer",
        "validate_data_generation_id",
        "_R2DataSource.active_generation_selection",
        "_R2DataSource.verified_manifest",
        "_R2DataSource._generation_key",
        "_R2DataSource._generation_prefix",
    ),
    "src/nbatools/pipeline/generation_publication.py": (
        "GENERATION_MANIFEST_PATH",
        "GENERATION_MANIFEST_SCHEMA_VERSION",
        "POINTER_SCHEMA_VERSION",
        "SHA256_METADATA_KEY",
        "_write_player_names",
        "_write_generation_manifest",
        "_publish_r2_files",
        "_pointer_payload",
        "_parse_pointer",
    ),
    "src/nbatools/operations/daily_evidence.py": (
        "SLICE",
        "RAW",
        "PROCESSED",
        "CONTEXT_SOURCES",
        "TURNOVER_SOURCES",
        "CURRENT_INPUTS",
        "DAILY_DATASETS",
        "FILES",
        "CONTEXT_FILES",
        "TURNOVER_PROOF",
        "ROSTER_PROOF",
        "TURNOVER_TABLE",
        "ROLE_TABLE",
        "TURNOVER_FILES",
        "CURRENT_FILES",
    ),
    "tools/daily_update.py": ("_advance.pointer",),
    "tools/daily_store.py": ("TREES", "encode", "publication_pointer"),
    "tools/daily_publication.py": ("_pending",),
    "tools/daily_supplements.py": ("Renewal.apply.binding",),
    "tools/daily_reconciliation.py": (
        "_replace",
        "_game.record",
        "Recovery.__init__.self.ledger",
        "Recovery.__init__.self.binding",
    ),
    "tools/daily_data_trial.py": (
        "_header",
        "require_daily_schema",
        "prepare_candidate.expected_headers",
    ),
    "src/nbatools/pipeline/build_league_season_stats.py": ("run",),
    "src/nbatools/pipeline/build_schedule_context_features.py": ("run.out_dir", "run.out_path"),
    "src/nbatools/pipeline/build_team_game_features.py": (
        "run.out_dir",
        "run.out_path",
        "run.keep",
    ),
    "src/nbatools/pipeline/build_game_features.py": ("run.out_dir", "run.out_path", "run.keep"),
    "src/nbatools/pipeline/build_player_game_features.py": (
        "run.out_dir",
        "run.out_path",
        "run.keep_cols",
    ),
    "src/nbatools/pipeline/pull_player_game_stats.py": (
        "run.out_dir",
        "run.out_path",
        "run.keep_cols",
    ),
    "src/nbatools/pipeline/pull_team_game_stats.py": (
        "run.out_dir",
        "run.out_path",
        "run.keep_cols",
    ),
    "src/nbatools/pipeline/pull_games.py": ("run.out_dir", "run.out_path", "run.keep_cols"),
    "src/nbatools/pipeline/pull_schedule.py": ("run.out_dir", "run.out_path", "run.keep_cols"),
    "src/nbatools/pipeline/official_schedule.py": ("SOURCE", "normalize_official_schedule"),
    # Daily context renewal calls the normalizers directly, never the fetch/backfill CLIs.
    "src/nbatools/pipeline/pull_standings_snapshots.py": ("normalize",),
    "src/nbatools/pipeline/pull_team_season_advanced.py": ("normalize",),
    "src/nbatools/pipeline/pull_rosters.py": ("normalize_columns",),
    "src/nbatools/pipeline/season_context.py": (
        "SIDE",
        "RATES",
        "normalize_advanced",
        "season_roster",
    ),
    "src/nbatools/pipeline/pull_player_game_starter_roles.py": (
        "ROLE_SOURCE",
        "add_trust_validation",
    ),
    "tools/qualify_team_turnovers.py": (
        "SUFFIX",
        "SLICE",
        "SOURCE",
        "TABLE",
        "PROOF",
        "RECEIPT",
        "_derive",
        "checked_counts",
        "_rebound_evidence",
        "renew_daily",
    ),
    "tools/qualify_current_roster.py": (
        "KEYS",
        "SCORER",
        "DEPENDENCIES",
        "service_years",
        "_validate_roles",
        "_renew_roles",
        "renew_daily",
    ),
    "tools/qualify_current_context.py": ("_context_paths", "qualify_context"),
    "src/nbatools/data/team_turnovers.py": ("_counts", "approved_turnovers"),
    "src/nbatools/data/participation/rosters.py": (
        "SLICE",
        "SUFFIX",
        "RECEIPT",
        "ROSTER",
        "BOXES",
        "SERVICE",
        "ROLES",
        "ROLE_SOURCES",
        "SOURCES",
        "_with_service",
        "_matches_current",
    ),
}


def _surface(source, names):
    tree = ast.parse(source)
    selected = {}

    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                scope = prefix + node.name + "."
                if any(name.startswith(scope) for name in names):
                    visit(node.body, scope)
            if isinstance(node, ast.Assign):
                keys = [
                    prefix + ast.unparse(target)
                    for target in node.targets
                    if isinstance(target, (ast.Name, ast.Attribute))
                ]
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                keys = [prefix + node.name]
            else:
                continue
            for key in keys:
                if key in names:
                    if key in selected:
                        raise ValueError("Duplicate stored-format definition")
                    selected[key] = node

    visit(tree.body)
    if selected.keys() != set(names):
        raise ValueError(f"Missing stored-format definition {set(names) - selected.keys()}")
    return ast.Module(body=[selected[name] for name in names], type_ignores=[])


@lru_cache(maxsize=128)
def _normalized(path, source, names):
    """Reuse only identical source bytes and selectors across the mutation tests."""

    def normalize(item):
        if isinstance(item, ast.AST):
            return [
                type(item).__name__,
                [
                    (key, normalize(value))
                    for key, value in ast.iter_fields(item)
                    if value is not None and value != []
                ],
            ]
        if isinstance(item, list):
            return [normalize(value) for value in item]
        return repr(item)

    tree = _surface(source, names)
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
            and ast.get_docstring(node) is not None
        ):
            node.body.pop(0)
    return json.dumps([path, normalize(tree)], ensure_ascii=True).encode()


def fingerprint(read):
    """Normalize whitespace, comments, docstrings and Python's optional AST fields."""
    digest = hashlib.sha256()
    for path, names in SURFACE.items():
        digest.update(_normalized(path, read(path), names))
    return digest.hexdigest()


def layout(read):
    terms = model.Contract.parse(read(model.CONTRACT))
    assert fingerprint(read) == LAYOUTS[terms.format], (
        "Stored layout changed. Review reader and writer compatibility and version breaking changes."
    )


def test_committed_format_matches_qualified_layout():
    layout(lambda path: (ROOT / path).read_bytes())


def _header(path):
    with path.open("rb") as table:
        return table.readline().rstrip(b"\r\n").decode("ascii")


def test_turnover_capture_paths_match_the_installed_proof():
    from nbatools.operations.daily_evidence import TURNOVER_SOURCES
    from tools.qualify_team_turnovers import CAPTURES

    # The paths and keys are part of the proof. Individual capture hashes may change.
    assert {key: path for key, (path, _) in CAPTURES.items()} == TURNOVER_SOURCES


def test_daily_core_writers_match_installed_format(tmp_path):
    """Run all four raw and five processed writers without credentials or restored data."""
    import pandas as pd

    from nbatools.operations.daily_evidence import CURRENT_FILES, FILES, SLICE
    from nbatools.pipeline.structured_participation import _table
    from tests.data.test_official_schedule import EVIDENCE, original
    from tools.daily_data_trial import build_candidate

    assert set(HEADERS) == {p for p in CURRENT_FILES if p.endswith(".csv")}
    bundle = EVIDENCE / "stats-sources.zip"
    assert hashlib.sha256(bundle.read_bytes()).hexdigest() == (
        "d3f3570e318b364d5aaa3f1fc7b1f130d9d15ed202fe479225d964559d310033"
    )
    with zipfile.ZipFile(bundle) as source:
        finder = json.loads(source.read("stats-sources/finder.json"))
        players = json.loads(source.read("representative-sources/player_game_logs.json"))
    stage = tmp_path / SLICE
    stage.mkdir(parents=True)
    source = _table(players, "PlayerGameLogs")
    expected = source.set_index(["GAME_ID", "PLAYER_ID"])[["MIN", "FG_PCT"]].sort_index()
    build_candidate(tmp_path, stage, original(), _table(finder, "LeagueGameFinderResults"), source)
    actual = {p.relative_to(tmp_path).as_posix(): _header(p) for p in stage.rglob("*.csv")}
    assert actual == {str(SLICE / name): HEADERS[str(SLICE / name)] for name in FILES}

    # A header alone cannot reveal rounded minutes or missing history replaced with zero.
    def read(name, **options):
        return pd.read_csv(stage / name / f"{SLICE.name}.csv", dtype={"game_id": str}, **options)

    boxes = read("raw/player_game_stats", converters={"minutes": float, "fg_pct": float})
    observed = boxes.set_index(["game_id", "player_id"]).sort_index()
    assert observed.index.tolist() == expected.index.tolist()
    assert observed.minutes.tolist() == expected.MIN.tolist()
    assert observed.fg_pct.tolist() == expected.FG_PCT.tolist()
    for subject in ("player", "team"):
        frame = read(f"processed/{subject}_game_features")
        first = frame.sort_values(["game_date", "game_id"]).drop_duplicates(subject + "_id")
        assert not first.empty and first.games_in_window_last_5.eq(0).all()
        assert first.pts_last_5.isna().all() and frame.pts_last_5.notna().any()
    calendar = read("processed/schedule_context_features")
    assert set(calendar.rest_advantage) == {"unknown", "even", "advantage", "disadvantage"}
    missing = calendar.rest_days.isna() | calendar.opponent_rest_days.isna()
    assert calendar.rest_advantage.eq("unknown").equals(missing)


@pytest.mark.parametrize("same_division", [True, False])
def test_context_renewal_writes_all_four_installed_tables(tmp_path, monkeypatch, same_division):
    """Use two matching sides and a rookie on each. Exercise the actual CSV writers."""
    import pandas as pd

    from nbatools.data import basketball, ratings
    from nbatools.data.participation import rosters
    from nbatools.operations.daily_evidence import CONTEXT_FILES, KIND, RECEIPT, SEASON, SLICE
    from tests.data.test_season_context import inputs
    from tools import qualify_current_context as context

    stage = tmp_path / SLICE
    games, boxes, totals, standings = inputs()
    games["game_id"] = boxes["game_id"] = "0022600001"
    players = boxes[["game_id", "team_id", "team_abbr", "pts"]].assign(
        season=SEASON, player_id=[10, 20], player_name=["A", "B"], ast=1
    )
    for name, frame in (("team_game_stats", boxes), ("player_game_stats", players)):
        path = stage / f"raw/{name}/{SLICE.name}.csv"
        path.parent.mkdir(parents=True)
        frame.to_csv(path, index=False)

    # Prepare a pinned prior header for every renewed file. Full season validation
    # is covered separately on restored data, outside this two-team fixture.
    previous = []
    for name in CONTEXT_FILES:
        path = stage / name
        path.parent.mkdir(parents=True)
        path.write_text(HEADERS[str(SLICE / name)] + "\n")
        previous.append(dict(name=path.parent.name, file_sha256=context.digest(path)))
    receipt = dict(
        through="2026-12-01",
        validation=dict(datasets=previous),
        observed_at="2026-12-02T12:00:00Z",
        source_as_of="2026-12-02T12:00:00Z",
        source_schedule_sha256="a" * 64,
        unqualified_metrics={},
    )
    (stage / RECEIPT).write_text(json.dumps(receipt))
    monkeypatch.setattr(context, "build_receipt", lambda *a, **kw: receipt)
    monkeypatch.setattr(context, "_previous_players", lambda root: set())

    originals = {}

    def source(key, name, frame, **scope):
        table = dict(name=name, headers=list(frame), rowSet=frame.values.tolist())
        originals[context.SOURCES.get(key, key)] = json.dumps(
            dict(parameters=dict(LeagueID="00", **scope), resultSets=[table])
        ).encode()

    game_logs = games.rename(
        columns=dict(minutes="MIN", possessions="POSS", team_abbr="TEAM_ABBREVIATION")
    ).assign(SEASON_YEAR=SEASON)
    season = totals.rename(
        columns=dict(games_played="GP", possessions="POSS", wins="W", losses="L", win_pct="W_PCT")
    ).assign(TEAM_ABBREVIATION=["A", "B"])
    source(
        "advanced",
        "TeamGameLogs",
        game_logs.rename(columns=str.upper),
        SeasonYear=SEASON,
        SeasonType=KIND,
        MeasureType="Advanced",
        PerMode="Totals",
    )
    source(
        "season",
        "LeagueDashTeamStats",
        season.rename(columns=str.upper),
        Season=SEASON,
        SeasonType=KIND,
        MeasureType="Advanced",
        PerMode="PerGame",
    )
    division_ranks = [1, 2] if same_division else [1, 1]
    source(
        "standings",
        "Standings",
        standings.rename(columns=str.upper).assign(
            TEAM_ABBREVIATION=["A", "B"],
            DIVISION_RANK=division_ranks,
            GAMES_BACK=[0, 1],
            Streak=["W 1", "L 1"],
            DIVISION=["First", "First" if same_division else "Second"],
        ),
        SeasonYear=SEASON,
        SeasonType=KIND,
    )
    source(
        "bio",
        "LeagueDashPlayerBioStats",
        players[["player_id", "pts", "ast"]].rename(columns=str.upper).assign(GP=1),
        Season=SEASON,
        SeasonType=KIND,
        PerMode="Totals",
    )
    source(
        "directory",
        "PlayerIndex",
        pd.DataFrame(dict(PERSON_ID=[10, 20], FROM_YEAR=2026)),
        Season=SEASON,
        Historical=1,
    )
    for row in players.itertuples():
        source(
            f"commonteamroster/2027/{row.team_id}.json",
            "CommonTeamRoster",
            pd.DataFrame(
                [
                    dict(
                        TeamID=row.team_id,
                        SEASON="2026",
                        PLAYER_ID=row.player_id,
                        PLAYER=row.player_name,
                        NUM="00",
                        POSITION="G" if row.team_id == 3 else "C",
                        HEIGHT="6-4",
                        WEIGHT=200,
                        BIRTH_DATE="Jan 12, 2004",
                        EXP="R",
                        SCHOOL="school",
                    )
                ]
            ),
            TeamID=row.team_id,
            Season="2026",
        )
    result = context.qualify_context(tmp_path, originals.__getitem__, renew=True)
    assert result["rookies"] == result["teams"] == 2
    tables = {}
    for name in CONTEXT_FILES:
        path = stage / name
        assert _header(path) == HEADERS[str(SLICE / name)], name
        frame = pd.read_csv(path, dtype={"jersey_number": str}).sort_values("team_id")
        assert frame.team_id.tolist() == [3, 5]
        tables[path.parent.name] = frame
    for table in ("team_game_advanced", "team_season_advanced"):
        assert tables[table].possessions.tolist() == [100, 99]
        assert tables[table].net_rating.tolist() == [10, -10]
    assert tables["team_season_advanced"].games_played.tolist() == [1, 1]
    assert tables["rosters"].jersey_number.tolist() == ["00", "00"]
    assert tables["rosters"].is_rookie.tolist() == [1, 1]
    assert tables["rosters"].experience_years.tolist() == [0, 0]

    # Bind the application readers to the newly written slice.
    def read_csv(path, **kw):
        return pd.read_csv(stage / path, **kw)

    # Reverse roster order and repeat a player in another game. The join must use player IDs.
    monkeypatch.setenv("DATA_SOURCE", "local")
    monkeypatch.setattr(rosters, "read_csv", read_csv)
    monkeypatch.setattr(rosters, "_prior_players", lambda ids, season: set())
    appearances = players.iloc[[1, 0, 1]].reset_index(drop=True)
    appearances.loc[2, "game_id"] = "0022600002"
    population, _ = rosters.attach_population(appearances, SEASON, {"position", "rookie"})
    assert population.player_id.tolist() == [20, 10, 20]
    assert population.position.tolist() == ["C", "G", "C"]
    assert population.rookie.tolist() == ["yes", "yes", "yes"]

    sides = boxes.assign(
        opponent_team_id=list(reversed(boxes.team_id.tolist())),
        game_date=pd.to_datetime(boxes.game_date),
        season=SEASON,
        season_type=KIND,
    )
    monkeypatch.setattr(ratings, "read_csv", read_csv)
    monkeypatch.setattr(ratings, "data_exists", lambda path: (stage / path).is_file())
    advanced, _ = ratings.ratings(sides, SEASON, KIND)
    assert advanced.possessions.tolist() == [100, 99]
    assert advanced.opp_possessions.tolist() == [99, 100]
    monkeypatch.setattr(ratings, "data_exists", lambda path: False)
    fallback, _ = ratings.ratings(sides, SEASON, KIND)
    assert fallback.season_net_rating.tolist() == [10, -10]
    assert fallback.season_wins.tolist() == [1, 0]

    monkeypatch.setattr(basketball, "read_csv", read_csv)
    fields = {"conference_rank", "division_rank", "standing_pct"}
    rows, _ = basketball.attach(sides, SEASON, KIND, fields)
    for column, expected in (
        ("conference_rank", [1, 2]),
        ("division_rank", division_ranks),
        ("standing_pct", [1.0, 0.0]),
    ):
        assert rows[column].tolist() == expected
        assert rows["opp_" + column].tolist() == expected[::-1]


@pytest.mark.needs_data
def test_format_examples_match_the_published_generation(restored_data):
    from nbatools.operations.daily_evidence import FILES, ROSTER_PROOF, SLICE

    required = {str(SLICE / name) for name in FILES}
    # The original held generation predates supplemental qualification.
    if (restored_data / ROSTER_PROOF).exists():
        required = set(HEADERS)
    for name, expected in HEADERS.items():
        if name in required or (restored_data / name).exists():
            assert _header(restored_data / name) == expected, name


@pytest.mark.needs_data
def test_daily_builders_preserve_published_column_layout(restored_data, tmp_path, monkeypatch):
    """Exercise actual output paths and headers independently of the source fingerprint."""
    from nbatools.operations.daily_evidence import KIND, PROCESSED, RAW, SEASON, SLICE
    from nbatools.pipeline import (
        build_game_features,
        build_league_season_stats,
        build_player_game_features,
        build_schedule_context_features,
        build_team_game_features,
    )

    parent = restored_data / SLICE
    for table in RAW:
        path = parent / "raw" / table / f"{SLICE.name}.csv"
        dest = tmp_path / "data" / path.relative_to(parent)
        dest.parent.mkdir(parents=True)
        shutil.copyfile(path, dest)
    monkeypatch.chdir(tmp_path)
    for builder in (
        build_team_game_features,
        build_game_features,
        build_schedule_context_features,
        build_player_game_features,
        build_league_season_stats,
    ):
        builder.run(SEASON, KIND)
    output = tmp_path / "data/processed"
    expected = {f"{name}/{SLICE.name}.csv" for name in PROCESSED}
    assert {p.relative_to(output).as_posix() for p in output.rglob("*.csv")} == expected
    for path in expected:
        assert _header(output / path) == _header(parent / "processed" / path), path


@pytest.mark.parametrize(
    "file,old,new",
    [
        (
            "data_source.py",
            b"entry.object_key(generation.id, rel_path.as_posix())",
            b"str(rel_path)",
        ),
        ("daily_evidence.py", b"raw/team_game_turnovers/", b"raw/other/"),
        ("daily_update.py", b"previous_generation_id=parent.name", b"previous=parent.name"),
        ("daily_publication.py", b"pending_publication=", b"pending="),
        ("daily_supplements.py", b"files={name: self.files", b"inputs={name: self.files"),
        ("daily_reconciliation.py", b"dict(digest=fingerprint", b"dict(hash=fingerprint"),
        ("daily_reconciliation.py", b"clock_unit=", b"unit="),
        ("daily_reconciliation.py", b"observed=original", b"before=original"),
        ("build_player_game_features.py", b'"pts_last_5"', b'"points_last_5"'),
        ("pull_team_game_stats.py", b'"team_abbr"', b'"abbr"'),
        ("pull_standings_snapshots.py", b'"conference_rank"', b'"seed"'),
        ("pull_team_season_advanced.py", b'"games_played"', b'"gp"'),
        ("pull_rosters.py", b'"jersey_number"', b'"uniform_number"'),
        ("season_context.py", b'roster["is_rookie"]', b'roster["rookie"]'),
        ("season_context.py", b'"off_rating"', b'"ortg"'),
        ("qualify_current_context.py", b'season["possessions"]', b'season["poss"]'),
        ("pull_player_game_starter_roles.py", b'"role_source_trusted"', b'"trusted"'),
        ("qualify_team_turnovers.py", b"box_sha256=", b"box_hash="),
        ("qualify_team_turnovers.py", b"rows.to_csv(index=False)", b"rows.to_csv(index=True)"),
        ("qualify_current_roster.py", b"roles.to_csv(index=False)", b"roles.to_csv(index=True)"),
        ("qualify_current_roster.py", b"nba_official_finalbox.POS", b"other.position"),
        ("data_source.py", b'"metadata/player_names.csv"', b'"metadata/players.csv"'),
        ("generation_publication.py", b'"first_seen"', b'"row"'),
        (
            "generation_publication.py",
            b"GENERATION_MANIFEST_SCHEMA_VERSION = 1",
            b"GENERATION_MANIFEST_SCHEMA_VERSION = 3",
        ),
        ("generation_publication.py", b"POINTER_SCHEMA_VERSION = 1", b"POINTER_SCHEMA_VERSION = 5"),
        ("generation_publication.py", b"nbatools-sha256", b"stored-sha256"),
        (
            "generation_publication.py",
            b"{GENERATIONS_DIR}/{generation}/{relative}",
            b"{GENERATIONS_DIR}/v2/{generation}/{relative}",
        ),
        (
            "qualified_slices.py",
            b"receipt = json.loads(data_read_text(path))",
            b'receipt = json.loads(data_read_text(path))["v2"]',
        ),
        ("qualify_team_turnovers.py", b"schema_version=1", b"schema_version=2"),
        ("qualify_team_turnovers.py", b'proof["recovery"]', b'proof["ledger"]'),
        ("qualify_team_turnovers.py", b"total_tov=", b"total="),
        ("team_turnovers.py", b'proof["total_tov"]', b'proof["total"]'),
        (
            "qualify_current_roster.py",
            b"service.to_csv(index=False)",
            b'service.rename(columns={"experience_years":"years"}).to_csv(index=False)',
        ),
        ("rosters.py", b"raw/player_service/", b"raw/service/"),
        ("rosters.py", b"qualified_slices/{SUFFIX}", b"slices/{SUFFIX}"),
        ("qualify_current_context.py", b'updated["current_inputs"]', b'updated["inputs"]'),
        ("validation_control.py", b'"datasets"', b'"tables"'),
        ("validation_control.py", b'"key_columns"', b'"keys"'),
        ("validation_control.py", b'"home_team_id"', b'"host_team"'),
        ("schemas.py", b'"starter_position_raw"', b'"role"'),
        ("generation_manifest.py", b"REUSE_SCHEMA = 2", b"REUSE_SCHEMA = 3"),
        ("generation_manifest.py", b'"storage_generation"', b'"parent"'),
        ("data_source.py", b'"generation_id"', b'"revision"'),
        ("data_source.py", b'"metadata/active_generation.json"', b'"metadata/current.json"'),
        ("qualified_slices.py", b'"receipt.json"', b'"current.json"'),
        (
            "daily_store.py",
            b'"receipt_sha256": sha(encode(receipt))',
            b'"receipt": sha(encode(receipt))',
        ),
    ],
)
def test_format_guard_detects_real_storage_drift(file, old, new):
    def read(path):
        raw = (ROOT / path).read_bytes()
        if path.endswith("/" + file):
            assert old in raw
            return raw.replace(old, new)
        return raw

    with pytest.raises(AssertionError, match="Stored layout"):
        layout(read)


def test_coordinated_standings_rename_cannot_redefine_format_one():
    """Renaming both rank columns in tandem still breaks the installed reader."""

    def read(path):
        raw = (ROOT / path).read_bytes()
        return raw.replace(b"conference_rank", b"conference_seed").replace(
            b"division_rank", b"division_seed"
        )

    with pytest.raises(AssertionError, match="Stored layout"):
        layout(read)


def test_reader_optimization_and_comments_do_not_require_worker_migration():
    def read(path):
        source = (ROOT / path).read_bytes()
        if path.endswith("/data_source.py"):
            assert b".verified-{generation.manifest_sha256}" in source
            source = source.replace(b".verified-{generation.", b".cached-{generation.")
        if path.endswith("/schemas.py"):
            source = source.replace(
                b"_COVERAGE_DETAIL_KEY_LIMIT = 25", b"_COVERAGE_DETAIL_KEY_LIMIT = 26"
            )
        if path.endswith("/generation_manifest.py"):
            source = source.replace(b"planned_candidate_puts", b"estimated_puts")
        if path.endswith("/pull_standings_snapshots.py"):
            source = source.replace(b"REQUEST_TIMEOUT = 30", b"REQUEST_TIMEOUT = 45")
        return source if path == model.CONTRACT else b"# revised docs\n" + source

    layout(read)
