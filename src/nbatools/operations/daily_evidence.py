"""Verify one routine transition against independent code and predecessor pins.

There is deliberately no ambient authority. A monitor must supply the trusted
previous publication and approved code. An isolated rehearsal can never stand
in for a hosted switch. No network clients or writers are used here.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from nbatools.data.generation_manifest import manifest_bytes, parse_generation_files
from nbatools.data.qualified_slices import CONTEXT_TABLES, RECEIPT, _all_files, directory

SEASON = "2026-27"
KIND = "Regular Season"
SLICE = directory(SEASON, KIND)
RAW = frozenset({"games", "schedule", "team_game_stats", "player_game_stats"})
PROCESSED = frozenset(
    {
        "team_game_features",
        "game_features",
        "schedule_context_features",
        "player_game_features",
        "league_season_stats",
    }
)
DAILY_DATASETS = RAW | PROCESSED
FILES = {
    f"{layer}/{name}/{SLICE.name}.csv"
    for layer, names in (("raw", RAW), ("processed", PROCESSED))
    for name in names
}
SOURCES = {
    "schedule": "nba_stats/json/scheduleleaguev2/2027.json",
    "finder": "nba_stats/json/leaguegamefinder/2027/regular-season.json",
    "player_logs": "nba_stats/json/playergamelogs/2027/regular-season_base_totals.json",
}
# Source paths are relative to nba_stats/json/ at one immutable mirror revision.
CONTEXT_SOURCES = {
    "advanced": "teamgamelogs/2027/regular-season_advanced_totals.json",
    "season": "leaguedashteamstats/2027/regular-season_advanced_pergame.json",
    "standings": "leaguestandingsv3/2027/regular-season.json",
    "directory": "playerindex/2027.json",
    "bio": "leaguedashplayerbiostats/2027/regular-season_totals.json",
}
TURNOVER_SOURCES = {
    "base": "teamgamelogs/2027/regular-season_base_totals.json",
    "advanced": CONTEXT_SOURCES["advanced"],
    "season": CONTEXT_SOURCES["season"],
    "traditional": "boxscoretraditionalv3/2027/0022600299.json",
}
CURRENT_INPUTS = frozenset(
    {
        *CONTEXT_SOURCES.values(),
        *TURNOVER_SOURCES.values(),
        *(f"commonteamroster/2027/{team}.json" for team in range(1610612737, 1610612767)),
    }
)
PLAYER_TOTALS = "leaguedashplayerstats/2027/regular-season_base_totals.json"
PLAYER_GAMES = "leaguegamelog/2027/regular-season_p.json"
PLAYER_EVIDENCE = frozenset({PLAYER_TOTALS, PLAYER_GAMES})
TRADITIONAL = re.compile(r"boxscoretraditionalv3/2027/(00226[0-9]{5})\.json")
RECOVERY_COUNTS = ("boxscoresummaryv3", "playbyplayv3")
RECOVERY_NBA = (*RECOVERY_COUNTS, "gamerotation", "boxscoreadvancedv3")
RECOVERY_INPUTS = {
    "counts": RECOVERY_COUNTS,
    "event_lineup": RECOVERY_COUNTS,
    "credit": (*RECOVERY_COUNTS, "espn"),
    "substitution": (*RECOVERY_COUNTS, "espn"),
    "lineup": (*RECOVERY_COUNTS, "gamerotation"),
    "official": RECOVERY_NBA,
    "clock": (*RECOVERY_NBA, "espn"),
}
RECOVERY_CLOCKS = {
    "counts": "unchanged",
    "event_lineup": "complete_event_exposure_check",
    "credit": "unchanged",
    "substitution": "unique_lineup_solution",
    "official": "official_rotation",
    "lineup": "official_rotation",
    "clock": "stoppage_reconstruction",
}
MAX_INVESTIGATIONS = 2
# A cached response is evidence, not another request. Keep an independent bound
# on how many changed boxes may join a single renewal.
MAX_CURRENT_FILES = len(CURRENT_INPUTS) + 64
# Only separately verified originals from earlier bounded attempts can add
# to the working set. Never more than one box per regular-season final.
MAX_SEASON_BOXES = 30 * 82 // 2
# Only a first live advance from the registered seed can also revalidate the
# 59 previously captured games between that seed and the December 19 cutoff.
INITIAL_SLICE_SHA256 = "57af3cbea681a3dc77fe3c1f10dfc4d83a4d4d9cea658e76de964b7e99fe5d8a"
INITIAL_CACHED_BOXES = 59
CONTEXT_FILES = {
    f"raw/{name}/{SEASON if name == 'rosters' else SLICE.name}.csv" for name in CONTEXT_TABLES
}
TURNOVER_PROOF = f"metadata/team-turnovers/{SLICE.name}.json"
ROSTER_PROOF = f"metadata/roster-sources/{SLICE.name}.json"
TURNOVER_TABLE = f"raw/team_game_turnovers/{SLICE.name}.csv"
ROLE_TABLE = f"raw/player_game_starter_roles/{SLICE.name}.csv"
TURNOVER_FILES = {
    f"raw/team_turnover_sources/{SLICE.name}/{name}.json": source
    for name, source in TURNOVER_SOURCES.items()
}
CURRENT_FILES = frozenset(
    {
        *(str(SLICE / path) for path in (*FILES, *CONTEXT_FILES, RECEIPT)),
        *TURNOVER_FILES,
        TURNOVER_PROOF,
        ROSTER_PROOF,
        TURNOVER_TABLE,
        f"raw/player_service/{SEASON}.csv",
        ROLE_TABLE,
    }
)
WORKFLOW_PATH = ".github/workflows/daily-core-refresh.yml"
SWITCH = "daily_core_verified"
REHEARSAL = "isolated_daily_core_verified"
GIT = re.compile("[0-9a-f]{40}")
SHA = re.compile("[0-9a-f]{64}")


@dataclass(frozen=True)
class DailyAuthority:
    code_sha: str
    base_generation: str
    base_manifest_sha256: str
    base_receipt_sha256: str
    # Computed by reading retained originals and the independently stored archive.
    # They never come from the receipt being checked.
    sources_sha256: str
    archive_sha256: str
    prepared_manifest_sha256: str
    answers_sha256: str


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def initial_cached_boxes(prior, *, live):
    if (
        live
        and sha((json.dumps(prior, sort_keys=True, allow_nan=False) + "\n").encode())
        == INITIAL_SLICE_SHA256
    ):
        return INITIAL_CACHED_BOXES
    return 0


def answer_fingerprint(answers):
    return sha(json.dumps(answers, sort_keys=True, allow_nan=False).encode())


def _require(condition, reason):
    if not condition:
        raise ValueError(f"Invalid daily evidence: {reason}")


def _time(value):
    _require(isinstance(value, str), "invalid timestamp")
    stamp = datetime.fromisoformat(value)
    _require(stamp.utcoffset() is not None, "timestamp requires a timezone")
    return stamp


def candidate_name(hashes: dict, base_sha256: str, *, current=False) -> str:
    fingerprint = sha(json.dumps({**hashes, "base": base_sha256}, sort_keys=True).encode())
    prefix = "daily-current" if current else "daily-shadow"
    return f"{prefix}-{fingerprint[:24]}"


def context_after(prior, inputs, player_rows, *, drop_availability=False):
    """Preserve approved extra tables only when their original inputs still apply."""
    records = {row["name"]: row for row in prior["validation"]["datasets"]}
    _require(DAILY_DATASETS <= records.keys() <= DAILY_DATASETS | CONTEXT_TABLES, "daily scope")
    changed = {
        name for name in RAW if records[name]["file_sha256"] != inputs[records[name]["path"]]
    }
    inactive = set()
    if changed & {"team_game_stats", "games"}:
        inactive.update(CONTEXT_TABLES - {"rosters"})
    if player_rows != records["player_game_stats"]["row_count"]:
        inactive.add("rosters")
    withheld = dict(prior.get("withheld_files", {}))
    for name in inactive & records.keys():
        source = records[name]
        withheld[source["path"]] = source["file_sha256"]
    if drop_availability:
        _require(
            changed & {"games", "team_game_stats", "player_game_stats"}
            and prior.get("supplemental_files"),
            "unrelated availability change",
        )
        withheld.update(prior["supplemental_files"])
    return tuple(name for name in records if name not in inactive), withheld


def _scope(manifest, generation, digest, raw):
    _require(sha(manifest_bytes(manifest)) == digest, "manifest identity")
    entries = parse_generation_files(manifest, generation)
    item = entries[str(SLICE / RECEIPT)]
    _require(
        sha(raw.encode()) == item.sha256 and len(raw.encode()) == item.size_bytes, "slice body"
    )
    scope = json.loads(raw)
    bound = _all_files(scope, SEASON, KIND)
    datasets = scope["validation"]["datasets"]
    _require(
        {row["path"] for row in datasets if row["name"] in DAILY_DATASETS} == FILES
        and DAILY_DATASETS <= {row["name"] for row in datasets} <= DAILY_DATASETS | CONTEXT_TABLES
        and len({row["name"] for row in datasets}) == len(datasets)
        and scope["unqualified_metrics"] == {"team_game_stats": ["tov"]},
        "season, dataset or metric scope",
    )
    for path, expected in {**bound, RECEIPT: sha(raw.encode())}.items():
        _require(entries[str(SLICE / path)].sha256 == expected, "slice bytes")
    return entries, scope


def capture_mode(metadata, replay):
    simulated = metadata.get("simulated", False)
    _require(type(simulated) is bool and type(replay) is bool, "capture mode")
    _require(not simulated or replay, "simulated current inputs require replay")
    return "simulated" if simulated else "replay" if replay else "live"


def source_fingerprint(observed):
    body = {
        key: observed.get(key, {})
        for key in (
            "source_revision",
            "source_committed_at",
            "sources",
            "exact_boxes",
            "finals_by_date",
        )
    }
    if "rescheduled_games" in observed:
        body["rescheduled_games"] = observed["rescheduled_games"]
    if "recovery" in observed:
        body["recovery"] = observed["recovery"]
    for field in ("player_check", "historical_rosters"):
        if field in observed:
            body[field] = observed[field]
    if "supplements" in observed:
        for key in ("supplements", "added_game_ids", "capture_mode"):
            body[key] = observed.get(key)
    return sha(json.dumps(body, sort_keys=True, allow_nan=False).encode())


def changed_evidence(case, before):
    """Classify a newly observed summary independently of raw blob/format churn."""
    previous = before or {}
    changed = {
        key
        for key, value in case["sources"].items()
        if key != "identity" and value != previous.get("sources", {}).get(key)
    }
    if case.get("summary_facts") and previous.get("summary_facts") == case["summary_facts"]:
        changed.discard("boxscoresummaryv3")
    return changed


def _case(case, before):
    """The verifier chooses the policy. A proof cannot designate itself independent or settled."""
    kind, sources, provenance = case["kind"], case["sources"], case["provenance"]
    alternate = "espn" in sources
    inferred = kind in {"clock", "substitution"}
    pending_rotation = provenance.get("rotation_pending", False)
    if pending_rotation:
        _require(
            pending_rotation is True
            and before
            and kind in {"lineup", "official"}
            and before["period"] == case["period"]
            and case["period"]
            and before["sources"]["gamerotation"] == sources["gamerotation"]
            and before["solution"] == case["solution"]
            and before["possessions"] == case["possessions"]
            and before["state"] not in {"confirmed", "superseded"}
            and case["state"] in {"settled", "reopened"},
            "unsupported pending rotation",
        )
    denominators = case["possessions"]
    _require(
        kind in RECOVERY_INPUTS
        and sources.keys() == {"identity", *RECOVERY_INPUTS[kind]}
        and all(SHA.fullmatch(v) for v in (case["inputs"], case["solution"], *sources.values()))
        and (
            bool(re.fullmatch("[0-9]{8,12}", case["event"] or ""))
            and bool(GIT.fullmatch(case["espn_revision"] or ""))
            if alternate
            else case["event"] is case["espn_revision"] is None
        )
        and provenance["independent_event_feeds"] is False
        and provenance["event_lineage"] == ("shared_identifiers" if alternate else "official")
        and provenance["counts"] == "official_event_credits_and_box"
        and provenance["clock_basis"]
        == ("repaired_events_and_retained_stints" if pending_rotation else RECOVERY_CLOCKS[kind])
        and provenance["clock_unit"] == "decisecond"
        and provenance["pace_basis"]
        == ("paired_possessions_per_48_minutes" if denominators else "unchanged")
        and type(provenance["official_game_logs_aligned"]) is bool
        and set(provenance["season_adjustments"])
        <= {"bio.PTS", "bio.AST", "bio.REB", "season.PACE"}
        and provenance["exact_official_clock"]
        is (
            None
            if kind in {"counts", "credit"}
            else not (inferred or pending_rotation or kind == "event_lineup")
        )
        and bool(provenance["substitutions"]) == inferred
        and provenance["possession_basis"]
        == ("event_changes_of_control" if denominators else "unchanged")
        and (
            len(denominators) == 2 and all(type(n) is int and n > 0 for n in denominators.values())
            if kind in {"clock", "official"}
            else denominators == {}
        ),
        "recovery evidence scope",
    )
    research = bool(changed_evidence(case, before))
    same = (
        before and before["solution"] == case["solution"] and before["possessions"] == denominators
    )
    state = case["state"]
    closed = state in {"confirmed", "superseded"}
    revised = provenance.get("superseded_fields")
    reverified = provenance.get("reverified_fields")
    if reverified:
        _require(
            same
            and kind == before["kind"] == "counts"
            and state == "reopened"
            and before["state"] in {"confirmed", "superseded"}
            and before["traditional"] == case["traditional"]
            and set(provenance["affected_fields"]) == {r["key"][-1] for r in reverified}
            and all(
                r["box"] != r["log"] and r["basis"] == "player_season_totals" for r in reverified
            ),
            "unconfirmed new count dispute",
        )
    event_changes = provenance.get("revised_event_credits")
    if event_changes:
        _require(
            before
            and alternate
            and before["sources"].get("espn") == sources["espn"]
            and case["alternate_solution"]
            == before.get("alternate_solution", before.get("event_solution", before["solution"]))
            and denominators == before["possessions"]
            and all(
                row["field"] in {"AST", "STL", "BLK"}
                and row["prior"] != row["official"]
                and type(row["action"]) is int
                for row in event_changes
            ),
            "unconfirmed event credit change",
        )
    if revised:
        _require(
            before
            and case["event_solution"] == before.get("event_solution", before["solution"])
            and denominators == before["possessions"]
            and all(
                (
                    r["log"] != r["box"]
                    or r["key"][-1] == "MIN"
                    and r["log"] != r.get("original", r["log"])
                )
                and r["basis"]
                in {"player_season_totals", "player_game_and_season_totals", "paired_team_logs"}
                for r in revised
            ),
            "unconfirmed log revision",
        )
    _require(
        case["investigated"] is research
        and (
            provenance["traditional_clock_pending"] is False
            or (
                provenance["traditional_clock_pending"] is True
                and kind in {"official", "lineup"}
                and same
                and not closed
                and before["traditional"] == case["traditional"]
            )
        )
        and (
            not closed
            or (
                not inferred
                and not provenance["affected_fields"]
                and provenance["official_game_logs_aligned"]
                and not provenance["season_adjustments"]
            )
        )
        and (
            not before or before["state"] not in {"confirmed", "superseded"} or closed or reverified
        )
        and (
            (not before and state == "recovered")
            or (before and not same and state == "superseded")
            or (before and not same and (revised or event_changes) and state == "reopened")
            or (same and state in {"confirmed", "reopened"})
            or (
                same
                and state == "settled"
                and not research
                and before.get("inputs") == case["inputs"]
                and before["traditional"] == case["traditional"]
            )
        ),
        "recovery transition",
    )


def attempt_proof(gid, case, source, revision):
    """Bind a private, completed investigation to one exact set of observations."""
    payload = dict(
        game=gid,
        source=source,
        revision=revision,
        inputs=case["inputs"],
        kind=case["kind"],
        solution=case["solution"],
        possessions=case["possessions"],
        traditional=case["traditional"],
        alternate=case.get("espn_source"),
        runs=case["investigation_runs"],
        sources={name: value for name, value in case["sources"].items() if name != "identity"},
    )
    return sha(json.dumps(payload, sort_keys=True, allow_nan=False).encode())


def validate_investigations(cases, previous, revision, prior_revision, *, runs=None):
    """Re-derive the per-attempt bound from pinned original acquisition identities."""
    if runs is None:
        runs = {}
    for gid, case in cases.items():
        before = previous.get(gid, {})
        sources = case["sources"]
        changed = changed_evidence(case, before)
        attempts = case["investigation_runs"]
        _require(
            SHA.fullmatch(case["summary_facts"]) and changed == attempts.keys(),
            "unbound recovery investigation",
        )
        for run in set(attempts.values()):
            runs.setdefault(run, set()).add(gid)
            _require(
                re.fullmatch("[a-f0-9]{32}", run) and len(runs[run]) <= MAX_INVESTIGATIONS,
                "recovery investigation budget",
            )
        interim = case.get("attempt_proofs", {})
        originals = case.get("original_revisions", {})
        _require(
            interim.keys() <= originals.keys() and (not interim or not before),
            "unbound earlier investigation",
        )
        for name, pin in originals.items():
            if name in interim:
                _require(
                    name in RECOVERY_NBA
                    and name in attempts
                    and GIT.fullmatch(pin)
                    and pin != revision
                    and interim[name] == attempt_proof(gid, case, name, pin),
                    "changed earlier investigation",
                )
                continue
            _require(
                name in RECOVERY_NBA
                and name in sources
                and before.get("sources", {}).get(name) == sources[name]
                and GIT.fullmatch(pin)
                and pin == before.get("original_revisions", {}).get(name, prior_revision),
                "unverified original revision",
            )
        if "traditional_revision" in case:
            _require(
                GIT.fullmatch(case["traditional_revision"])
                and case["traditional_revision"]
                == before.get("traditional_revision", prior_revision)
                and case["traditional"] == before.get("traditional"),
                "unverified original Traditional revision",
            )
        if "espn" in sources:
            receipt = case["espn_source"]
            _require(
                receipt["repository"] == "sportsdataverse/hoopR-nba-raw"
                and receipt["revision"] == case["espn_revision"] != revision
                and GIT.fullmatch(receipt["tree"])
                and GIT.fullmatch(receipt["blob"])
                and receipt["path"] == f"nba/json/raw/{case['event']}.json"
                and receipt["sha256"] == sources["espn"]
                and 0 < receipt["bytes"] <= 990_000
                and before.get("espn_source", receipt) == receipt,
                "unverified alternate revision",
            )


def _recovery(report, old, new, inputs, added):
    proof = report.get("recovery", {})
    cases = proof.get("games", {})
    previous = old.get("recovery", {}).get("games", {})
    if proof.get("policy") == 1:
        # Original receipts remain verifiable under their own exact policy.
        prior = {g for g, case in previous.items() if case["state"] != "confirmed"}
        _require(
            not any("investigated" in c for c in previous.values())
            and not any("investigated" in c for c in cases.values())
            and len(cases) <= 2
            and all(
                case["state"] in {"recovered", "reverified", "confirmed", "superseded"}
                for case in cases.values()
            ),
            "unbound original recovery evidence",
        )
    else:
        prior = set(previous)
        if proof.get("policy") == 3:
            _require(
                cases.keys() <= set(report.get("player_check", {}).get("checked", ())),
                "missing player verification for recovery",
            )
            validate_investigations(
                cases,
                previous,
                report["source_revision"],
                old.get("current_inputs", {}).get("revision"),
            )
            for case in cases.values():
                if "espn" in case["sources"]:
                    _require(
                        _time(case["espn_source"]["committed"])
                        <= _time(report["sources"]["schedule"]["checked_at"]),
                        "alternate revision postdates observation",
                    )
        else:
            _require(
                proof.get("policy") == 2
                and all("investigation_runs" not in c for c in previous.values())
                and all("investigation_runs" not in c for c in cases.values())
                and sum(c["investigated"] is True for c in cases.values()) <= MAX_INVESTIGATIONS,
                "recovery investigation budget",
            )
        for gid, case in cases.items():
            _case(case, previous.get(gid))
            for stint in case["provenance"].get("stint_evidence", []):
                players = {stint["player_id"], stint["overcredited"]}
                keys = {
                    (gid, stint["team_id"], pid, field)
                    for pid in players
                    for field in (("MIN", "PLUS_MINUS") if stint["plus_minus"] else ("MIN",))
                }
                _require(
                    case["kind"] in {"official", "lineup"}
                    and len(players) == 2
                    and 0 <= stint["start_tick"] < stint["end_tick"] <= 58_800
                    and keys <= {tuple(d["key"]) for d in report["player_check"]["disputes"]}
                    and keys
                    <= {
                        (*c["key"], c["field"])
                        for c in proof["changes"]
                        if c["source"] == "players"
                    },
                    "unbound transferred stint",
                )
            for dispute in case["provenance"].get("reverified_fields", []):
                _require(
                    dispute["key"][0] == gid and dispute in report["player_check"]["disputes"],
                    "unbound new count dispute",
                )
            for revised in case["provenance"].get("superseded_fields", []):
                _require(
                    revised["key"][0] == gid and revised in report["player_check"]["revisions"],
                    "unbound later credit",
                )
        splits = sum(c["field"] == "split_credit" for c in proof["changes"])
        _require(
            report.get("raw_player_rows", report["player_rows"]) == report["player_rows"] + splits,
            "unbound split-credit population",
        )
    _require(
        cases
        and proof.get("revision") == report["source_revision"]
        and prior
        <= cases.keys()
        <= prior | set(added) | set(report.get("player_check", {}).get("checked", []))
        and all(
            inputs.get(f"boxscoretraditionalv3/2027/{game}.json") == case["traditional"]
            for game, case in cases.items()
        )
        and new.get("recovery")
        == dict(
            games=cases, digest=sha(json.dumps(proof, sort_keys=True, allow_nan=False).encode())
        ),
        "unbound recovery evidence",
    )


def _renewal(report, old, new, before, after):
    """Only a complete renewal may replace context on the rolling product."""
    inputs = report["supplements"]
    sources = new["current_inputs"]
    carried = report.get("player_check", {}).get("carried", {})
    if carried:
        _require(
            report["capture_mode"] == "live"
            and len(carried) <= MAX_SEASON_BOXES
            and set(carried) <= set(report["player_check"]["checked"])
            and all(re.fullmatch("[a-f0-9]{32}", run) for run in carried.values())
            and all(list(carried.values()).count(run) <= 64 for run in set(carried.values())),
            "invalid prior acquisition progress",
        )
    _require(
        isinstance(inputs, dict)
        and CURRENT_INPUTS <= inputs.keys()
        and len(inputs)
        <= MAX_CURRENT_FILES
        + len(carried)
        + initial_cached_boxes(old, live=report.get("capture_mode") == "live")
        and all(
            (key in CURRENT_INPUTS | PLAYER_EVIDENCE or TRADITIONAL.fullmatch(key))
            and SHA.fullmatch(value)
            for key, value in inputs.items()
        )
        and sources
        == {
            "revision": report["source_revision"],
            "files": {key: inputs[key] for key in CURRENT_INPUTS},
        }
        and all(after[path].sha256 == inputs[key] for path, key in TURNOVER_FILES.items())
        and all(
            inputs.get(f"boxscoretraditionalv3/2027/{gid}.json", row["sha256"]) == row["sha256"]
            for gid, row in report.get("exact_boxes", {}).items()
        ),
        "unbound current-season sources",
    )
    records = {d["name"]: d["row_count"] for d in new["validation"]["datasets"]}
    prior = {d["name"]: d["row_count"] for d in old["validation"]["datasets"]}
    added = report["added_game_ids"]
    if "player_check" in report:
        review = report["player_check"]
        checked = set(review["checked"])
        _require(
            review["policy"] == 1
            and sorted(checked) == review["checked"]
            and set(added) | set(review["prior_changes"]) <= checked
            and review["totals_sha256"] == inputs.get(PLAYER_TOTALS)
            and review.get("games_sha256") == inputs.get(PLAYER_GAMES)
            and all(f"boxscoretraditionalv3/2027/{gid}.json" in inputs for gid in checked)
            and all(
                item["key"][0] in checked
                and (
                    item["basis"] == "paired_team_logs"
                    or item["basis"] == "player_season_totals"
                    and PLAYER_TOTALS in inputs
                    or item["basis"] == "player_game_and_season_totals"
                    and PLAYER_EVIDENCE <= inputs.keys()
                    or item["basis"] == "event_lineup_and_season_totals"
                    and PLAYER_EVIDENCE <= inputs.keys()
                    and item["key"][-1] in {"MIN", "PLUS_MINUS"}
                    and report["recovery"]["games"][item["key"][0]]["kind"] == "event_lineup"
                )
                for item in [*review["revisions"], *review["disputes"]]
            )
            and new["player_check"]
            == sha(json.dumps(review, sort_keys=True, allow_nan=False).encode()),
            "unbound player verification",
        )
    else:
        _require(
            "player_check" not in new
            and "player_check" not in old
            and PLAYER_EVIDENCE.isdisjoint(inputs),
            "missing player verification",
        )
    if "recovery" in report or "recovery" in new or "recovery" in old:
        _recovery(report, old, new, inputs, added)
    _require(
        set(records) == set(prior) == DAILY_DATASETS | CONTEXT_TABLES
        and not new.get("withheld_files")
        and old.get("supplemental_files") == new.get("supplemental_files")
        and records["standings_snapshots"] == records["team_season_advanced"] == 30
        and records["team_game_advanced"] == records["team_game_stats"]
        and len(set(added)) == len(added) == records["games"] - prior["games"]
        and all(f"boxscoretraditionalv3/2027/{gid}.json" in inputs for gid in added)
        and records["player_game_stats"] >= prior["player_game_stats"]
        and (
            not added
            or all(before[k].sha256 != after[k].sha256 for k in (ROLE_TABLE, TURNOVER_TABLE))
        )
        and all(before[k].sha256 != after[k].sha256 for k in (TURNOVER_PROOF, ROSTER_PROOF)),
        "incomplete current-season renewal",
    )
    return {path: after[path].sha256 for path in CURRENT_FILES}


def _sources(receipt, scope, authority):
    report = receipt["observation"]
    if "supplements" in report:
        _require(
            report.get("capture_mode") == capture_mode(receipt, receipt.get("replay")),
            "source capture mode",
        )
    revision = report["source_revision"]
    sources = report["sources"]
    _require(GIT.fullmatch(revision) and set(sources) == set(SOURCES), "archive identity")
    for key, path in SOURCES.items():
        item = sources[key]
        _require(
            item["path"] == path
            and item["revision"] == revision
            and GIT.fullmatch(item["blob"])
            and SHA.fullmatch(item["sha256"]),
            "source revision, path or digest",
        )
    boxes = report.get("exact_boxes", {})
    _require(len(boxes) <= 10, "excessive reconciliations")
    for gid, item in boxes.items():
        url = (
            f"https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/{revision}"
            f"/nba_stats/json/boxscoretraditionalv3/2027/{gid}.json"
        )
        _require(
            re.fullmatch("00226[0-9]{5}", gid)
            and item["url"] == url
            and SHA.fullmatch(item["sha256"])
            and type(item["bytes"]) is int
            and 0 < item["bytes"] <= 100000,
            "exact box source",
        )
    _require(source_fingerprint(report) == authority.sources_sha256, "source capture differs")
    schedule = sources["schedule"]
    checked = _time(receipt["checked_at"])
    capture = _time(schedule["source_as_of"])
    _require(
        capture <= _time(report["source_committed_at"]) <= checked
        and checked == _time(schedule["checked_at"])
        and checked - capture <= timedelta(hours=24)
        and schedule["source_as_of"] == scope["source_as_of"]
        and schedule["sha256"] == scope["source_schedule_sha256"],
        "schedule cutoff or stale observation",
    )
    today = checked.astimezone(ZoneInfo("America/Detroit")).date()
    yesterday = str(today - timedelta(days=1))
    dates = report["finals_by_date"]
    _require(
        isinstance(dates, dict)
        and bool(dates)
        and all(
            isinstance(day, str)
            and str(date.fromisoformat(day)) == day <= str(today)
            and type(count) is int
            and 1 <= count <= 15
            for day, count in dates.items()
        )
        and max(dates) == scope["through"]
        and sum(dates.values()) == report["finals"]
        and report["yesterday"] == yesterday
        and type(report["yesterday_games"]) is int
        and report["yesterday_games"] == dates.get(yesterday, 0),
        "scheduled finals by date",
    )
    sizes = {d["name"]: d["row_count"] for d in scope["validation"]["datasets"]}
    _require(
        all(
            type(value) is int
            for value in (
                *sizes.values(),
                schedule["reported_finals"],
                schedule["scheduled_rows"],
                report["finals"],
                report["team_rows"],
                report["player_rows"],
            )
        )
        and sizes["games"] == schedule["reported_finals"] == report["finals"]
        and sizes["team_game_stats"] == report["team_rows"] == sizes["games"] * 2
        and sizes["player_game_stats"] == report["player_rows"]
        and sizes["schedule"] == schedule["scheduled_rows"]
        and report["latest_complete_slate"] == scope["through"],
        "final populations",
    )


def verify_transition(receipt: dict, authority: DailyAuthority):
    """Authenticate both manifests, including every immutable reuse origin."""
    base = authority.base_generation
    generation = receipt["generation_id"]
    _require(
        type(receipt["schema_version"]) is int
        and receipt["schema_version"] == 1
        and GIT.fullmatch(authority.code_sha)
        and receipt["workflow_sha"] == authority.code_sha
        and receipt["prepared_manifest_sha256"] == authority.prepared_manifest_sha256
        and receipt["base_generation"] == base
        and receipt["base_manifest_sha256"] == authority.base_manifest_sha256
        and SHA.fullmatch(authority.base_receipt_sha256)
        and receipt["base_receipt_sha256"] == authority.base_receipt_sha256
        and generation != base,
        "authority or predecessor",
    )
    before, old = _scope(
        receipt["base_manifest"], base, authority.base_manifest_sha256, receipt["base_slice"]
    )
    after, new = _scope(
        receipt["manifest"], generation, receipt["prepared_manifest_sha256"], receipt["slice"]
    )
    _require(set(before) == set(after), "added or missing object")
    changed = []
    for name, entry in after.items():
        prior = before[name]
        if (prior.sha256, prior.size_bytes) == (entry.sha256, entry.size_bytes):
            _require(entry.storage_generation == (prior.storage_generation or base), "reuse origin")
        else:
            _require(entry.storage_generation is None, "changed object was borrowed")
            changed.append(name)
    current = "current_inputs" in new
    allowed = CURRENT_FILES if current else {str(SLICE / path) for path in (*FILES, RECEIPT)}
    _require(
        set(changed) <= allowed
        and len(changed) > 1
        and str(SLICE / RECEIPT) in changed
        and sorted(changed) == receipt["observation"]["changed_files"]
        and new["through"] >= old["through"]
        and _time(new["source_as_of"]) >= _time(old["source_as_of"]),
        "out-of-scope or stale candidate",
    )
    if current:
        inputs = _renewal(receipt["observation"], old, new, before, after)
    else:
        _require(
            ROSTER_PROOF not in before
            and "current_inputs" not in old
            and "supplements" not in receipt["observation"],
            "current evidence cannot be downgraded",
        )
        inputs = {path: after[str(SLICE / path)].sha256 for path in (*FILES, RECEIPT)}
        dropped = bool(old.get("supplemental_files")) and not new.get("supplemental_files")
        names, withheld = context_after(
            old, inputs, receipt["observation"]["player_rows"], drop_availability=dropped
        )
        _require(
            set(names) == {item["name"] for item in new["validation"]["datasets"]}
            and new.get("withheld_files", {}) == withheld
            and (dropped or old.get("supplemental_files") == new.get("supplemental_files")),
            "inactive context or supplemental files",
        )
    _require(
        generation == candidate_name(inputs, authority.base_manifest_sha256, current=current),
        "candidate ID",
    )
    _sources(receipt, new, authority)
    return new


def verify_daily_receipt(receipt: dict, authority: DailyAuthority, *, rehearsal: bool):
    """Check an externally authenticated receipt. Never infer authority from its fields."""
    scope = verify_transition(receipt, authority)
    generation = receipt["generation_id"]
    manifest = receipt["prepared_manifest_sha256"]
    pointer = receipt["verified_pointer"]
    writes = receipt.get("production_writes", 0)
    _require(
        receipt["publication_state"] == (REHEARSAL if rehearsal else SWITCH)
        and receipt["target"] == ("isolated" if rehearsal else "r2")
        and set(pointer)
        == {
            "schema_version",
            "generation_id",
            "previous_generation_id",
            "manifest_sha256",
            "published_at",
        }
        and type(writes) is int
        and (
            writes == 0
            if rehearsal
            else writes > 0
            and receipt.get("replay") is False
            and receipt.get("simulated", False) is False
        )
        and pointer["generation_id"] == generation
        and pointer["previous_generation_id"] == authority.base_generation
        and pointer["manifest_sha256"] == manifest
        and type(pointer["schema_version"]) is int
        and pointer["schema_version"] == 1
        and _time(receipt["checked_at"])
        <= _time(pointer["published_at"])
        <= _time(scope["source_as_of"]) + timedelta(hours=24),
        "target or pointer",
    )
    backup = receipt["backup"]
    if not rehearsal and "current_inputs" in scope:
        _require(
            re.fullmatch("[1-9][0-9]*", receipt.get("workflow_run_id", ""))
            and _time(pointer["published_at"]).replace(microsecond=0)
            <= _time(receipt.get("hosted_observed_at"))
            <= _time(scope["source_as_of"]) + timedelta(hours=24),
            "scheduled identity or hosted observation time",
        )
    _require(
        backup["generation_id"] == generation
        and backup["manifest_sha256"] == manifest
        and SHA.fullmatch(backup["archive_sha256"])
        and backup["archive_sha256"] == authority.archive_sha256
        and type(backup["schema_version"]) is int
        and backup["schema_version"] == 1
        and type(backup["archive_bytes"]) is int
        and 0 < backup["archive_bytes"] <= 200_000_000
        and type(backup["data_bytes"]) is int
        and backup["data_bytes"] == sum(item["size_bytes"] for item in receipt["manifest"]["files"])
        and _time(scope["source_as_of"])
        <= _time(backup["captured_at"])
        <= _time(pointer["published_at"])
        and type(backup["files"]) is int
        and backup["files"] == len(receipt["manifest"]["files"])
        and backup["verified"] is True,
        "independent backup",
    )
    before = receipt["candidate_probe"]
    after = receipt["served_probe"]
    _require(
        before == after
        and after["ready"] is True
        and after["monitor"] is True
        and before["generation"] == generation
        and before["cutoff"] == scope["through"]
        and before["health"] == "ok"
        and before["ready"] is True
        and before["freshness"] == "fresh"
        and before["monitor"] is True
        and before["missing_due_games"] == []
        and before["checked_at"] == receipt["checked_at"]
        and set(before["answers"])
        == {"historical", "current_record", "current_blocks", "current_assists"}
        and all(SHA.fullmatch(value) for value in before["answers"].values())
        and before["answers"] == receipt["reference_answers"]
        and answer_fingerprint(before["answers"]) == authority.answers_sha256,
        "serving, snapshot freshness or answer evidence",
    )
    return generation
