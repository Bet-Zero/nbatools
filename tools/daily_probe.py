"""Probe the local API in a fresh process and compare it with raw-score calculations."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from nbatools.operations.daily_evidence import (
    KIND,
    RECEIPT,
    SEASON,
    SLICE,
    TURNOVER_SOURCES,
    answer_fingerprint,
    sha,
)
from nbatools.operations.deployment_monitoring import SmokeCase, fetch_http
from nbatools.operations.production_monitoring import (
    NETWORK_TIMEOUT_GRACE_SECONDS,
    ProductionMonitorCase,
    default_production_monitor_cases,
    run_production_monitor,
)

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = {
    "historical": dict(player_ids=[203999], calculation="total", metric="pts", season="2023-24"),
    "current_record": dict(
        subject="team", team_ids=[1610612747], calculation="record", metric="pts"
    ),
    "current_blocks": dict(player_ids=[1641705], calculation="total", metric="blk"),
    "current_assists": dict(player_ids=[203076], calculation="total", metric="ast"),
}
QUERIES = {key: {"season": SEASON, "season_type": KIND, **case} for key, case in SAMPLES.items()}
# The initial layer predates recurrent source bindings and uses these exact pins.
TURNOVER_SLICE = "57af3cbea681a3dc77fe3c1f10dfc4d83a4d4d9cea658e76de964b7e99fe5d8a"
TURNOVER_SOURCE = "3a453aec51e5d5f46857dd76fecbce31dc0d80e86780bfda10c17585ee0ac1aa"


def _rows(root, season, dataset):
    folder = root / SLICE if season == SEASON else root
    with (folder / "raw" / dataset / f"{season}_regular_season.csv").open() as stream:
        yield from csv.DictReader(stream)


def _team_turnovers(root, team_id, games):
    """Cross-check the served total directly against the official TeamGameLogs archive."""
    evidence = root / f"metadata/team-turnovers/{SLICE.name}.json"
    receipt = (root / SLICE / RECEIPT).read_bytes()
    binding = json.loads(receipt).get("current_inputs")
    if not evidence.is_file():
        if binding is not None:
            raise ValueError("Missing current turnover proof")
        return None
    pin = sha(receipt)
    proof = json.loads(evidence.read_bytes())
    expected_source = TURNOVER_SOURCE
    if pin != TURNOVER_SLICE:
        if binding is None:
            return None
        expected_source = binding["files"][TURNOVER_SOURCES["base"]]
    raw = (root / f"raw/team_turnover_sources/{SLICE.name}/base.json").read_bytes()
    if sha(raw) != expected_source or proof["receipt_sha256"] != pin:
        raise ValueError("Unverified turnover evidence")
    original = json.loads(raw)["resultSets"][0]
    rows = [dict(zip(original["headers"], values, strict=True)) for values in original["rowSet"]]
    matching = [row for row in rows if row["TEAM_ID"] == team_id]
    if sorted(row["GAME_ID"] for row in matching) != sorted(games):
        raise ValueError("Official turnovers differ from the sampled games")
    return sum(int(row["TOV"]) for row in matching)


def reference_samples(root: Path):
    """No engine imports. Compute each sample directly from both scores and the source box."""
    expected = {}
    for key, query in QUERIES.items():
        season = query["season"]
        team = query.get("subject") == "team"
        identity = "team_id" if team else "player_id"
        who = query[f"{identity}s"][0]
        scores = {
            (r["game_id"], r["team_id"]): int(r["pts"])
            for r in _rows(root, season, "team_game_stats")
        }
        games = []
        total = wins = 0
        for row in _rows(root, season, "team_game_stats" if team else "player_game_stats"):
            if int(row[identity]) == who:
                gid = row["game_id"]
                games.append(gid)
                total += int(row[query["metric"]])
                wins += scores[gid, row["team_id"]] > scores[gid, row["opponent_team_id"]]
        if not games or len(games) != len(set(games)):
            raise ValueError(f"Missing or duplicate sample games for {key}")
        expected[key] = dict(
            game_ids=sorted(games),
            total=total,
            games=len(games),
            wins=wins,
            losses=len(games) - wins,
            value=wins / len(games) if team else total,
            cutoff=max(r["game_date"] for r in _rows(root, season, "games")),
        )
        if team:
            turnovers = _team_turnovers(root, who, games)
            if turnovers is not None:
                expected[key]["turnovers"] = turnovers
    return expected


def answer_hashes(samples):
    return {key: sha(json.dumps(row, sort_keys=True).encode()) for key, row in samples.items()}


def _check_answer(document, sample, name, generation):
    result = document["result"]
    (row,) = result["rows"]
    query = QUERIES[name]
    identity = "team_id" if "team_ids" in query else "player_id"
    observed = {field: result["matched"][field] for field in ("games", "total", "wins", "losses")}
    observed.update(game_ids=sorted(row["game_ids"]), value=row["value"], cutoff=result["cutoff"])
    if name == "current_record":
        turnovers = result["matched"]["totals"]["tov"]
        if turnovers is not None:
            observed["turnovers"] = turnovers
    if (
        document["ok"] is not True
        or result["generation"] != generation
        or result["complete"] is not True
        or row[identity] != query[f"{identity}s"][0]
        or any(type(value) is bool for value in observed.values())
        or (sample is not None and observed != sample)
    ):
        raise ValueError(f"Served answer differs from the independent raw check for {name}")
    return observed


def _monitor(base_url, generation, fetcher):
    """Run identical checks on a local rehearsal and an authorized scheduled publication."""
    responses = {}

    def fetch(url, method, body, timeout):
        path = urlsplit(url).path
        status, headers, raw = fetcher(url, method, body, timeout)
        name = path if body is None else next(k for k, q in QUERIES.items() if q == body)
        responses[name] = json.loads(raw)
        return status, headers, raw

    cases = default_production_monitor_cases()
    cases.append(
        ProductionMonitorCase(
            SmokeCase(
                "freshness",
                "/freshness",
                expected_json_fields={
                    "status": "fresh",
                    "active_generation": generation,
                    "missing_due_game_ids.__len__": 0,
                    "max_active_lag_hours": 24,
                },
            ),
            10_000,
        )
    )
    for key, query in QUERIES.items():
        cases.append(
            ProductionMonitorCase(
                SmokeCase(
                    key,
                    "/structured-query",
                    "POST",
                    query,
                    expected_json_fields={
                        "ok": True,
                        "result.generation": generation,
                        "result.complete": True,
                    },
                ),
                17_000,
            )
        )
    report = run_production_monitor(
        base_url, expected_generation=generation, cases=cases, fetcher=fetch
    )
    return report, responses


def _now():
    return datetime.now(UTC)


def _require_current(fresh, ready, cutoff):
    """Top-level success must describe the same trusted, unwaived current slice."""
    current, badge = ready["slices"][-1], fresh["seasons"][-1]
    if (
        ready["season"] != SEASON
        or ready["season_state"] != "active_season"
        or ready["exception"]["applied"] is not False
        or ready["exception"].get("error") is not None
        or current["trusted"] is not True
        or current["errors"] != []
        or date.fromisoformat(current["expected_current_through"]) > date.fromisoformat(cutoff)
        or current["missing_due_game_ids"] != []
        or fresh["missing_due_game_ids"] != []
        or fresh["current_through"] != cutoff
        or badge["status"] != "fresh"
        or badge["raw_complete"] is not True
        or badge["processed_complete"] is not True
        or badge["validation_errors"] != []
        or not current["generation_id"]
        or current["generation_id"] != badge["generation_id"]
        or any(
            item["season"] != SEASON
            or item["season_type"] != KIND
            or item["validation_state"] != "passed"
            or item["current_through"] != cutoff
            for item in (current, badge)
        )
    ):
        raise ValueError("Active schedule, validation or badge evidence disagrees")


def scheduled_monitor(base_url, generation, answers_sha256, *, observation=None):
    """Compare actual HTTP results with the digest from the independently opened backup."""
    return verify_service(base_url, generation, answers_sha256, fetch_http, observation=observation)


def verify_service(base_url, generation, answers_sha256, fetcher, *, observation=None):
    """Use the same live cutoff and answer checks for authenticated previews."""
    started = _now()
    report, responses = _monitor(base_url, generation, fetcher)
    result = report.to_dict()
    result["policy"].update(
        normal_requests_per_run=len(report.cases),
        normal_requests_per_day=1440
        // result["policy"]["schedule_interval_minutes"]
        * len(report.cases),
    )
    if not report.ok:
        return result
    try:
        answers = {name: _check_answer(responses[name], None, name, generation) for name in QUERIES}
        cutoff = answers["current_record"]["cutoff"]
        fresh, ready = responses["/freshness"], responses["/readiness"]
        _require_current(fresh, ready, cutoff)
        # A cached green status can outlive a newly due game. Each endpoint must
        # identify a check from this run, allowing for clock skew and a retry.
        grace = timedelta(seconds=NETWORK_TIMEOUT_GRACE_SECONDS)
        stamps = [datetime.fromisoformat(item["checked_at"]) for item in (fresh, ready)]
        if (
            report.live_readiness != "passed"
            or not started - grace <= min(stamps) <= max(stamps) <= _now() + grace
            or max(stamps) - min(stamps) > timedelta(minutes=1)
            or ready["max_active_lag_hours"] != 24
            or answer_fingerprint(answer_hashes(answers)) != answers_sha256
        ):
            raise ValueError
        if observation is not None:
            observation.update(
                generation=generation,
                cutoff=cutoff,
                health=responses["/health"]["status"],
                ready=ready["ready"],
                freshness=fresh["status"],
                monitor=report.ok,
                missing_due_games=ready["slices"][-1]["missing_due_game_ids"],
                answers=answer_hashes(answers),
                served_at=max(stamps).isoformat(),
            )
    except (KeyError, IndexError, TypeError, ValueError):
        result.update(
            ok=False,
            notification_required=True,
            failures=["scheduled_answer_or_cutoff"],
            failure_count=1,
            snapshot_status="failed",
        )
    return result


def _exercise(client, generation, checked, expected):
    def fetch(url, method, body, timeout):
        response = client.request(method, urlsplit(url).path, json=body)
        return response.status_code, dict(response.headers), response.content

    report, responses = _monitor("http://isolated.invalid", generation, fetch)
    cutoff = expected["current_record"]["cutoff"]
    failures = set(report.failures) - {"freshness", "readiness"}
    if failures:
        raise ValueError(f"API checks failed: {sorted(failures)}")
    answers = {
        key: _check_answer(responses[key], sample, key, generation)
        for key, sample in expected.items()
    }
    status, ready = responses["/freshness"], responses["/readiness"]
    if report.ok:
        _require_current(status, ready, cutoff)
    active = ready["slices"][-1]
    if not (
        status["active_generation"] == ready["active_generation"] == generation
        and status["current_through"] == active["current_through"] == cutoff
        and status["checked_at"] == ready["checked_at"]
        and datetime.fromisoformat(ready["checked_at"]) == checked.replace(microsecond=0)
        and status["missing_due_game_ids"] == active["missing_due_game_ids"]
        and status["max_active_lag_hours"] == ready["max_active_lag_hours"] == 24
        and (status["status"] == "fresh") is ready["ready"]
        and report.ok is ready["ready"]
    ):
        raise ValueError(f"Freshness, readiness or monitor disagreement: {report.failures}")
    return dict(
        generation=generation,
        cutoff=cutoff,
        health=responses["/health"]["status"],
        ready=ready["ready"],
        freshness=status["status"],
        monitor=report.ok,
        missing_due_games=active["missing_due_game_ids"],
        checked_at=checked.isoformat(),
        answers=answer_hashes(answers),
    )


def _check_roster(client, generation, *, approved):
    """Rehearsal-only checks for one departed player's EXP and the late assist correction."""
    cases = (
        (
            dict(
                player_ids=[1631207],
                steps=[dict(stat="experience_years", min_value=4, max_value=4)],
                metric="pts",
            ),
            ["0022600029", "0022600192"],
            2,
        ),
        (
            dict(
                player_ids=[203076],
                game_ids=["0022601218"],
                steps=[dict(field="role", value="starter")],
                metric="ast",
            ),
            ["0022601218"],
            6,
        ),
    )
    for query, games, total in cases:
        body = dict(season=SEASON, season_type=KIND, calculation="total", **query)
        response = client.post("/structured-query", json=body)
        document = response.json()
        if (
            not approved
            and response.status_code == 422
            and document["ok"] is False
            and document["error"] == "missing_evidence"
        ):
            continue
        result = document.get("result", {})
        if (
            response.status_code != 200
            or document["ok"] is not True
            or result["generation"] != generation
            or result["complete"] is not approved
            or result["matched"]["games"] != (len(games) if approved else 0)
            or approved
            and (
                result["matched"]["total"] != total
                or sorted(result["rows"][0]["game_ids"]) != games
            )
        ):
            raise ValueError("Served starter or service evidence differs from the verified slice")


