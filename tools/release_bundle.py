"""Read a separately authorized private release with the worker that sealed it."""

import json
import os
from pathlib import Path

from tools import daily_store as store
from tools import preview_stage, worker_recovery

ORIGINAL = "8a4b20322bbe978b4d11eb7e07912d45a6a73757"
# Aggregate decision from the previously approved preview. Individual private
# object names, credentials and source receipts stay out of public records.
PREVIEW = "ad19ccacc3f4189f97dc0f846a6245485d62cebd281d6bb486a2a69d1e4529b9"


def unpack(index, decision, qualification, approved):
    bundle = json.loads(index)
    pins = json.loads(decision)
    review = json.loads(qualification)
    if (
        set(bundle) != {"seed", "historical", "release"}
        or store.sha(index) != approved
        or store.encode(bundle) != index
        or store.sha(decision) != bundle["release"]
        or preview_stage.decision(**pins) != decision
        or store.sha(qualification) != pins["qualification"]
        or store.encode(review) != qualification
        or review["worker_code"] != ORIGINAL
        or review["original_qualification"] != store.COMPLETE_QUALIFICATION
        or review["production_writes"] != 0
    ):
        raise ValueError("The approved bundle, qualification or worker differs")
    return pins, review


def load(work, approved):
    return unpack(
        (work / "index.json").read_bytes(),
        (work / "decision.json").read_bytes(),
        (work / "qualification.json").read_bytes(),
        approved,
    )


def recover(reader, approved, work, *, current):
    if store.code_revision() != ORIGINAL:
        raise ValueError("Use the accepted worker for the first release")
    work.mkdir(mode=0o700)
    old = json.loads(reader.fetch(PREVIEW))
    index = reader.fetch(worker_recovery._pin(approved))
    bundle = json.loads(index)
    if any(bundle[key] != old[key] for key in ("seed", "historical")):
        raise ValueError("Unrecognized seed or historical checkpoint")
    decision = reader.fetch(bundle["release"])
    qualification = reader.fetch(json.loads(decision)["qualification"])
    unpack(index, decision, qualification, approved)
    if current:
        # Reopen the full archive, check every link through the live capture,
        # reproduce the qualification and exercise the application locally.
        preview_stage.recover(reader, bundle["release"], work)
    for name, raw in (("index", index), ("decision", decision), ("qualification", qualification)):
        store._write_once(work / (name + ".json"), raw)


def main():
    from contextlib import closing

    from tools import operations_storage as storage

    root = Path(os.environ["RUNNER_TEMP"])
    work = root / "release"
    operation = os.environ["OPERATION"]
    if operation not in {"activate", "restore", "initialize"}:
        raise ValueError("Invalid recovery mode")
    if operation == "initialize":
        usage = storage.account_usage()
    else:
        usage = storage.Usage.manual(os.environ["CAPACITY"])
    fingerprint = store.sha(os.environ["BACKUP_ACCESS_KEY_ID"].encode())
    with closing(storage.connect("BACKUP", usage)) as client:
        recover(
            worker_recovery.Recovery(client),
            os.environ["APPROVED_DECISION"],
            work,
            current=operation != "restore",
        )
    store._write_once(work / "reader", fingerprint.encode())
    print("Verified private release and approved recovery chain.")


if __name__ == "__main__":
    main()
