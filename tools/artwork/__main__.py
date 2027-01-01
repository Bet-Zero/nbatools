"""Operator-only CLI. Local by default, no request to R2 unless explicitly selected."""

import argparse
import json
from pathlib import Path

from tools.artwork.storage import R2, Local
from tools.artwork.sync import Entry, inspect_store, sync


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "catalog", nargs="?", type=Path, help="Private JSON array. Sources relative to this file."
    )
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument("--local", type=Path, default=Path("../.artwork/nbatools"))
    storage.add_argument("--r2", action="store_true", help="Dedicated nbatools-artwork only")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--inventory", action="store_true", help="Check stored assets without fetching sources"
    )
    mode.add_argument("--apply", action="store_true", help="Write changes (default dry run)")
    parser.add_argument("--missing", action="store_true")
    parser.add_argument("--player", action="append", type=int, default=[])
    parser.add_argument("--team", action="append", type=int, default=[])
    parser.add_argument("--games", action="append", type=Path, default=[])
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument(
        "--days", type=int, default=30, help="Stale after N days, zero forces recheck"
    )
    args = parser.parse_args()
    store = R2(apply=args.apply) if args.r2 else Local(args.local)
    if args.inventory:
        print(json.dumps(inspect_store(store, args.games, args.days), indent=2))
        return 0
    if not args.catalog:
        parser.error("Supply a catalogue for synchronization")
    entries = [Entry.model_validate(x) for x in json.loads(args.catalog.read_text())]
    out = sync(
        store,
        entries,
        args.catalog.parent,
        apply=args.apply,
        missing=args.missing,
        players=args.player,
        teams=args.team,
        paths=args.games,
        limit=args.limit,
        workers=args.workers,
        days=args.days,
    )
    print(json.dumps(out, indent=2))
    return int(any(s.startswith(("failed:", "review:")) for s in out["results"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
