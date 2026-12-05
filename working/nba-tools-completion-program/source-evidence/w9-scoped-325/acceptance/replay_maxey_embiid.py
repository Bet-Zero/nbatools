"""Replay the Maxey–Embiid candidate evidence against local pinned inputs."""

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile


GENERATION = "qualified-current-core-2026-v1-20261205"
LOCKED_RUNTIME = "b13e551fc8ba5ab63526fde2b14be870561fd107"
MANIFEST = "709c018da117d56db97f4379600de7340f9bc599dba7d925949e3fefe80fbfeb"
SHARED_CANDIDATE_MANIFEST = "c09e95955099e3084c9fb46c9420d9a82304011824af542a77a065ece12a058c"
SCOPE = "2026-27_regular_season"
PINNED_INPUTS = {
    "receipt.json": "b879c57d256b952f3d96ff5e57af88f7d02ef89fd96d263228ce5452a916f44f",
    f"raw/player_game_stats/{SCOPE}.csv": "f0510c28eb063bb2c75faf4e67749e5499b7a1e977d907370d638ddc6bc05024",
    f"raw/player_game_availability/{SCOPE}.csv": "a10a7baa943c5f24ab1c5264a065c1c30e54948e5547fb209954fe4ab98b67bc",
    f"raw/team_game_stats/{SCOPE}.csv": "b8baeb7313a979b41c14cae866377aa005994a10dafb249fb93d3ac52d908c86",
}
MAXEY, EMBIID, PHI = 1630178, 203954, 1610612755
BROAD = "How has Tyrese Maxey played when Joel Embiid was out this season?"
BOUNDED = "Tyrese Maxey points without Joel Embiid on December 2 2026"


def read(path, expected):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == expected, f"Changed evidence: {path}"
    return raw


def game_id(row):
    return str(int(row["game_id"])).zfill(10)


