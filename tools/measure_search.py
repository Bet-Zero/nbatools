"""Measure one HTTP search body twice in a fresh local process, reading JSON on stdin."""

import hashlib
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
    timers = None
    for phase in ("cold", "warm"):
        reads.clear()
        start = monotonic()
        cpu = process_time()
        from nbatools.http.admission_control import AdmissionRejected, parse_and_validate_json_body
        from nbatools.http.api_handlers import search_response

        if len(sys.argv) > 1:
            from tools.measure_calculator import install

            if timers is None:
                mode = sys.argv[1]
                if mode not in ("baseline", "duckdb", "parquet", "parquet-duckdb"):
                    raise SystemExit("Invalid experiment")
                timers = install(mode, sys.argv[2] if mode.startswith("parquet") else None)
            for key in timers:
                timers[key] = 0
        admitted = monotonic()
        try:
            body = parse_and_validate_json_body(raw, endpoint)
            admitted = monotonic()
            status, payload = search_response(endpoint, body, "benchmark", start + 16.5)
        except AdmissionRejected as exc:
            status, payload = exc.status, exc.payload()
        serialize_start = monotonic()
        size = len(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode())
        wall = monotonic() - start
        active = process_time() - cpu
        source = set(reads)
        result = payload.get("result", {})
        print(
            json.dumps(
                dict(
                    phase=phase,
                    **(
                        dict(
                            mode=mode,
                            imports_and_body=round(admitted - start, 6),
                            handler=round(serialize_start - admitted, 6),
                            serialization=round(start + wall - serialize_start, 6),
                            **timers,
                            digest=hashlib.sha256(
                                json.dumps(payload, sort_keys=True).encode()
                            ).hexdigest(),
                        )
                        if timers is not None
                        else {}
                    ),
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
