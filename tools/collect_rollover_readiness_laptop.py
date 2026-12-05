"""Build/run a finite acquisition-only package with the laptop's existing nba_api.

Cloud usage: build_package(request, destination) embeds the reviewed request in
one standalone Python file. The generated file needs no NBA Tools checkout,
parameters, source selection, credentials or installation on the laptop.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import re
import time
import zipfile
import zlib
from datetime import UTC, date, datetime
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path

# Replaced only by the cloud packaging function, never by laptop configuration.
EMBEDDED_REQUEST = None
EMBEDDED_SHA256 = None
MAX_BODY = 2_000_000
MAX_EXPANDED = 100_000_000
MAX_ZIP = 20_000_000
MAX_JOBS = 1200
# Explicit bounded source-basis rechecks: retained core/period integer counts
# disagree in these19games. Original RangeType1 successes are never repeated.
DIAGNOSTIC_GAME_IDS = frozenset(
    "00226" + number
    for number in (
        "00007",
        "00009",
        "00085",
        "00087",
        "00088",
        "00091",
        "00092",
        "00094",
        "00102",
        "00103",
        "00104",
        "00108",
        "00109",
        "00117",
        "00118",
        "00121",
        "00138",
        "00142",
        "00144",
    )
)
DIAGNOSTIC_WINDOWS = frozenset({(1, 1), (2, 2), (3, 3), (4, 4), (1, 2), (3, 4)})
ENDPOINTS = {
    "boxscoretraditionalv3",
    "boxscoreadvancedv3",
    "boxscoresummaryv3",
    "leaguedashplayerstats",
    "leaguedashteamstats",
}
# Admit the exact held Q1 diagnostic and its reviewed two-player-request continuation.
GROUPED_ENDPOINTS = {"teamgamelogs": "TeamGameLogs", "playergamelogs": "PlayerGameLogs"}
GROUPED_JOBS_SHA256 = "d9552b259adf5f2fcaf4187f4bf97a6d8caad8c3911f62d27e160d2f1a36fd19"
GROUPED_ORACLE_SHA256 = "f77ea5c00fd48054acaafa15d65228bb667cbf2a5370b7051fb8b461c1c6a481"
GROUPED_FOLLOWUP_SHA256 = "7dbef5170b5f96772483d503a5b9131a3b32fef5f1f3d39f558a54cc4d3e1426"
GROUPED_PLAYER_ADVANCED_SHA256 = "8c25319c0cef682197db34627192641b85935a7e0b192d2998a9cc93a1e18f4d"
BASE_COUNTS = "PTS FGM FGA FG3M FG3A FTM FTA OREB DREB REB AST STL BLK TOV PF PLUS_MINUS".split()
RATE_FIELDS = ("AST_PCT", "REB_PCT", "TM_TOV_PCT", "USG_PCT")


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_request(request):
    request_sha = _sha(_json(request))
    if (
        request.get("status") != "collection_requirement_not_publication_approval"
        or request.get("season") != "2026-27"
        or request.get("season_type") != "Regular Season"
        or not request.get("base_generation")
        or not re.fullmatch(r"[a-f0-9]{64}", request.get("base_manifest_sha256", ""))
        or len(_json(request)) > 250_000
    ):
        raise ValueError("Invalid fixed collection requirement")
    jobs = request["jobs"]
    if (
        not 1 <= len(jobs) <= MAX_JOBS
        or request["maximum_requests"] != len(jobs)
        or request["attempts_per_job"] != 1
        or request["timeout_seconds"] != 30
        or request["response_limit_bytes"] != MAX_BODY
        or request["minimum_interval_seconds"] < 1
        or not 1 <= request["maximum_elapsed_seconds"] <= 43_200
    ):
        raise ValueError("Collection bounds differ from reviewed finite protocol")
    grouped = any(job["endpoint"] in GROUPED_ENDPOINTS for job in jobs)
    if grouped and request_sha not in {GROUPED_FOLLOWUP_SHA256, GROUPED_PLAYER_ADVANCED_SHA256}:
        if (
            "verified_grouped_team_basis_sha256" in request
            or _sha(_json(jobs)) != GROUPED_JOBS_SHA256
            or _sha(_json(request.get("grouped_q1_oracle"))) != GROUPED_ORACLE_SHA256
            or request["maximum_elapsed_seconds"] > 100
        ):
            raise ValueError("Grouped period jobs or oracle differ from the held diagnostic")
    names = set()
    requests_seen = set()
    for job in jobs:
        name = job["source_file"]
        if (
            job["endpoint"] not in ENDPOINTS
            and job["endpoint"] not in GROUPED_ENDPOINTS
            or not re.fullmatch(r"sources/[a-zA-Z0-9_-]+\.json", name)
            or name in names
            or not isinstance(job["parameters"], dict)
        ):
            raise ValueError("Invalid/duplicate fixed source job")
        names.add(name)
        params = job["parameters"]
        identity = (job["endpoint"], _json(params))
        if identity in requests_seen:
            raise ValueError("Duplicate source request")
        requests_seen.add(identity)
        if job["endpoint"] in GROUPED_ENDPOINTS:
            _client(job)
        elif job["endpoint"] == "boxscoresummaryv3":
            if set(params) != {"GameID"} or not re.fullmatch(r"00226\d{5}", params["GameID"]):
                raise ValueError("Summary source must use its exact game identity only")
        elif job["endpoint"].startswith("boxscore"):
            full_traditional = (
                job["endpoint"] == "boxscoretraditionalv3"
                and set(params)
                == {"GameID", "StartPeriod", "EndPeriod", "RangeType", "StartRange", "EndRange"}
                and all(params[key] == "0" for key in params if key != "GameID")
            )
            if full_traditional:
                if not re.fullmatch(r"00226\d{5}", params["GameID"]):
                    raise ValueError("Invalid full Traditional source game identity")
                continue
            if (
                set(params)
                != {"GameID", "StartPeriod", "EndPeriod", "RangeType", "StartRange", "EndRange"}
                or not isinstance(params["GameID"], str)
                or not re.fullmatch(r"00226\d{5}", params["GameID"])
                or any(type(params[key]) is not int for key in params if key != "GameID")
            ):
                raise ValueError("Invalid fixed box-score parameters")
            window = (params["StartPeriod"], params["EndPeriod"])
            ordinary = (
                params["RangeType"] == 1
                and window in {(1, 1), (2, 2), (3, 3), (4, 4), (1, 2), (3, 4), (5, 14)}
                and params["StartRange"] == 0
                and params["EndRange"] == 28800
            )
            diagnostic = (
                params["RangeType"] == 2
                and params["GameID"] in DIAGNOSTIC_GAME_IDS
                and window in DIAGNOSTIC_WINDOWS
                and params["StartRange"] == (window[0] - 1) * 7200
                and params["EndRange"] == window[1] * 7200
            )
            if not (ordinary or diagnostic):
                raise ValueError("Invalid fixed box-score window")
        else:
            try:
                cutoff = datetime.strptime(params.get("DateTo", ""), "%m/%d/%Y").date()
            except (ValueError, TypeError) as exc:
                raise ValueError("Invalid Advanced snapshot cutoff") from exc
            if (
                not re.fullmatch(r"\d{2}/\d{2}/\d{4}", params.get("DateTo", ""))
                or not date(2026, 10, 1) <= cutoff <= date(2027, 6, 30)
                or params.get("Season") != "2026-27"
                or params.get("SeasonType") != "Regular Season"
                or params.get("MeasureType") != "Advanced"
                or params.get("PerMode") != "PerGame"
                or params.get("DateFrom", "") != ""
            ):
                raise ValueError("Advanced snapshot must retain its explicit cutoff/basis")
            # Exact installed SDK defaults: no opponent, period, team or other filter.
            # The existing optional unset ISTRound transport equivalence is preserved.
            _client(job)
    return request_sha


def _client(job):
    from nba_api.stats.endpoints import (
        BoxScoreAdvancedV3,
        BoxScoreSummaryV3,
        BoxScoreTraditionalV3,
        LeagueDashPlayerStats,
        LeagueDashTeamStats,
        PlayerGameLogs,
        TeamGameLogs,
    )
    from nba_api.stats.library.http import NBAStatsHTTP

    name, params = job["endpoint"], job["parameters"]
    if name in GROUPED_ENDPOINTS:
        cls = TeamGameLogs if name == "teamgamelogs" else PlayerGameLogs
        endpoint = cls(
            date_from_nullable=params["DateFrom"],
            date_to_nullable=params["DateTo"],
            measure_type_player_game_logs_nullable=params["MeasureType"],
            per_mode_simple_nullable=params["PerMode"],
            period_nullable=params["Period"],
            season_nullable=params["Season"],
            season_type_nullable=params["SeasonType"],
            get_request=False,
        )
    elif name == "boxscoresummaryv3":
        endpoint = BoxScoreSummaryV3(game_id=params["GameID"], get_request=False)
    elif name.startswith("boxscore"):
        cls = BoxScoreTraditionalV3 if name == "boxscoretraditionalv3" else BoxScoreAdvancedV3
        endpoint = cls(
            game_id=params["GameID"],
            start_period=params["StartPeriod"],
            end_period=params["EndPeriod"],
            range_type=params["RangeType"],
            start_range=params["StartRange"],
            end_range=params["EndRange"],
            get_request=False,
        )
    else:
        cls = LeagueDashPlayerStats if name == "leaguedashplayerstats" else LeagueDashTeamStats
        endpoint = cls(
            season="2026-27",
            season_type_all_star="Regular Season",
            measure_type_detailed_defense="Advanced",
            per_mode_detailed="PerGame",
            date_from_nullable=params.get("DateFrom", ""),
            date_to_nullable=params["DateTo"],
            get_request=False,
        )
    actual_parameters = endpoint.parameters.copy()
    planned_parameters = params.copy()
    # v1.12 adds this optional default None to both Advanced snapshot endpoints.
    # Requests omits None-valued query items; no statistical filter changes.
    if name in {"leaguedashplayerstats", "leaguedashteamstats"}:
        for parameters in [actual_parameters, planned_parameters]:
            if "ISTRound" in parameters:
                if parameters["ISTRound"] is not None:
                    raise ValueError("Unexpected tournament-round filter")
                parameters.pop("ISTRound")
    if endpoint.endpoint != name or actual_parameters != planned_parameters:
        raise ValueError("Installed SDK parameters differ from the fixed reviewed request")
    http = NBAStatsHTTP()
    url = http.base_url.format(endpoint=name)
    if url != f"https://stats.nba.com/stats/{name}":
        raise ValueError("Unexpected source transport host")
    return http, url


def _rounded_nonnegative(value):
    numerator, denominator = value.as_integer_ratio()
    return (2 * numerator + denominator) // (2 * denominator)


def _check_advanced_clock(seconds, minutes, minute_display):
    # Only the pinned Advanced-only capture uses these display fields.
    # Exact exposure comes from independently reconciled play-by-play.
    exact_seconds = Fraction(str(seconds))
    tenths = _rounded_nonnegative(exact_seconds / 6)
    whole_seconds = _rounded_nonnegative(exact_seconds)
    minute, remainder = divmod(whole_seconds, 60)
    if (
        type(minutes) not in {int, float}
        or not math.isfinite(minutes)
        or Fraction(str(minutes)) != Fraction(tenths, 10)
        or minute_display != f"{minute}:{remainder:02}"
    ):
        raise ValueError("Grouped Advanced clock displays differ from held Q1 evidence")


def _check_grouped_response(document, job, oracle, *, rounded_player_advanced=False):
    """Gate the next diagnostic request on exact Q1 source facts."""
    params = document["parameters"].copy()
    if "Season" in params and "SeasonYear" in params and params["Season"] != params["SeasonYear"]:
        raise ValueError("Grouped source echoed conflicting seasons")
    params["Season"] = params.pop("SeasonYear", params.get("Season"))
    planned = job["parameters"]
    expected_params = {name: value for name, value in planned.items() if value not in ("", None)}
    for name, value in expected_params.items():
        actual = params.pop(name)
        # The native API can echo dates in ISO format and the period as a number.
        if name in {"DateFrom", "DateTo"} and actual == "2026-10-22":
            actual = "10/22/2026"
        if str(actual) != value:
            raise ValueError(f"Grouped source echoed a different {name}")
    if any(value not in (None, "", 0, "0") for value in params.values()):
        raise ValueError("Grouped source echoed an extra filter")
    table_name = GROUPED_ENDPOINTS[job["endpoint"]]
    (table,) = [item for item in document["resultSets"] if item["name"] == table_name]
    player = table_name == "PlayerGameLogs"
    advanced = planned["MeasureType"] == "Advanced"
    identity = ["GAME_ID", "TEAM_ID", "PLAYER_ID"] if player else ["GAME_ID", "TEAM_ID"]
    fields = RATE_FIELDS if advanced else BASE_COUNTS
    headers = table["headers"]
    if len(set(headers)) != len(headers) or not {
        *identity,
        *fields,
        "MIN",
        "GAME_DATE",
        "SEASON_YEAR",
    } <= set(headers):
        raise ValueError("Grouped source lacks the exact Q1 identity, clock or statistic columns")
    if rounded_player_advanced and (not player or not advanced or "MIN_SEC" not in headers):
        raise ValueError("The pinned Player Advanced response requires MIN_SEC")
    expected = {
        tuple(row[: len(identity)]): row[len(identity) :]
        for row in oracle["player" if player else "team"]
    }
    seen = set()
    for values in table["rowSet"]:
        row = dict(zip(headers, values, strict=True))
        key = tuple(row[name] for name in identity)
        if (
            key in seen
            or key not in expected
            or (rounded_player_advanced and expected[key][0] <= 0)
            or row["GAME_DATE"] not in {"2026-10-22", "2026-10-22T00:00:00"}
            or row["SEASON_YEAR"] != planned["Season"]
        ):
            raise ValueError("Grouped source has a duplicate, unexpected or wrong-date Q1 row")
        seen.add(key)
        seconds, *counts = expected[key]
        minutes = row["MIN"]
        # TeamGameLogs reports elapsed game time. The team oracle sums player time.
        players_on_court = 1 if player else 5
        if rounded_player_advanced:
            _check_advanced_clock(seconds, minutes, row["MIN_SEC"])
        elif type(minutes) not in {int, float} or not math.isclose(
            minutes * 60 * players_on_court, seconds, rel_tol=0, abs_tol=0.01
        ):
            raise ValueError("Grouped source clock differs from held Q1 evidence")
        if advanced:
            if seconds and any(
                type(row[field]) not in {int, float}
                or not math.isfinite(row[field])
                or row[field] < 0
                or (rounded_player_advanced and row[field] > (100 if field == "TM_TOV_PCT" else 1))
                for field in fields
            ):
                raise ValueError("Grouped Advanced source omitted a finite rate")
        elif any(
            type(row[field]) not in {int, float} or row[field] != value
            for field, value in zip(fields, counts, strict=True)
        ):
            raise ValueError("Grouped Base counts differ from held Q1 evidence")
    if {key for key, values in expected.items() if values[0] > 0} - seen:
        raise ValueError("Grouped source omitted a required positive Q1 row")


def _checkpoint(output, report):
    metadata = json.dumps(report, indent=2) + "\n"
    for name in ["acquisition.json", "sources/capture-attempt.json"]:
        temporary = output / "checkpoint.tmp"
        temporary.write_text(metadata)
        temporary.replace(output / name)


def _bundle(output, request, report):
    """Existing collection_bundle protocol; originals remain untouched on disk."""
    _checkpoint(output, report)
    paths = [output / "acquisition.json", *(output / "sources").glob("*.json")]
    files = {}
    total = 0
    for path in sorted(paths):
        if path.is_symlink():
            raise ValueError("Symlink not allowed")
        raw = path.read_bytes()
        total += len(raw)
        files[path.relative_to(output).as_posix()] = {"bytes": len(raw), "sha256": _sha(raw)}
    if len(files) > 2000 or total > MAX_EXPANDED:
        raise ValueError("Collection exceeds expanded data-only bound; loose originals preserved")
    manifest = dict(
        schema_version=1,
        classification="unvalidated_development_collection",
        request=request,
        request_sha256=_sha(_json(request)),
        files=files,
        production_writes=0,
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in files:
            archive.write(output / name, name)
        archive.writestr("collection-manifest.json", json.dumps(manifest, indent=2) + "\n")
    payload = buffer.getvalue()
    if len(payload) > MAX_ZIP:
        raise ValueError("Collection exceeds ZIP bound; loose originals preserved")
    temporary = output / "collection.tmp"
    temporary.write_bytes(payload)
    temporary.replace(output / "collection.zip")


def _resume(output, request, request_sha):
    path = output / "acquisition.json"
    if not path.exists():
        output.mkdir(parents=True, exist_ok=False)
        (output / "sources").mkdir()
        return dict(
            classification="unvalidated_laptop_source_capture_not_publication",
            source="NBA Stats",
            captured_at=datetime.now(UTC).isoformat(),
            parameters="exact fixed per-job parameters in request and attempts",
            request=request,
            request_sha256=request_sha,
            nba_api_version=None,
            attempts=[],
            production_writes=0,
            canonical_period_accepted=False,
        )
    if output.is_symlink() or path.is_symlink() or (output / "sources").is_symlink():
        raise ValueError("Symlink not allowed")
    report = json.loads(path.read_bytes())
    if report["request"] != request or report["request_sha256"] != request_sha:
        raise ValueError("Existing output belongs to a different fixed package")
    attempts = report["attempts"]
    if len(attempts) > len(request["jobs"]):
        raise ValueError("Unexpected prior attempts")
    expected_names = {"capture-attempt.json"}
    for attempt, job in zip(attempts, request["jobs"], strict=False):
        if attempt["job"] != job:
            raise ValueError("Prior attempted request differs")
        if attempt.get("source_file"):
            if attempt["source_file"] != job["source_file"]:
                raise ValueError("Prior source path differs")
            source = output / attempt["source_file"]
            expected_names.add(source.name)
            if source.is_symlink():
                raise ValueError("Symlink not allowed")
            raw = source.read_bytes()
            if len(raw) != attempt["response_bytes"] or _sha(raw) != attempt["response_sha256"]:
                raise ValueError("Prior source bytes changed; no requests made")
    if {p.name for p in (output / "sources").iterdir()} != expected_names:
        raise ValueError("Unexpected source file; no requests made")
    return report


def collect(output: Path, request: dict):
    request_sha = validate_request(request)
    report = _resume(output, request, request_sha)
    attempts = report["attempts"]
    # A failure is never an implicit retry or permission to continue a batch.
    if any(not row.get("transport_complete", False) for row in attempts):
        report["stop_reason"] = "failure_return_output_do_not_retry"
        report["unattempted_jobs"] = request["jobs"][len(attempts) :]
        _bundle(output, request, report)
        return report
    started = time.monotonic()
    compressed_bytes = expanded_bytes = 0
    for row in attempts:
        if row.get("source_file"):
            raw = (output / row["source_file"]).read_bytes()
            compressed_bytes += len(zlib.compress(raw))
            expanded_bytes += len(raw)
    try:
        report["nba_api_version"] = version("nba_api")
        for job in request["jobs"][len(attempts) :]:
            # Reserve 2MB for next original and 4MB for bounded plan/diagnostics.
            if expanded_bytes > 94_000_000 or compressed_bytes > 14_000_000:
                report["stop_reason"] = "collection_size_limit"
                break
            if time.monotonic() - started + 31 > request["maximum_elapsed_seconds"]:
                report["stop_reason"] = "elapsed_limit"
                break
            if attempts:
                time.sleep(request["minimum_interval_seconds"])
            http, url = _client(job)
            attempt = dict(
                job=job,
                endpoint=job["endpoint"],
                url=url,
                parameters=job["parameters"],
                started_at=datetime.now(UTC).isoformat(),
                attempts=1,
                timeout_seconds=30,
                http_status=None,
                response_complete=False,
                transport_complete=False,
            )
            attempts.append(attempt)
            # Record intent before transport; interruption never causes a retry.
            _checkpoint(output, report)
            raw = bytearray()
            try:
                with http.get_session().get(
                    url=url,
                    params=sorted(job["parameters"].items()),
                    headers=http.headers,
                    timeout=30,
                    stream=True,
                    allow_redirects=False,
                ) as response:
                    attempt["http_status"] = response.status_code
                    for chunk in response.iter_content(65536):
                        remaining = MAX_BODY - len(raw)
                        raw.extend(chunk[:remaining])
                        if len(chunk) > remaining:
                            attempt["response_truncated"] = True
                            raise ValueError("Response exceeds2MB retained bound")
                        if time.monotonic() - started > request["maximum_elapsed_seconds"]:
                            raise TimeoutError("Fixed collection elapsed limit reached")
                    attempt["response_complete"] = True
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise ValueError("Source transport did not return HTTP200")
                document = json.loads(raw)
                if not isinstance(document, dict):
                    raise ValueError("Expected JSON source object")
                if job["endpoint"] in GROUPED_ENDPOINTS:
                    try:
                        _check_grouped_response(
                            document,
                            job,
                            request["grouped_q1_oracle"],
                            rounded_player_advanced=request_sha == GROUPED_PLAYER_ADVANCED_SHA256,
                        )
                    except (KeyError, ValueError, TypeError) as exc:
                        attempt["grouped_q1_check"] = {"passed": False, "detail": str(exc)}
                        raise
                    attempt["grouped_q1_check"] = {"passed": True}
                attempt["transport_complete"] = True
            except BaseException as exc:
                attempt["error_type"] = type(exc).__name__
                raise
            finally:
                if raw:
                    destination = output / job["source_file"]
                    with destination.open("xb") as handle:
                        handle.write(raw)
                attempt.update(
                    finished_at=datetime.now(UTC).isoformat(),
                    response_bytes=len(raw),
                    response_sha256=_sha(raw),
                    source_file=job["source_file"] if raw else None,
                )
                compressed_bytes += len(zlib.compress(raw))
                expanded_bytes += len(raw)
                _checkpoint(output, report)
            print(
                f"Captured {len(attempts)}/{len(request['jobs'])}; originals retained.", flush=True
            )
    except BaseException as exc:
        report["error_type"] = type(exc).__name__
        report["stop_reason"] = "failure_return_output_do_not_retry"
    finally:
        report.update(
            finished_at=datetime.now(UTC).isoformat(),
            unattempted_jobs=request["jobs"][len(attempts) :],
            transport_finished=len(attempts) == len(request["jobs"])
            and all(row.get("transport_complete", False) for row in attempts),
        )
        _bundle(output, request, report)
    return report


def _package_source(request):
    request_sha = validate_request(request)
    source = Path(__file__).read_text()
    encoded = base64.b64encode(zlib.compress(_json(request))).decode()
    chunks = "\n".join(f"    {encoded[i : i + 76]!r}" for i in range(0, len(encoded), 76))
    replacement = (
        "EMBEDDED_REQUEST = json.loads(zlib.decompress(base64.b64decode(\n" + chunks + "\n)))"
    )
    source = source.replace("EMBEDDED_REQUEST = None", replacement, 1)
    source = source.replace("EMBEDDED_SHA256 = None", f"EMBEDDED_SHA256 = {request_sha!r}", 1)
    return source, {"request_sha256": request_sha, "package_sha256": _sha(source.encode())}


def build_package(request: dict, destination: Path):
    """Cloud-only builder; generated file has no repository imports or inputs."""
    source, binding = _package_source(request)
    with Path(destination).open("x") as handle:
        handle.write(source)
    return binding


def build_owner_bundle(request: dict, destination: Path):
    """One ZIP containing executable and existing-Python desktop launchers."""
    source, binding = _package_source(request)
    mac = """#!/bin/sh
