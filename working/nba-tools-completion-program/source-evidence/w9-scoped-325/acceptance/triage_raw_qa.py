"""Account for every cutoff candidate difference against the archived full-corpus pair."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean


def report(root):
    summary = json.loads((root / "summary.json").read_bytes())
    body = (root / "report.jsonl").read_bytes()
    rows = {row["id"]: row for row in map(json.loads, body.splitlines())}
    assert len(rows) == summary["case_count"] == 621
    assert set(rows) == set(summary["case_ids"])
    return summary, rows, hashlib.sha256(body).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "candidate", "raw", "out"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    baseline, old, baseline_hash = report(args.base)
    candidate, new, candidate_hash = report(args.candidate)
    assert baseline["corpus_sha256"] == candidate["corpus_sha256"]
    assert baseline["selected_cases_sha256"] == candidate["selected_cases_sha256"]
    assert candidate["data_generation"] == "qualified-current-core-2026-v1-20261205"

    def csv_rows(kind):
        path = args.raw / kind / "2026-27_regular_season.csv"
        with path.open(newline="") as stream:
            return list(csv.DictReader(stream))

    p, t, games = map(csv_rows, ("player_game_stats", "team_game_stats", "games"))
    assert len(games) == 325 and len({r["game_id"] for r in p}) == 325
    assert len(t) == 650 and len(p) == 7182
    assert max(r["game_date"] for r in p) == "2026-12-03"

    def played(pid):
        return [r for r in p if int(r["player_id"]) == pid and float(r["minutes"]) > 0]

    def at(case, section, index=0):
        return new[case]["sections"][section][index]

    def fails(row):
        return [v["name"] for v in row["expectation_results"]["checks"] if v["status"] == "fail"]

    def check_peak(case, stat, rows=p):
        row = at(case, "leaderboard")
        picked = next(
            r
            for r in rows
            if int(r["game_id"]) == int(row["game_id"])
            and int(r.get("player_id", r["team_id"]))
            == int(row.get("player_id", row.get("team_id")))
        )
        assert row[stat] == int(picked[stat]) == max(int(r[stat]) for r in rows)
        evidence = {"game_id": picked["game_id"], stat: row[stat], "team_abbr": picked["team_abbr"]}
        if "player_id" in picked:
            assert row["player_name"] == picked["player_name"]
            evidence["player_id"] = picked["player_id"]
        if "opponent_pts" in row:
            other = next(
                r
                for r in t
                if r["game_id"] == picked["game_id"] and r["team_id"] != picked["team_id"]
            )
            assert row["opponent_pts"] == int(other["pts"])
            evidence["opponent_pts"] = row["opponent_pts"]
        return evidence

    positives = {}
    for key, stat in {
        "most_assists_single_game": "ast",
        "most_rebounds_single_game": "reb",
        "most_rebounds_single_game_this_year_public_sweep": "reb",
        "top_scoring_games_single_game_007": "pts",
    }.items():
        positives[key] = check_peak(key, stat)
    for key in ("highest_team_scoring_games_single_game_007", "most_points_by_team_in_game_007"):
        positives[key] = check_peak(key, "pts", t)
    key = "highest_scoring_teams_season_leader_boundary_007"
    abbrs = {r["team_abbr"] for r in t}
    ppga = {abbr: mean(int(r["pts"]) for r in t if r["team_abbr"] == abbr) for abbr in abbrs}
    leader = at(key, "leaderboard")
    # Teams must reach 70% of the current max games played for the default rate ranking.
    gp = Counter(r["team_abbr"] for r in t)
    assert gp[leader["team_abbr"]] >= 0.7 * max(gp.values())
    assert abs(leader["pts_per_game"] - ppga[leader["team_abbr"]]) < 0.00001
    assert ppga[leader["team_abbr"]] == max(
        ppga[k] for k in ppga if gp[k] >= 0.7 * max(gp.values())
    )
    positives[key] = {"team": leader["team_abbr"], "ppg": leader["pts_per_game"]}
    key = "jokic_triple_double_count"
    tds = [
        r
        for r in played(203999)
        if sum(int(r[k]) >= 10 for k in ("pts", "reb", "ast", "stl", "blk")) >= 3
    ]
    assert at(key, "count")["count"] == len(tds)
    assert {int(r["game_id"]) for r in new[key]["sections"]["finder"]} == {
        int(r["game_id"]) for r in tds
    }
    positives[key] = {"games": sorted(r["game_id"] for r in tds)}
    for key in (
        "luka_stats_this_season_public_sweep",
        "pqa_player_stats_sentence_luka_played",
        "pqa_player_stats_synonym_luka_averages",
        "k12_n1",
    ):
        pid = 201939 if key == "k12_n1" else 1629029
        ps = played(pid)
        summary = at(key, "summary")
        assert summary["games"] == len(ps)
        assert summary["pts_sum"] == sum(int(r["pts"]) for r in ps)
        assert abs(summary["pts_avg"] - mean(int(r["pts"]) for r in ps)) < 0.0005
        positives[key] = {
            "player_id": pid,
            "games": summary["games"],
            "points": summary["pts_sum"],
            "ppg": summary["pts_avg"],
        }
    key = "question_form_lebron_durant_comparison_wave2b"
    comp = at(key, "comparison")
    assert (
        comp["metric"] == "games"
        and comp["LeBron James"] == len(played(2544))
        and comp["Kevin Durant"] == len(played(201142))
    )
    positives[key] = {"games": {"2544": len(played(2544)), "201142": len(played(201142))}}
    key = "celtics_against_east_record_wave4"
    east = {
        "ATL",
        "BOS",
        "BKN",
        "CHA",
        "CHI",
        "CLE",
        "DET",
        "IND",
        "MIA",
        "MIL",
        "NYK",
        "ORL",
        "PHI",
        "TOR",
        "WAS",
    }
    outcomes = Counter(
        r["wl"] for r in t if r["team_abbr"] == "BOS" and r["opponent_team_abbr"] in east
    )
    s = at(key, "summary")
    assert (s["wins"], s["losses"], s["games"]) == (
        outcomes["W"],
        outcomes["L"],
        sum(outcomes.values()),
    )
    positives[key] = {"wins": s["wins"], "losses": s["losses"], "games": s["games"]}
    maxima = {}
    for key, table, field, minimum in (
        ("b1_best_three_point_pct_minimum_attempts", p, "player_id", 300),
        ("b1_team_three_point_pct_minimum_attempts", t, "team_id", 3000),
    ):
        totals = Counter()
        for row in table:
            totals[row[field]] += int(row["fg3a"])
        assert max(totals.values()) < minimum
        maxima[key] = {
            "maximum_attempts": max(totals.values()),
            "requested_minimum_attempts": minimum,
        }
    receipt = []
    historic = {
        "bucks_without_giannis",
        "knicks_without_brunson",
        "pqa_availability_synonym_reaves_available",
        "anthony_davis_without_lebron_summary",
    }
    date = {"most_points_last_night", "fan_playoff_stats_this_year_honest_season"}
    quality = {"tatum_good_teams", "tatum_playoff_teams_summary", "tatum_versus_good_teams_wave5"}
    for key in candidate["failed_case_ids"]:
        x, y = new[key], old[key]
        notes = x["notes"]
        scope = x["metadata"].get("data_scope")
        evidence = {}
        assert fails(x)
        if key in positives:
            assert (
                x["result_status"] == "ok"
                and scope["through"] == "2026-12-03"
                and scope["live"] is False
            )
            kind = (
                "superseded_no_data_control" if key == "k12_n1" else "prior_season_expected_numbers"
            )
            evidence = positives[key]
        elif key in maxima:
            assert x["result_reason"] == "no_match"
            kind = "cutoff_threshold_unmet"
            evidence = maxima[key]
        elif key in historic:
            assert all(
                x[k] == y[k]
                for k in ("route", "result_status", "result_reason", "sections", "answer_summary")
            )
            kind = "unchanged_historical_gap"
        elif key in date:
            assert x["result_reason"] == "no_data"
            kind = "outside_qualified_date_or_season_type"
        elif key in quality:
            assert (
                x["result_reason"] == "no_data"
                and x["metadata"]["opponent_quality"]["definition"]["source"]
                == "standings_snapshots"
            )
            kind = "current_standings_dependency_unavailable"
        elif key == "maxey_without_embiid_summary":
            assert x["result_reason"] == "unsupported" and any(
                "Incomplete game-day participation" in n for n in notes
            )
            kind = "current_participation_dependency_unavailable"
        else:
            assert x["result_reason"] == "no_data" and scope["through"] == "2026-12-03"
            if any("This query operation" in n for n in notes):
                kind = "current_route_outside_qualified_scope"
            elif any("no qualified data scope" in n for n in notes):
                kind = "current_condition_outside_qualified_scope"
            elif any(
                "player_season_advanced" in n
                or any(rate in n for rate in ("off_rating", "def_rating", "net_rating", "pace"))
                for n in notes
            ):
                kind = "current_advanced_dependency_unavailable"
            elif any("starter_roles" in n for n in notes):
                kind = "current_role_dependency_unavailable"
            else:
                assert any("Qualified coverage is unavailable for" in n for n in notes)
                kind = "current_derived_metric_outside_qualified_scope"
        receipt.append(
            {
                "id": key,
                "query": x["query"],
                "disposition": kind,
                "baseline_passed": not fails(y),
                "candidate_failed_assertions": fails(x),
                "baseline_result": y["result_reason"] or y["result_status"],
                "candidate_result": x["result_reason"] or x["result_status"],
                "evidence": evidence,
                "candidate_notes": notes,
            }
        )
    assert len(receipt) == 69 and [r["id"] for r in receipt if r["baseline_passed"]] == ["k12_n1"]
    observed_changes = [
        key
        for key, x in new.items()
        if any(
            x[f] != old[key][f]
            for f in ("route", "result_status", "result_reason", "sections", "answer_summary")
        )
    ]
    assert len(observed_changes) == 85
    unscoped_diff = [key for key in observed_changes if not new[key]["metadata"].get("data_scope")]
    assert unscoped_diff == ["maxey_without_embiid_summary"]
    args.out.write_text(
        json.dumps(
            {
                "baseline": {
                    "commit": baseline["source_commit"],
                    "generation": baseline["data_generation"],
                    "report_sha256": baseline_hash,
                },
                "candidate": {
                    "commit": candidate["source_commit"],
                    "generation": candidate["data_generation"],
                    "report_sha256": candidate_hash,
                },
                "corpus_sha256": candidate["corpus_sha256"],
                "cases": 621,
                "expectations_passed": 552,
                "failed_expectations": 69,
                "observable_changes": 85,
                "observable_changes_with_passing_candidate_expectations": len(
                    set(observed_changes) - set(candidate["failed_case_ids"])
                ),
                "dispositions": dict(Counter(r["disposition"] for r in receipt)),
                "unscoped_comparison_differences": unscoped_diff,
                "rows": receipt,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
