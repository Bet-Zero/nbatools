"""Only season-bound directory entries supplement the direct roster."""

import hashlib
import json
from collections import Counter

import pandas as pd
import pytest

from nbatools.data.generation_manifest import GenerationFile
from nbatools.data.participation import rosters
from tools.qualify_historical_directory import observations, player_index, qualify


def test_requires_pinned_predecessor_and_complete_historical_directory(tmp_path):
    with pytest.raises(ValueError, match="predecessor"):
        qualify(tmp_path, "0" * 64, tmp_path / "stage", tmp_path / "source")
    params = dict(Season="2026-27", LeagueID="00", Historical=1, TeamID=0, Active=0)

    def document(rows):
        table = dict(
            name="PlayerIndex",
            headers=["PERSON_ID", "FROM_YEAR", "TO_YEAR", "POSITION"],
            rowSet=rows,
        )
        return dict(resource="playerindex", parameters=params, resultSets=[table])

    record = [1, "1998", "2000", "G-F"]
    assert player_index(document([record])) == {1: (1998, 2000, "G-F")}
    for rows in (
        [record, record],
        [[1, 2012, 2011, "G"]],
        [[1, 1996, 2027, "G"]],
        [[1, 1996, 2000, "PG"]],
    ):
        with pytest.raises(ValueError):
            player_index(document(rows))
    params["Historical"] = 0
    with pytest.raises(ValueError, match="scope"):
        player_index(document([record]))


def test_position_only_for_the_last_season_and_debut_requires_played_evidence():
    index = {
        1: (2005, 2012, "G"),
        2: (2012, 2015, "G"),
        3: (2012, 2012, "G-F"),
        4: (2012, 2013, "F"),
        5: (2011, 2014, "G"),
        6: (2012, 2013, "F"),
        7: (2012, 2012, float("nan")),
        8: (2011, 2012, "F"),
        9: (2012, 2012, "F"),
    }
    # Prior includes playoff-only listings and logs with a rounded zero.
    prior, positive = {2}, {1, 2, 3, 5, 6, 9}
    traits = pd.DataFrame(
        dict(position=["G", "F", "F"], experience_years=[4, 1, 0]), index=[6, 8, 9]
    )
    counts = Counter()
    results = list(
        observations("2012-13", index, traits, dict.fromkeys(index, 2), positive, prior, counts)
    )
    assert results == [
        ("2012-13", 1, "G", ""),
        ("2012-13", 3, "G-F", "rookie"),
        ("2012-13", 6, "", "conflict"),
    ]
    assert counts["confirmed_positions"] == 2 and counts["confirmed_rookies"] == 1
    index[8] = (2011, 2012, "G")
    with pytest.raises(ValueError, match="position"):
        list(observations("2012-13", index, traits, {8: 1}, positive, prior, counts))
    with pytest.raises(ValueError, match="outside"):
        list(observations("2013-14", index, traits, {8: 1}, positive, prior, counts))


def test_changed_input_breaks_qualification_even_when_the_old_table_survives(monkeypatch, tmp_path):
    source = tmp_path / "playerindex.json"
    source.write_text("{}")
    table = tmp_path / "index.csv"
    table.write_text("season,player_id,position,decision\n2009-10,6,,rookie\n")
    proof = tmp_path / "proof.json"
    files = {
        rosters.DIRECTORY_SOURCE: source,
        rosters.DIRECTORY_TABLE: table,
        rosters.DIRECTORY_PROOF: proof,
    }
    fake_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    monkeypatch.setattr(rosters, "DIRECTORY_SHA256", fake_sha)
    # Real data uses all four inputs for each of the thirty covered seasons.
    monkeypatch.setattr(rosters, "HISTORICAL", ("2009-10",))
    inputs = [
        "raw/rosters/2009-10.csv",
        "raw/player_game_stats/2009-10_regular_season.csv",
        "raw/player_game_stats/2009-10_playoffs.csv",
        "raw/player_season_advanced/2009-10_regular_season.csv",
    ]
    inventory = {n: GenerationFile(2, "f" * 64) for n in inputs}
    inventory[rosters.DIRECTORY_TABLE] = GenerationFile(2, "a" * 64)
    info = dict(
        schema_version=1,
        source_sha256=fake_sha,
        table_sha256="a" * 64,
        inputs_sha256=rosters.directory_inputs(inventory),
    )
    proof.write_text(json.dumps(info))
    monkeypatch.setattr(rosters, "inventory", lambda: inventory)

    def verify(key, *, expected_sha256=None):
        if expected_sha256:
            assert hashlib.sha256(files[key].read_bytes()).hexdigest() == expected_sha256
        return files[key]

    monkeypatch.setattr(rosters, "verify", verify)
    monkeypatch.setattr(rosters, "read_csv", lambda path, **kw: pd.read_csv(files[path], **kw))
    assert rosters._historical_directory().player_id.tolist() == [6]
    for path in inputs + [rosters.DIRECTORY_TABLE]:
        prior = inventory[path]
        inventory[path] = GenerationFile(2, "b" * 64)
        with pytest.raises(ValueError, match="dependencies"):
            rosters._historical_directory()
        inventory[path] = prior
