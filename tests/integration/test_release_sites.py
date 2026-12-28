"""Restored-data release challenges. No cloud client, Git remote or operational event."""

import csv
import json
import os
import subprocess
import sys
import tarfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from nbatools.operations.readiness import replay_time
from tests.integration.test_daily_publication import POINTER, transaction  # noqa: F401
from tools import daily_probe as probe
from tools import daily_publication, daily_worker, live_service, preview_verification
from tools import daily_store as store
from tools import release_contract as model
from tools.release_eligibility import Website

pytestmark = pytest.mark.needs_data


def instant(root):
    return store.read(root / probe.SLICE / probe.RECEIPT)["observed_at"]


def test_two_updaters_four_websites(tmp_path, restored_data):
    """W1. Use the two disposable integration SHAs for qualification when supplied."""
    current = model.git("rev-parse", "HEAD").decode().strip()
    others = os.getenv("NBATOOLS_RELEASE_MATRIX", "").split()
    if others:
        trees = {
            model.git("rev-parse", model.revision(sha) + ":src")
            for sha in (model.PREDECESSOR, *others)
        }
        assert len(trees) == 3, "Supply two distinct website implementations for qualification"
    else:
        # Default to two other releases available in every full-history main checkout.
        others = (
            model.git(
                "rev-list", "--first-parent", "-2", "4b9dbb6640e9280c0745b559d39377952a48322b"
            )
            .decode()
            .split()
        )
    sites = (model.PREDECESSOR, current, *others)
    assert len(set(sites)) == len(sites) == 4
    checked = instant(restored_data)
    expected = probe.answer_hashes(probe.reference_samples(restored_data))
    results = []
    for sha in sites:
        archive = model.git(
            "archive", model.revision(sha), "src", "data/raw/teams", "tools/daily_probe.py"
        )
        with tarfile.open(fileobj=BytesIO(archive)) as source:
            source.extractall(tmp_path / sha, filter="data")
    for website in sites:
        for updater in (model.PREDECESSOR, current):
            worker = tmp_path / updater
            result = subprocess.run(
                [
                    sys.executable,
                    Path(__file__).with_name("release_pair.py"),
                    tmp_path / website,
                    checked,
                ],
                env=dict(
                    PATH=os.defpath,
                    PYTHONPATH=os.pathsep.join(map(str, [worker / "src", worker])),
                    DATA_SOURCE="local",
                    NBATOOLS_DATA_ROOT=str(restored_data.parents[2]),
                    NBATOOLS_DATA_GENERATION=restored_data.name,
                ),
                cwd=worker,
                stdout=subprocess.PIPE,
                timeout=150,
                check=True,
            )
            answer = json.loads(result.stdout)
            assert answer["generation"] == restored_data.name and answer["answers"] == expected
            assert answer["monitor"] and answer["ready"] and answer["health"] == "ok"
            results.append(answer)
    assert results == [results[0]] * 8


@pytest.fixture
def website(restored_data, monkeypatch):
    from fastapi.testclient import TestClient

    from nbatools.http.api import app

    checked = datetime.fromisoformat(instant(restored_data))
    pins = SimpleNamespace(
        prepared_manifest_sha256=store.digest(restored_data / store.MANIFEST_PATH),
        answers_sha256=probe.answer_fingerprint(
            probe.answer_hashes(probe.reference_samples(restored_data))
        ),
    )
    site = Website(
        model.git("rev-parse", "HEAD").decode().strip(),
        restored_data.name,
        pins.prepared_manifest_sha256,
    )

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return checked

    monkeypatch.setattr(live_service, "datetime", Clock)
    monkeypatch.setattr(probe, "_now", lambda: checked)
    with replay_time(checked), TestClient(app) as client:

        def fetch(url, method, body, timeout):
            path = urlsplit(url).path
            response = client.request(method, path, json=body)
            raw = response.content
            if path == "/freshness":
                # Model the public fields added only by the production Vercel wrapper.
                raw = store.encode(
                    dict(
                        response.json(),
                        application_revision=site.revision,
                        manifest_sha256=pins.prepared_manifest_sha256,
                    )
                )
            return response.status_code, response.headers, raw

        monkeypatch.setattr(live_service, "fetch", fetch)
        yield client, site, pins