def local_probe(store: Path, generation: str, checked: datetime, *, direct=False, roster=None):
    """Select the candidate explicitly before switching, then require active-pointer reads."""
    env = {
        "PATH": os.defpath,
        "PYTHONPATH": str(ROOT / "src"),
        "DATA_SOURCE": "local",
        "NBATOOLS_DATA_ROOT": str(store.resolve()),
    }
    if direct:
        env["NBATOOLS_DATA_GENERATION"] = generation
    args = [sys.executable, "-m", "tools.daily_probe", generation, checked.isoformat()]
    if roster is not None:
        args.append("current-roster" if roster else "expired-roster")
    result = subprocess.run(
        args,
        cwd=ROOT,
        env=env,
        capture_output=True,
        timeout=150,
        text=True,
    )
    if result.returncode != 0:
        raise ValueError(f"Local API probe failed: {result.stderr.strip().splitlines()[-1:]}")
    return json.loads(result.stdout)


def main():
    if os.environ.get("DATA_SOURCE") != "local" or not os.environ.get("NBATOOLS_DATA_ROOT"):
        raise ValueError("Probe requires an isolated local root")
    from fastapi.testclient import TestClient

    from nbatools.http.api import app
    from nbatools.operations.readiness import replay_time

    generation, stamp, *checks = sys.argv[1:]
    checked = datetime.fromisoformat(stamp)
    root = Path(os.environ["NBATOOLS_DATA_ROOT"]) / "data/generations" / generation
    expected = reference_samples(root)
    with replay_time(checked), TestClient(app) as client:
        if checks:
            if checks not in (["current-roster"], ["expired-roster"]):
                raise ValueError("Unknown rehearsal check")
            _check_roster(client, generation, approved=checks == ["current-roster"])
        print(json.dumps(_exercise(client, generation, checked, expected)))


if __name__ == "__main__":
    main()
