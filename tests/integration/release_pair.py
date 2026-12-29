"""Exchange only HTTP requests and responses between two archived Git trees over pipes."""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


def serve(checked):
    from fastapi.testclient import TestClient

    from nbatools.http import api
    from nbatools.operations.readiness import replay_time

    assert Path(api.__file__).is_relative_to(Path.cwd() / "src")
    with replay_time(checked), TestClient(api.app) as client:
        for line in sys.stdin:
            method, path, body = json.loads(line)
            response = client.request(method, path, json=body)
            print(
                json.dumps([response.status_code, dict(response.headers), response.text]),
                flush=True,
            )


def verify(website, checked):
    from nbatools.operations import production_monitoring
    from tools import daily_probe as probe

    assert Path(probe.__file__).is_relative_to(Path.cwd() / "tools")
    assert Path(production_monitoring.__file__).is_relative_to(Path.cwd() / "src")
    generation = os.environ["NBATOOLS_DATA_GENERATION"]
    root = Path(os.environ["NBATOOLS_DATA_ROOT"]) / "data/generations" / generation
    digest = probe.answer_fingerprint(probe.answer_hashes(probe.reference_samples(root)))
    probe._now = lambda: checked
    observation = {}
    with subprocess.Popen(
        [sys.executable, __file__, "serve", checked.isoformat()],
        env=dict(os.environ, PYTHONPATH=str(website / "src")),
        cwd=website,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as server:

        def fetch(url, method, body, timeout):
            request = json.dumps([method, urlsplit(url).path, body])
            print(request, file=server.stdin, flush=True)
            code, headers, text = json.loads(server.stdout.readline())
            return code, headers, text.encode()

        report = probe.verify_service(
            "http://isolated.invalid", generation, digest, fetch, observation=observation
        )
        assert report["ok"], report["failures"]
    assert server.returncode == 0
    print(json.dumps(observation))


if __name__ == "__main__":
    target, stamp = sys.argv[1:]
    instant = datetime.fromisoformat(stamp)
    if target == "serve":
        serve(instant)
    else:
        verify(Path(target), instant)
