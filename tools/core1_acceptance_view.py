"""One-command Core-1 acceptance view.

Prints every K01-K12 row and each of the 46 original K08 questions as
PASS / SOFTWARE FAILURE / MISSING EVIDENCE / AWAITING CURRENT DATA, against the data generation
the environment serves (local root or R2). No new framework: the K rows run the
existing ``tests/test_kNN_*_real_data.py`` verifiers, and K08 checks the query
payload against expectations fixed in ``core1-acceptance-map.json``.
Those expectations come from independent oracles or qualified stages, never
from the run being scored.

Usage::

    python tools/core1_acceptance_view.py [--output view.json] [--skip-pytest]

Exit status is 1 for a software failure and 2 while evidence or current
data is still pending. The historical questions are checked in their original
season even when the site defaults to a later season.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "working/nba-tools-completion-program/core1-acceptance-map.json"
PASS = "PASS"
FAIL = "SOFTWARE FAILURE"
MISSING = "MISSING EVIDENCE"
LIVE = "AWAITING CURRENT DATA"


DATA_ENV = (
    "DATA_SOURCE",
    "NBATOOLS_DATA_ROOT",
    "NBATOOLS_DATA_GENERATION",
    "NBATOOLS_DATA_GENERATION_MANIFEST_SHA256",
)


def _pytest(nodes, *, synthetic=False):
    """Run pytest node ids once; return one (file, class, name, outcome) per test.

    Synthetic unit tests build their own data, so they run without the
    data-source environment that points the real-data verifiers at a generation.
    """
    env = {k: v for k, v in os.environ.items() if not (synthetic and k in DATA_ENV)}
    with tempfile.TemporaryDirectory() as tmp:
        junit = Path(tmp) / "junit.xml"
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        cmd += [f"--junitxml={junit}", "--rootdir", str(ROOT), "-c", str(ROOT / "pyproject.toml")]
        # Absolute node ids, so the caller's working directory (which decides
        # where local data is found) is kept.
        subprocess.run(
            [*cmd, *(str(ROOT / n) for n in nodes)], cwd=os.getcwd(), env=env, check=False
        )
        cases = ET.parse(junit).getroot().iter("testcase") if junit.exists() else []
        results = []
        for case in cases:
            outcome = "passed"
            for child in case:
                if child.tag in {"failure", "error"}:
                    outcome = "failed"
                elif child.tag == "skipped":
                    outcome = "skipped"
            path = case.get("file") or case.get("classname", "").replace(".", "/") + ".py"
            results.append((path, case.get("classname", ""), case.get("name", ""), outcome))
    return results


def _tally(results, wanted):
    """Counts for one test file or one node id, matched exactly on junit names."""
    path, _, rest = wanted.partition("::")
    module = path[: -len(".py")].replace("/", ".")
    parts = rest.split("::") if rest else []
    if parts:
        classname = ".".join([module, *parts[:-1]])
        hits = [r for r in results if r[1] == classname and r[2] == parts[-1]]
    else:
        hits = [r for r in results if r[1] == module or r[1].startswith(module + ".")]
    counts = {k: sum(r[3] == k for r in hits) for k in ("passed", "failed", "skipped")}
    return counts


def _verdict_from_counts(counts):
    # Nothing ran, or anything skipped, proves nothing: a skipped real-data
    # verifier usually means the data was not reachable.
    return PASS if counts["passed"] and not (counts["failed"] or counts["skipped"]) else FAIL


def _oracle_cases(spec):
    path = ROOT / spec["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError("independent K08 oracle archive changed")
    with ZipFile(path) as archive:
        oracle = json.loads(archive.read(spec["member"]))
    return {case["ordinal"]: case for case in oracle["cases"]}


def _short(body):
    sections = (body.get("result") or {}).get("sections") or {}
    summary = sections.get("summary") or sections.get("count")
    row = summary[0] if summary else None
    if isinstance(row, dict):
        keep = ("team_name", "player_name", "season_start", "games", "wins", "losses", "count")
        row = {k: row[k] for k in keep if k in row}
    return dict(status=body.get("result_status"), reason=body.get("result_reason"), first_row=row)


REFUSALS = {"filter_not_supported", "unsupported"}


def _honest_refusal(body):
    return (
        body.get("result_status") == "no_result"
        and body.get("result_reason") in REFUSALS
        and not ((body.get("result") or {}).get("sections") or {})
    )


def _historical_query(query, season):
    if not season or re.search(r"\b\d{4}-\d{2}\b", query):
        return query
    return re.sub(r"\s+(?:in\s+)?this season\b", "", query, flags=re.I) + f" in {season}"


def _assert_box_score_sample(body, expected, sample):
    assert body.get("route") == expected["route"], _short(body)
    result = body["result"]
    metadata = result["metadata"]
    assert not metadata.get("unsupported_filters"), metadata.get("unsupported_filters")
    assert all(metadata.get(key) == value for key, value in expected["metadata"].items())
    if note := expected.get("note_contains"):
        assert any(note in text for text in result["notes"] + result["caveats"]), note
        if expected["metadata"].get("participation_scope") == "legacy":
            assert metadata.get("record_never_played") == ["Anthony Davis"]
    if sample.get("no_match"):
        assert (body["result_status"], body["result_reason"]) == ("no_result", "no_match")
        assert not result["sections"]
        return
    assert body["result_status"] == "ok", _short(body)
    sections = result["sections"]
    if summary := sample.get("summary"):
        (row,) = sections["summary"]
        assert all(row.get(key) == value for key, value in summary.items()), row
    games = sections[sample["game_section"]]
    assert sorted(int(row["game_id"]) for row in games) == sample["game_ids"]
    if "count" in sample:
        assert sections["count"] == [{"count": sample["count"]}]
    if points := sample.get("points"):
        assert {str(int(row["game_id"])): row["pts"] for row in games} == points


def _k08(entry, ask, oracle, results, *, season=None, box_samples=None):
    from tools.r2_publication import verify_answer

    observed, problems = [], []
    prompts = list(entry.get("queries", []))
    if entry.get("original_query") and entry["original_query"] not in prompts:
        prompts.append(entry["original_query"])
    for query in prompts:
        executed = _historical_query(query, season)
        body = ask(executed)
        observed.append(dict(query=query, executed=executed, **_short(body)))
        expect, check = entry["expect"], entry.get("check", {})
        metadata = (body.get("result") or {}).get("metadata") or {}
        for key, value in check.get("metadata", {}).items():
            if metadata.get(key) != value:
                problems.append(f"{query!r}: answer changed required metadata: {key}")
        if expect == "missing_data" and not _honest_refusal(body):
            # An answer, or an empty "no match" (zero games), could only come
            # from inferring absence from rows that are not there.
            problems.append(f"not an honest refusal without qualified data: {query!r}")
        if expect == "missing_data":
            continue
        try:
            if check["kind"] == "independent_oracle":
                from tests.core1_k08_served_default_cases import assert_answer

                assert_answer(body, dict(oracle[entry["id"]], query=executed))
            elif check["kind"] == "box_score":
                case = next(c for c in check["cases"] if c["query"] == query)
                _assert_box_score_sample(body, case, box_samples[case["sample"]])
            elif check["kind"] == "answers":
                case = next(c for c in check["cases"] if c["query"] == query)
                verify_answer(case, body)
            elif check["kind"] == "no_match":
                assert body.get("route") == check["route"], body.get("route")
                assert (body.get("result_status"), body.get("result_reason")) == (
                    "no_result",
                    "no_match",
                ), _short(body)
                assert metadata.get("without_player") == check["without_player"], metadata
                assert metadata.get("without_player_reason") == check["without_player_reason"], (
                    metadata
                )
                verify_answer(check["rest_count_case"], ask(check["rest_count_case"]["query"]))
            else:
                raise ValueError("No numerical verifier for this prompt")
        except Exception as exc:  # any failure to verify is a failure, never a pass
            problems.append(f"{query!r}: {type(exc).__name__}: {str(exc)[:300]}")
    for node in entry.get("check", {}).get("pytest", []):
        counts = _tally(results, node)
        if _verdict_from_counts(counts) != PASS:
            problems.append(f"{node}: {counts}")
    if problems:
        verdict = FAIL
    else:
        verdict = {"pass": PASS, "missing_data": MISSING, "live": LIVE}[entry["expect"]]
    return dict(
        id=entry["id"], verdict=verdict, why=entry["reason"], problems=problems, observed=observed
    )


def build_view(*, run_pytest=True):
    if not __debug__:
        # The oracle and no-match checks use assert; -O would skip them all.
        raise SystemExit("core1_acceptance_view must not run with python -O")
    spec = json.loads(MAP.read_bytes())
    real = [t for group in spec["groups"].values() for t in group["tests"]]
    unit = [n for e in spec["k08"] for n in e.get("check", {}).get("pytest", [])]
    results = _pytest(real) + _pytest(unit, synthetic=True) if run_pytest else []

    from nbatools.api_handlers import natural_query_payload
    from nbatools.data_source import data_generation_context

    with data_generation_context() as generation:
        served = generation
    oracle = _oracle_cases(spec["independent_oracle"])
    k08 = [
        _k08(
            entry,
            natural_query_payload,
            oracle,
            results,
            season=spec["historical_season"],
            box_samples=spec["box_score_expectations"]["samples"],
        )
        for entry in spec["k08"]
    ]
    groups = {}
    for key, group in spec["groups"].items():
        if key == "K08":
            counts = {v: sum(r["verdict"] == v for r in k08) for v in (PASS, FAIL, MISSING, LIVE)}
            # The group passes only when every original question does; refusals
            # for missing data are honest but still not passes.
            verdict = (
                FAIL
                if counts[FAIL]
                else MISSING
                if counts[MISSING]
                else LIVE
                if counts[LIVE]
                else PASS
            )
        elif not run_pytest:
            verdict, counts = "NOT RUN", {}
        else:
            per = [_tally(results, t) for t in group["tests"]]
            counts = {k: sum(c[k] for c in per) for k in ("passed", "failed", "skipped")}
            verdict = _verdict_from_counts(counts)
        groups[key] = dict(
            name=group["name"], verdict=verdict, counts=counts, note=group.get("note")
        )
    return dict(generation=served, groups=groups, k08=k08)


def render(view):
    lines = [f"Core-1 acceptance view on generation {view['generation']}", ""]
    for key, row in view["groups"].items():
        counts = ", ".join(f"{k} {v}" for k, v in row["counts"].items())
        lines.append(f"{key}  {row['verdict']:<16} {row['name']}  ({counts})")
        if row.get("note"):
            lines.append(f"      note: {row['note']}")
    lines += ["", "K08 original questions:"]
    for row in view["k08"]:
        lines.append(f"  {row['id']:>2}  {row['verdict']}")
        for seen in row["observed"]:
            lines.append(f"        {seen['executed']}  [{seen['status']}/{seen['reason']}]")
        if not row["observed"]:
            lines.append("        (structured-route check)")
        for problem in row["problems"]:
            lines.append(f"        problem: {problem}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--skip-pytest", action="store_true")
    args = parser.parse_args(argv)
    view = build_view(run_pytest=not args.skip_pytest)
    print(render(view))
    if args.output:
        args.output.write_text(json.dumps(view, indent=2, default=str) + "\n")
    verdicts = {row["verdict"] for row in view["groups"].values()}
    return 1 if FAIL in verdicts else 2 if verdicts - {PASS} else 0


if __name__ == "__main__":
    sys.exit(main())