cd -- "$(dirname -- "$0")" || exit 1
found=0
for runtime in python3 python; do
    if "$runtime" -c 'import nba_api' >/dev/null 2>&1; then
        "$runtime" run_capture.py
        found=1
        break
    fi
done
if [ "$found" -eq 0 ]; then
    python3 run_capture.py
fi
printf '\nReturn readiness-capture/collection.zip, including after a failure.\n'
printf 'Press Return to close.'
read -r ignored
"""
    windows = r"""@echo off
cd /d "%~dp0"
for %%P in (python python3) do (
    %%P -c "import nba_api" >nul 2>&1
    if not errorlevel 1 (
        %%P run_capture.py
        goto done
    )
)
py -3 -c "import nba_api" >nul 2>&1
if not errorlevel 1 (
    py -3 run_capture.py
    goto done
)
python run_capture.py
:done
echo.
echo Return readiness-capture\collection.zip, including after a failure.
pause
"""
    instructions = (
        "Unzip this package in a new folder. Open Run Capture.command on Mac "
        "or Run Capture.bat on Windows. Keep this folder open until it finishes.\n"
        "The launcher uses Python and nba_api already installed. It installs nothing.\n"
        f"Scope: {len(request['jobs'])} fixed requests; one attempt per request; "
        f"30-second timeout, {request['minimum_interval_seconds']}s minimum spacing, "
        f"configured {request['maximum_elapsed_seconds']}s elapsed budget.\n"
        "Return readiness-capture/collection.zip through the existing handoff, "
        "even if capture stops or fails. Keep the whole output folder until Codex "
        "confirms receipt. Do not delete it or restart to troubleshoot a failure.\n"
        "Every captured original and the exact request are preserved. "
        "The collection makes no production change and accepts no dataset.\n"
    )
    with Path(destination).open("xb") as output:
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("run_capture.py", source)
            command = zipfile.ZipInfo("Run Capture.command")
            command.create_system = 3
            command.external_attr = 0o100755 << 16
            archive.writestr(command, mac)
            archive.writestr("Run Capture.bat", windows.replace("\n", "\r\n"))
            archive.writestr("READ ME.txt", instructions)
    binding["owner_bundle_sha256"] = _sha(Path(destination).read_bytes())
    return binding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).resolve().with_name("readiness-capture")
    )
    args = parser.parse_args()
    if EMBEDDED_REQUEST is None or validate_request(EMBEDDED_REQUEST) != EMBEDDED_SHA256:
        parser.error("Run the cloud-prepared standalone package; no request is embedded here")
    try:
        report = collect(args.output, EMBEDDED_REQUEST)
    except Exception as exc:
        print(f"Stopped safely ({type(exc).__name__}); preserve the output directory for Codex.")
        return 1
    print(
        f"Return {args.output / 'collection.zip'} to Codex, including after failure. "
        "No data published."
    )
    return 0 if report.get("transport_finished") else 1


if __name__ == "__main__":
    raise SystemExit(main())
