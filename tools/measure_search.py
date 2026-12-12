"""Measure one structured question twice in a fresh local process, reading JSON on stdin."""

import json
import os
import resource
import sys
from time import perf_counter


def main():
    if os.environ.get("DATA_SOURCE") != "local" or not os.environ.get("NBATOOLS_DATA_ROOT"):
        raise SystemExit("Select the restored local root first.")
    root = os.path.realpath(os.environ["NBATOOLS_DATA_ROOT"]) + "/"
    reads = []

    def count(event, args):
        if event == "open" and isinstance(args[0], str) and args[0].startswith(root):
            reads.append(args[0])

    sys.addaudithook(count)
    body = json.load(sys.stdin)
    for phase in ("cold", "warm"):
        reads.clear()
        start = perf_counter()
        from nbatools.http.api_handlers import search_response

        status, payload = search_response("/structured-query", body, "benchmark", start + 16.5)
        size = len(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode())
        print(
            json.dumps(
                dict(
                    phase=phase,
                    status=status,
                    seconds=round(perf_counter() - start, 3),
                    bytes=size,
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    opens=len(reads),
                    files=len(set(reads)),
                    groups=payload.get("result", {}).get("group_count"),
                )
            )
        )
        if status != 200:
            raise SystemExit(payload["error"])


if __name__ == "__main__":
    main()