def run(repo, runtime):
    revision = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    assert revision == LOCKED_RUNTIME
    generation = runtime / "data" / "generations" / GENERATION
    active = json.loads((runtime / "data/metadata/active_generation.json").read_bytes())
    assert (active["generation_id"], active["manifest_sha256"]) == (GENERATION, MANIFEST)
    read(generation / "metadata/generation_manifest.json", MANIFEST)
    slice_root = generation / "qualified_slices" / SCOPE
    inputs = {name: read(slice_root / name, digest) for name, digest in PINNED_INPUTS.items()}
    receipt = json.loads(inputs["receipt.json"])
    assert (receipt["season"], receipt["season_type"], receipt["through"]) == (
        "2026-27", "Regular Season", "2026-12-03",
    )

    def rows(dataset):
        return list(csv.DictReader(inputs[f"raw/{dataset}/{SCOPE}.csv"].decode().splitlines()))

    appearances = rows("player_game_stats")
    tags = rows("player_game_availability")
    teams = {game_id(r): r for r in rows("team_game_stats") if int(r["team_id"]) == PHI}
    maxey = {game_id(r): r for r in appearances if int(r["player_id"]) == MAXEY and float(r["minutes"]) > 0}
    embiid = {game_id(r): r for r in appearances if int(r["player_id"]) == EMBIID and float(r["minutes"]) > 0}
    observed = {game_id(r): r for r in tags if int(r["player_id"]) == EMBIID}
    assert set(maxey) <= set(teams) and len(maxey) == 22
    population = {"embiid_appeared_for_phi": [], "embiid_exact_inactive_for_phi": [], "unresolved_in_candidate": []}
    for identity, player in sorted(maxey.items(), key=lambda pair: pair[1]["game_date"]):
        team = teams[identity]
        assert int(team["team_id"]) == int(player["team_id"]) == PHI
        row = {"game_id": identity, "date": team["game_date"], "opponent": team["opponent_team_abbr"]}
        status = observed.get(identity)
        if identity in embiid:
            assert int(embiid[identity]["team_id"]) == PHI and (status is None or status["participation_state"] == "played")
            key = "embiid_appeared_for_phi"
        elif status:
            assert int(status["team_id"]) == PHI and status["participation_state"] == "did_not_play"
            key = "embiid_exact_inactive_for_phi"
            row.update(source=status["source"], source_sha256=status["source_sha256"])
        else:
            key = "unresolved_in_candidate"
        population[key].append(row)
    assert [len(x) for x in population.values()] == [15, 3, 4]
    assert {x["game_id"] for x in population["unresolved_in_candidate"]} == {
        "0022600055", "0022600117", "0022600236", "0022600288",
    }

    retained = repo / "working/nba-tools-completion-program/source-evidence/rollover-2026-27"
    traditional = "readiness-reassessment/sources/boxscoretraditionalv3_0022600117.json"
    traditional_pin = "d5b62fec9669b76d15e25fe02f74562ceaa246e2928bc8207adafe1f590a49df"
    summary_zip = "recovery-capture-20261104/supplementary-sources.zip"
    summary_zip_pin = "e2e5dff5ac60cdbb93371556490d5117d40012e452d47ea837092b8dccd53de1"
    summary_member = "summaries/0022600117.json"
    summary_pin = "23b4c9d70ca44819aaea0c1b2d26dfbdda4361df268e800a92cb2696a6398e78"
    t = json.loads(read(retained / traditional, traditional_pin))
    read(retained / summary_zip, summary_zip_pin)
    with ZipFile(retained / summary_zip) as archive:
        summary_body = archive.read(summary_member)
    assert sha256(summary_body).hexdigest() == summary_pin
    s = json.loads(summary_body)
    box = s["boxScoreSummary"]
    assert t["boxScoreTraditional"]["gameId"] == box["gameId"] == "0022600117"
    assert t["meta"]["time"] < box["gameTimeUTC"] < s["meta"]["time"]
    thome = t["boxScoreTraditional"]["homeTeam"]
    shome = box["homeTeam"]
    assert thome["teamId"] == shome["teamId"] == PHI
    traditional_row, = (p for p in thome["players"] if p["personId"] == EMBIID)
    summary_listing, = (p for p in shome["players"] if p["personId"] == EMBIID)
    assert (traditional_row["comment"], traditional_row["statistics"]["minutes"]) == ("Inactive - Injury/Illness", "")
    assert not any(p["personId"] == EMBIID for p in shome["inactives"])
    assert "statistics" not in summary_listing
    assert (box["gameStatus"], shome["score"], box["awayTeam"]["score"]) == (3, 93, 106)

    os.environ.update(DATA_SOURCE="local", NBATOOLS_DATA_ROOT=str(runtime))
    from fastapi.testclient import TestClient
    from nbatools.api import app

    client = TestClient(app)

    def response(question):
        response = client.post("/query", json={"query": question})
        assert response.status_code == 200
        return response.json()

    broad, bounded = response(BROAD), response(BOUNDED)
    broad_result, bounded_result = broad["result"], bounded["result"]
    assert broad["route"] == bounded["route"] == "player_game_summary"
    assert (broad["result_status"], broad["result_reason"], broad_result["sections"]) == ("no_result", "unsupported", {})
    assert broad["notes"] == ["Incomplete game-day participation coverage for Joel Embiid"]
    expected = maxey["0022600328"]
    assert expected["game_date"] == "2026-12-02" and expected["opponent_team_abbr"] == "DEN"
    assert observed["0022600328"]["participation_state"] == "did_not_play"
    assert bounded["result_status"] == "ok" and bounded["current_through"] == receipt["through"]
    total, = bounded_result["sections"]["summary"]
    game, = bounded_result["sections"]["game_log"]
    assert (game_id(game), game["game_date"], game["team_abbr"], game["opponent_team_abbr"]) == ("0022600328", "2026-12-02", "PHI", "DEN")
    metrics = {k: int(expected[k]) for k in ("pts", "reb", "ast")}
    assert metrics == {"pts": 26, "reb": 11, "ast": 7}
    assert {k: game[k] for k in metrics} == metrics
    assert (total["player_name"], total["games"], total["pts_sum"], total["pts_avg"], total["reb_sum"], total["ast_sum"]) == ("Tyrese Maxey", 1, 26, 26, 11, 7)
    scope = bounded_result["metadata"]["data_scope"]
    assert scope["through"] == receipt["through"] and scope["source_as_of"] == receipt["source_as_of"]
    assert scope["kind"] == "qualified_snapshot" and scope["live"] is False and scope["full_season"] is False

    return {
        "runtime_commit": revision,
        "candidate": {"generation": GENERATION, "local_manifest_sha256": MANIFEST, "reviewed_shared_manifest_sha256": SHARED_CANDIDATE_MANIFEST, "slice_input_sha256": PINNED_INPUTS},
        "scope": dict(scope, team_id=PHI, player_id=MAXEY, condition_player_id=EMBIID),
        "phi_finals_in_cutoff": len(teams),
        "maxey_phi_positive_appearances": len(maxey),
        "phi_finals_outside_maxey_positive_sample": [
            {"game_id": identity, "date": teams[identity]["game_date"], "opponent": teams[identity]["opponent_team_abbr"]}
            for identity in sorted(set(teams) - set(maxey))
        ],
        "embiid_game_populations": population,
        "retained_unresolved_0117": {
            "traditional": {"path": traditional, "sha256": traditional_pin, "source_as_of": t["meta"]["time"], "condition_player_comment": traditional_row["comment"], "condition_player_minutes": traditional_row["statistics"]["minutes"]},
            "summary": {"zip": summary_zip, "zip_sha256": summary_zip_pin, "member": summary_member, "sha256": summary_pin, "source_as_of": s["meta"]["time"], "scheduled_tipoff": box["gameTimeUTC"], "final_score": {"PHI": shome["score"], "DET": box["awayTeam"]["score"]}, "condition_player_listed": True, "condition_player_explicit_inactive": False, "condition_player_minutes_present": False},
            "disposition": "The explicit pre-tipoff Traditional inactive row and later Summary listing require reconciliation. The Summary listing supplies no on-court minutes. This candidate admits neither a played nor an inactive state for the game.",
        },
        "broad_query": {"query": BROAD, "route": broad["route"], "result_status": broad["result_status"], "result_reason": broad["result_reason"], "notes": broad["notes"], "applied_filters": broad_result["metadata"]["applied_filters"], "sections": broad_result["sections"]},
        "bounded_query": {"query": BOUNDED, "route": bounded["route"], "game_id": game_id(game), "date": game["game_date"], "team": game["team_abbr"], "opponent": game["opponent_team_abbr"], "games": total["games"], "points": total["pts_sum"], "ppg": total["pts_avg"], "rebounds": total["reb_sum"], "assists": total["ast_sum"], "source_minutes": expected["minutes"], "condition_player_state": observed["0022600328"]["participation_state"], "condition_player_source_sha256": observed["0022600328"]["source_sha256"], "applied_filters": bounded_result["metadata"]["applied_filters"]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("runtime", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.repo, args.runtime), indent=2, sort_keys=True))
