"""Measure one HTTP search body twice in a fresh local process, reading JSON on stdin."""

import json
import os
import resource
import sys
from time import monotonic, process_time


def main():
    if os.environ.get("DATA_SOURCE") != "local" or not os.environ.get("NBATOOLS_DATA_ROOT"):
        raise SystemExit("Select the restored local root first.")
    root = os.path.realpath(os.environ["NBATOOLS_DATA_ROOT"]) + "/"
    reads = []

    def count(event, args):
        if event == "open" and isinstance(args[0], str) and args[0].startswith(root):
            reads.append(args[0])

    sys.addaudithook(count)
    raw = sys.stdin.buffer.read(8193)
    endpoint = "/query" if "query" in json.loads(raw) else "/structured-query"
    for phase in ("cold", "warm"):
        reads.clear()
        start = monotonic()
        cpu = process_time()
        from nbatools.http.admission_control import AdmissionRejected, parse_and_validate_json_body
        from nbatools.http.api_handlers import search_response

        try:
            body = parse_and_validate_json_body(raw, endpoint)
            status, payload = search_response(endpoint, body, "benchmark", start + 16.5)
        except AdmissionRejected as exc:
            status, payload = exc.status, exc.payload()
        size = len(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode())
        wall = monotonic() - start
        active = process_time() - cpu
        source = set(reads)
        result = payload.get("result", {})
        print(
            json.dumps(
                dict(
                    phase=phase,
                    status=status,
                    seconds=round(wall, 3),
                    cpu_seconds=round(active, 3),
                    bytes=size,
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    opens=len(reads),
                    files=len(source),
                    file_bytes=sum(os.path.getsize(k) for k in source if os.path.isfile(k)),
                    generation=result.get("generation"),
                    groups=result.get("group_count"),
                    complete=result.get("complete"),
                )
            ),
            flush=True,
        )
        if status != 200:
            raise SystemExit(payload["error"])


if __name__ == "__main__":
    main()
