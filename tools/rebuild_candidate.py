"""Reproduce the reviewed isolated product locally from one pinned backup.

    python -m tools.rebuild_candidate --archive /tmp/held/generation.zip --work /tmp/product

The first run reads pinned public archives. Add --retained /tmp/product/inputs
to a subsequent run with a new work directory for a completely offline rebuild.
Neither this command nor the daily replay activates a live version.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from tools import daily_store as store
from tools import daily_update as update
from tools import qualify_current_context as context
from tools import rehearse_daily as replay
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


def rebuild(work, archive, *, retained=None):
    from tools import qualify_archived_ratings, qualify_optional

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

    if retained is None:
        replay.collect(sources / "daily")

    # Use separate scratch directories to bound peak disk. Each layer is verified
    # against its own parent before the next qualification starts.
    with tempfile.TemporaryDirectory(dir=work) as context_work:
        layer = Path(context_work) / "context"
        with tempfile.TemporaryDirectory(dir=work) as core_work:
            core = _core(Path(core_work) / "core", archive, sources / "daily")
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
    identity = store.digest(final / "qualification.json")
    if identity not in store.QUALIFIED or store.QUALIFIED[identity][:2] != (generation.name, pin):
        raise ValueError("Rebuilt generation differs from approved product qualification")
    store.check_tree(generation, pin)
    report.update(
        state="verified", data_root=str(final), generation=generation.name, manifest_sha256=pin
    )
    _write(work / "result.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--retained", type=Path)
    args = parser.parse_args()
    result = rebuild(args.work.absolute(), args.archive, retained=args.retained)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