def test_bad_sample_rolls_back_real_publication(website, restored_data, transaction, monkeypatch):  # noqa: F811
    """W2. One wrong served total must abort a pending conditional switch."""
    _, site, pins = website
    client, args = transaction
    prior = client.objects[POINTER]
    serve = live_service.fetch

    def wrong(url, method, body, timeout):
        status, headers, raw = serve(url, method, body, timeout)
        if body == probe.QUERIES["current_blocks"]:
            doc = json.loads(raw)
            doc["result"]["matched"]["total"] += 1
            raw = store.encode(doc)
        return status, headers, raw

    def sample():
        return daily_worker._hosted_probe(site, restored_data.name, pins, instant(restored_data))

    assert sample()["ready"]
    monkeypatch.setattr(live_service, "fetch", wrong)

    def check(generation):
        sample()
        pytest.fail("bad sample accepted")

    args["probe"] = check
    with pytest.raises(ValueError, match="Hosted readiness"):
        daily_publication.publish(client, "isolated", **args)
    assert client.objects[POINTER] == prior
    assert store.read(args["journal"] / "result.json")["state"] == "restored"


def test_unsampled_shooting_requires_independent_release_test(website, restored_data, monkeypatch):
    """W3. The scheduled four-answer probe cannot cover every website calculation."""
    from nbatools.engine import summary

    client, site, pins = website
    query = dict(probe.QUERIES["historical"], metric="ts_pct", calculation="rate")
    with (restored_data / "raw/player_game_stats/2023-24_regular_season.csv").open() as source:
        rows = [
            row for row in csv.DictReader(source) if int(row["player_id"]) == query["player_ids"][0]
        ]
    pts, fga, fta = (sum(int(row[k]) for row in rows) for k in ("pts", "fga", "fta"))
    expected = 25 * pts / (50 * fga + 22 * fta)

    def check_shooting():
        answer = client.post("/structured-query", json=query).json()["result"]
        assert answer["matched"]["average"] == expected
        assert answer["rows"][0]["value"] == expected

    check_shooting()
    actual = summary.measurement

    def wrong(metric, totals, *args, **kwargs):
        result = actual(metric, totals, *args, **kwargs)
        if metric == "ts_pct":
            return (
                result[0],
                25 * totals["pts"] / (50 * totals["fga"] + 20 * totals["fta"]),
                *result[2:],
            )
        return result

    monkeypatch.setattr(summary, "measurement", wrong)
    assert daily_worker._hosted_probe(site, restored_data.name, pins, instant(restored_data))[
        "ready"
    ]
    with pytest.raises(AssertionError):
        check_shooting()


def test_installed_preview_probe_against_real_app(website, restored_data, monkeypatch):
    """G2. Only preview transport, shell and provider telemetry are local stand-ins."""
    import requests
    from urllib3.response import HTTPResponse

    client, _, pins = website
    manifest = pins.prepared_manifest_sha256
    calls = []

    class Session:
        def request(self, method, url, **kw):
            assert not kw["allow_redirects"]
            path = urlsplit(url).path
            if path == "/":
                return SimpleNamespace(
                    status_code=200,
                    headers={"Content-Type": "text/html"},
                    text='<title>nbatools</title><div id="root"></div><script src="/assets/index-abc.js"></script>',
                )
            response = client.request(method, path, json=kw.get("json"))
            calls.append((path, kw.get("json")))
            result = requests.Response()
            result.status_code = response.status_code
            result.headers.update(response.headers)
            result.raw = HTTPResponse(body=BytesIO(response.content), preload_content=False)
            result._content_consumed = True
            if path in ("/query", "/structured-query"):
                n = sum(previous == path for previous, _ in calls)
                result.headers[preview_verification.QUALIFICATION_HEADER] = json.dumps(
                    dict(
                        generation=restored_data.name,
                        manifest_sha256=manifest,
                        worker=path,
                        invocation=n,
                        frame_entries_before=0,
                        disk_cache_empty=n == 1,
                        worker_peak_kib=100000,
                        elapsed_ms=25,
                    )
                )
            return result

    report = preview_verification.verify_candidate(
        Session(), "http://localhost", restored_data, manifest
    )
    assert report["queries"] == 8 and report["manifest_sha256"] == manifest
    assert [body for path, body in calls if path == "/structured-query"][-4:] == list(
        probe.QUERIES.values()
    )
