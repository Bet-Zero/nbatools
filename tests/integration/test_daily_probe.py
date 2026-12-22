import csv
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
        assert "turnovers" not in actual["current_record"]
    if restored_data.name.startswith("ratings-"):
        assert "turnovers" not in actual["current_record"]
    if (restored_data / "metadata/team-turnovers/2026-27_regular_season.json").is_file():
        # The probe reads the original TeamGameLogs. Check the qualified credits
        # for exactly those games, keeping the original dated reference as well.
        qualified = restored_data / "raw/team_game_turnovers/2026-27_regular_season.csv"
        with qualified.open() as stream:
            sides = [row for row in csv.DictReader(stream) if row["team_abbr"] == "LAL"]
        assert sum(int(r["tov"]) for r in sides if r["game_date"] <= "2026-12-10") == 390
        assert sorted(r["game_id"] for r in sides) == actual["current_record"]["game_ids"]
        assert actual["current_record"]["turnovers"] == sum(int(row["tov"]) for row in sides)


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

    qualified = dict(expected, turnovers=21)
    for value in (None, 0, True, 20, "21", 21):
        response["result"]["matched"]["totals"]["tov"] = value
        if value == 21:
            assert _check_answer(response, qualified, "current_record", "current") == qualified
        else:
            with pytest.raises(ValueError, match="Served answer"):
                _check_answer(response, qualified, "current_record", "current")


def test_official_turnovers_require_the_exact_slice_and_sampled_games(tmp_path, monkeypatch):
    import json
    from zipfile import Path as ZipPath
    from zipfile import ZipFile

    from tools import daily_probe as probe

    receipt = tmp_path / probe.SLICE / probe.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(b'{"version":"original"}')
    key = probe.sha(receipt.read_bytes())
    evidence = tmp_path / f"metadata/team-turnovers/{probe.SLICE.name}.json"
    original = tmp_path / f"raw/team_turnover_sources/{probe.SLICE.name}/base.json"
    assert probe._team_turnovers(tmp_path, 1, ["a"]) is None
    evidence.parent.mkdir(parents=True)
    evidence.write_text(json.dumps(dict(receipt_sha256=key)))
    source = dict(headers=["GAME_ID", "TEAM_ID", "TOV"], rowSet=[["a", 1, 13.0], ["a", 2, 14]])
    original.parent.mkdir(parents=True)
    original.write_text(json.dumps(dict(resultSets=[source])))
    monkeypatch.setattr(probe, "TURNOVER_SOURCE", probe.sha(original.read_bytes()))
    monkeypatch.setattr(probe, "TURNOVER_SLICE", key)
    assert probe._team_turnovers(tmp_path, 1, ["a"]) == 13
    with ZipFile(tmp_path / "sample.zip", "w") as archive:
        for path in (receipt, original, evidence):
            archive.write(path, path.relative_to(tmp_path))
    with ZipFile(tmp_path / "sample.zip") as archive:
        assert probe._team_turnovers(ZipPath(archive), 1, ["a"]) == 13
    with pytest.raises(ValueError, match="sampled games"):
        probe._team_turnovers(tmp_path, 1, ["b"])
    original.write_bytes(b"changed official archive")
    with pytest.raises(ValueError, match="Unverified"):
        probe._team_turnovers(tmp_path, 1, ["a"])
    receipt.write_bytes(b'{"version":"new schedule"}')
    assert probe._team_turnovers(tmp_path, 1, ["a"]) is None


def test_rolling_turnover_proof_cannot_disappear_or_go_stale(tmp_path):
    import json

    from tools import daily_probe as probe

    receipt = tmp_path / probe.SLICE / probe.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(
        b'{"current_inputs":{"files":{"teamgamelogs/2027/regular-season_base_totals.json":"bad"}}}'
    )
    with pytest.raises(ValueError, match="Missing current turnover proof"):
        probe._team_turnovers(tmp_path, 1, ["a"])
    evidence = tmp_path / f"metadata/team-turnovers/{probe.SLICE.name}.json"
    evidence.parent.mkdir(parents=True)
    evidence.write_text(json.dumps(dict(receipt_sha256="0" * 64)))
    original = tmp_path / f"raw/team_turnover_sources/{probe.SLICE.name}/base.json"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"{}")
    with pytest.raises(ValueError, match="Unverified turnover evidence"):
        probe._team_turnovers(tmp_path, 1, ["a"])


@pytest.mark.parametrize("approved", [True, False])
def test_roster_probe_rejects_stale_and_incomplete_answers(approved):
    from types import SimpleNamespace

    from tools.daily_probe import _check_roster

    class Client:
        def post(self, path, *, json):
            assert path == "/structured-query"
            starter = json["player_ids"] == [203076]
            if starter and not approved:
                return SimpleNamespace(
                    status_code=422, json=lambda: dict(ok=False, error="missing_evidence")
                )
            ids = ["0022601218"] if starter else ["0022600192", "0022600029"]
            result = dict(
                generation="current",
                complete=approved,
                matched=dict(games=len(ids) if approved else 0, total=6 if starter else 2),
                rows=[dict(game_ids=ids)] if approved else [],
            )
            return SimpleNamespace(status_code=200, json=lambda: dict(ok=True, result=result))

    _check_roster(Client(), "current", approved=approved)
    with pytest.raises(ValueError, match="starter or service"):
        _check_roster(Client(), "current", approved=not approved)
