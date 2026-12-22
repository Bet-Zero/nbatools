"""Reproduce the reviewed isolated product locally from one pinned backup.

    python -m tools.rebuild_candidate --archive /tmp/held/generation.zip --work /tmp/product

The first run reads pinned public archives. Add --retained /tmp/product/inputs
to a subsequent run with a new work directory for a completely offline rebuild.
Use --with-turnovers to add the separate official team turnover evidence or
--full to include it, the roster, starters, historical index, directory and clocks.
Each independently qualified layer from ratings onward remains available.
Neither this command nor the daily replay activates a live version.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from time import sleep

from nbatools.data.generation_manifest import MANIFEST_PATH, manifest_bytes, parse_generation_files
from tools import daily_store as store
from tools import daily_update as update
from tools import qualify_current_context as context
from tools import rehearse_daily as replay
from tools.cloud_nba_archive import fetch_capture
from tools.daily_probe import TURNOVER_SOURCE
from tools.readiness_refresh import _write

ROTATIONS = (
    "0022400831",
    "0022400942",
    "0022401102",
    "0022401211",
    "0022500568",
    "0022500641",
    "0022600309",
)
CORE = "f01ea6edac04ae04a7b998f704438de34a25ec093b0503120b14b64ddade7dfa"
TEAM_LOG = "teamgamelogs-2027-regular-season_base_totals.json"


def _core(root, archive, observations):
    store.seed(root, archive, cache=observations / "sources")
    for day, (_, _, source_fingerprint) in replay.OBSERVATIONS.items():
        _, args = replay.inputs(observations, day)
        result = update.advance(root, **args)
        if result["state"] != "verified":
            raise ValueError("Did not recover all three approved daily transitions")
        pointer = result["pointer"]
        proof = store.read(root / "receipts" / f"{pointer['receipt_sha256']}.json")
        if store.source_fingerprint(proof["observation"]) != source_fingerprint:
            raise ValueError("Unexpected daily source fingerprint")
    if pointer["manifest_sha256"] != CORE:
        raise ValueError("Recovered core differs from the reviewed cutoff")
    return root / store.TREES / pointer["generation_id"]


def _check_qualification(layer, generation, pin):
    identity = store.digest(layer / "qualification.json")
    if (
        not generation.name.startswith(f"{layer.name}-")
        or identity not in store.QUALIFIED
        or store.QUALIFIED[identity][:2] != (generation.name, pin)
    ):
        raise ValueError("Rebuilt generation differs from approved product qualification")
    return store.check_tree(generation, pin)


def _initial_storage(seed, candidate):
    """Size the exact product against the reviewed seed, including intermediate object keys."""
    previous = seed["generation_id"]
    current = candidate["generation_id"]
    present = {
        item.object_key(previous, name): (item.size_bytes, item.sha256)
        for name, item in parse_generation_files(seed, previous).items()
    }
    additions = {}
    shared_files = shared_bytes = 0
    for name, item in parse_generation_files(candidate, current).items():
        key = item.object_key(current, name)
        if key in present:
            if present[key] != (item.size_bytes, item.sha256):
                raise ValueError("Reused physical object differs from the registered seed")
            shared_files += 1
            shared_bytes += item.size_bytes
        else:
            origin = item.storage_generation or current
            row = additions.setdefault(origin, dict(files=0, bytes=0))
            row["files"] += 1
            row["bytes"] += item.size_bytes
    return dict(
        state="simulation",
        seed=previous,
        generation=current,
        additional_data_by_origin=additions,
        reused_files=shared_files,
        reused_bytes=shared_bytes,
        data_and_manifest_puts=1 + sum(row["files"] for row in additions.values()),
        data_and_manifest_bytes=len(manifest_bytes(candidate))
        + sum(row["bytes"] for row in additions.values()),
        remote_state_checked=False,
        production_writes=0,
    )


def _turnover_captures(sources, *, retained):
    """Reuse the exact box and advanced captures already required by earlier layers."""
    revision = replay.OBSERVATIONS[12][0]
    folder = sources / "turnovers"
    base = folder / TEAM_LOG
    if not retained:
        folder.mkdir(parents=True)
        fetch_capture(
            "nba_stats/json/teamgamelogs/2027/regular-season_base_totals.json",
            base,
            revision,
            direct_200=True,
            max_body_bytes=1_200_000,
        )
    if (
        base.is_symlink()
        or not base.is_file()
        or base.stat().st_size > 1_200_000
        or store.digest(base) != TURNOVER_SOURCE
    ):
        raise ValueError("Missing or changed official turnover capture")
    return (
        base,
        sources / "context/teamgamelogs-2027-regular-season_advanced_totals.json",
        sources / "context/leaguedashteamstats-2027-regular-season_advanced_pergame.json",
        sources / "daily" / revision / "boxscoretraditionalv3-2027-0022600299.json",
    )


def _clock_captures(sources, *, retained):
    """Acquire only the reviewed historical boxes. Qualification checks their combined pin."""
    from tools.qualify_historical_clocks import GAME_IDS, capture_path

    folder = sources / "historical_clocks"
    if not retained:
        folder.mkdir(parents=True)
        for index, game_id in enumerate(GAME_IDS):
            if index:
                sleep(0.7)
            fetch_capture(
                capture_path(game_id),
                folder / f"{game_id}.json",
                replay.OBSERVATIONS[12][0],
                direct_200=True,
                max_body_bytes=65_000,
            )
    return folder


def rebuild(work, archive, *, retained=None, with_turnovers=False, full=False):
    from tools import qualify_archived_ratings, qualify_optional

    with_turnovers = with_turnovers or full
    store._local(work)
    work.mkdir(mode=0o700)
    sources = retained or work / "inputs"
    report = dict(
        code_sha=store.code_revision(), target="isolated", production_writes=0, state="incomplete"
    )

    def record(name, layer, proof):
        report[name] = proof["candidate"]
        _write(work / "result.json", report)
        return layer / store.TREES / proof["candidate"]["candidate_generation"], proof["candidate"][
            "reuse_manifest_sha256"
        ]

    if with_turnovers:
        from tools import qualify_team_turnovers

        official = _turnover_captures(sources, retained=retained is not None)
    if retained is None:
        replay.collect(sources / "daily")

    # Use separate scratch directories to bound peak disk. Each layer is verified
    # against its own parent before the next qualification starts.
    with tempfile.TemporaryDirectory(dir=work) as context_work:
        layer = Path(context_work) / "context"
        with tempfile.TemporaryDirectory(dir=work) as core_work:
            core = _core(Path(core_work) / "core", archive, sources / "daily")
            seed = core.parent / store.SEED / MANIFEST_PATH
            if store.digest(seed) != store.read(store.BACKUP_RECEIPT)["manifest_sha256"]:
                raise ValueError("Registered seed manifest changed during reconstruction")
            seed_manifest = store.read(seed)
            report["core"] = dict(generation=core.name, manifest_sha256=CORE)
            _write(work / "result.json", report)
            proof = context.qualify(
                core,
                CORE,
                layer,
                sources / "context",
                replay.OBSERVATIONS[12][0],
                appearances=sorted(context.ORIGINAL_RETRIEVALS),
                rotations=ROTATIONS,
                source_pin=context.CONTEXT_PIN if retained else None,
                replay_original=True,
            )
            previous, pin = record("context", layer, proof)
        with tempfile.TemporaryDirectory(dir=work) as court_work:
            layer = Path(court_work) / "court"
            proof = qualify_optional.qualify(
                previous,
                pin,
                layer,
                captures=sources / "court" if retained else None,
            )
            if not retained:
                shutil.copytree(layer / "captures", sources / "court")
            previous, pin = record("court", layer, proof)
            final = work / "ratings"
            proof = qualify_archived_ratings.qualify(
                previous,
                pin,
                final,
                captures=sources / "ratings" if retained else None,
            )
            if not retained:
                shutil.copytree(final / "captures", sources / "ratings")
            generation, pin = record("ratings", final, proof)
    manifest = _check_qualification(final, generation, pin)
    if with_turnovers:
        final = work / "turnovers"
        with tempfile.TemporaryDirectory(dir=work) as captures:
            for source in official:
                shutil.copyfile(source, Path(captures) / source.name)
            proof = qualify_team_turnovers.qualify(generation, pin, final, captures=Path(captures))
        generation, pin = record("turnovers", final, proof)
        manifest = _check_qualification(final, generation, pin)
    if full:
        from tools import (
            qualify_current_roster,
            qualify_historical_clocks,
            qualify_historical_directory,
            qualify_player_games,
        )

        final = work / "roster"
        proof = qualify_current_roster.qualify(
            generation, pin, final, captures=sources / "roster" if retained else None
        )
        if not retained:
            shutil.copytree(final / "captures", sources / "roster")
        generation, pin = record("roster", final, proof)
        _check_qualification(final, generation, pin)
        final = work / "boxes"
        proof = qualify_player_games.qualify(generation, pin, final)
        generation, pin = record("boxes", final, proof)
        _check_qualification(final, generation, pin)
        final = work / "directory"
        proof = qualify_historical_directory.qualify(
            generation, pin, final, capture=sources / "context/playerindex-2027.json"
        )
        generation, pin = record("directory", final, proof)
        _check_qualification(final, generation, pin)
        final = work / "clocks"
        proof = qualify_historical_clocks.qualify(
            generation, pin, final, captures=_clock_captures(sources, retained=retained is not None)
        )
        generation, pin = record("clocks", final, proof)
        manifest = _check_qualification(final, generation, pin)
    if store.code_revision() != report["code_sha"]:
        raise ValueError("Code changed during the isolated product rebuild")
    report.update(
        state="verified",
        data_root=str(final),
        generation=generation.name,
        manifest_sha256=pin,
        initial_storage=_initial_storage(seed_manifest, manifest),
    )
    _write(work / "result.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--retained", type=Path)
    parser.add_argument("--with-turnovers", action="store_true")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    result = rebuild(
        args.work.absolute(),
        args.archive,
        retained=args.retained,
        with_turnovers=args.with_turnovers,
        full=args.full,
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
