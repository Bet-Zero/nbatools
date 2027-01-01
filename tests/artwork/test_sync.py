import json
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image

from nbatools import artwork
from tests.artwork.fixtures import TEAMS, entry
from tools.artwork import images, storage
from tools.artwork.storage import R2, Local
from tools.artwork.sync import sync


def test_dry_run_optimized_inventory_and_permissions(tmp_path):
    local = Local(tmp_path / "bucket")
    rows = [entry(tmp_path), entry(tmp_path, mark=True, export=False)]
    now = datetime.now(UTC)
    planned = sync(local, rows, tmp_path, now=now)
    assert planned["writes"] == 7 and not local.root.exists()
    report = sync(local, rows, tmp_path, now=now, apply=True)
    assert planned["manifest"] == report["manifest"]
    state = artwork.decode(local.read()[0])
    for row in state["assets"].values():
        for variant, limit in (("thumb", 112), ("card", 640), ("master", 800)):
            path = local.root / artwork.image_key(row["files"][variant])
            assert storage.digest(path.read_bytes()) == row["files"][variant]
            with Image.open(path) as im:
                assert im.format == "WEBP" and im.size == (limit, limit)
                assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0
    index = artwork.public_index(state, str)
    assert {r["player"]: r["export"] for r in index["assets"]} == {0: False, 1: True}
    assert not any(s in json.dumps(index) for s in ("master", "rights", "fixture"))
    assert sync(local, rows, tmp_path, missing=True, apply=True)["writes"] == 0
    rows[0].display = False
    sync(local, rows, tmp_path, missing=True, apply=True)
    assert list(artwork.decode(local.read()[0])["assets"]) == [rows[1].key]


def test_pinned_updates_preserve_good_images_and_history(tmp_path):
    local = Local(tmp_path / "bucket")
    first = entry(tmp_path)
    sync(local, [first], tmp_path, apply=True)
    before = local.read()
    (tmp_path / first.source).write_bytes(b"not an image")
    assert sync(local, [first], tmp_path, apply=True, days=0)["results"][first.key].startswith(
        "failed"
    )
    replacement = entry(tmp_path, 1, team=TEAMS[0], club="BOS", player=1)
    first.source = replacement.source
    assert (
        sync(local, [first], tmp_path, apply=True)["results"][first.key]
        == "review:" + replacement.approved
    )
    assert local.read() == before
    sync(local, [replacement], tmp_path, apply=True)
    row = artwork.decode(local.read()[0])["assets"][first.key]
    assert row["previous"]["sha256"] == first.approved
    assert row["sha256"] == replacement.approved
    with pytest.raises(ValueError, match="Concurrent"):
        local.write(artwork.MANIFEST, *before)


def test_corrupt_opaque_blank_tiny_and_placeholder():
    for size, color in [(128, "red"), (256, "red"), (256, None), (256, "grey")]:
        im = Image.new("RGBA", (size, size), color)
        if color == "grey":
            im.paste((0, 0, 0, 0), (0, 0, 100, 256))
        data = BytesIO()
        im.save(data, "PNG")
        with pytest.raises(ValueError):
            images.validate(data.getvalue(), True)
    with pytest.raises(ValueError):
        images.validate(b"x" * 1000, True)


def test_selected_updates_and_stint_gaps(tmp_path):
    local = Local(tmp_path / "bucket")
    rows = [entry(tmp_path, i) for i in range(3)]
    games = tmp_path / "games.csv"
    games.write_text(
        "player_id,team_id,team_abbr,season\n"
        f"1,{TEAMS[1]},DEN,2025-26\n2,{TEAMS[1]},DEN,2025-26\n1,{TEAMS[0]},BOS,2026-27\n"
    )
    report = sync(local, rows, tmp_path, players=[1], apply=True, paths=[games])
    assert list(report["results"]) == [rows[0].key]
    assert set(report["coverage"].values()) == {
        "new-team",
        "missing-mark",
        "new-player",
        "missing-season",
    }
    now = datetime.now(UTC)
    first = sync(local, rows, tmp_path, limit=1, now=now)["results"]
    second = sync(local, rows, tmp_path, limit=1, now=now + timedelta(days=1))["results"]
    assert list(first.values()).count("deferred") == 1
    assert {first[rows[2].key], second[rows[2].key]} == {"ready", "deferred"}
    with pytest.raises(ValueError, match="Duplicate"):
        sync(local, [rows[0]] * 2, tmp_path)
    with pytest.raises(ValueError, match="bounds"):
        sync(local, rows, tmp_path, workers=5)
    duplicate = rows[0].model_copy(update={"player": 4})
    assert "duplicate" in sync(local, [duplicate], tmp_path)["results"][duplicate.key]


def test_retries_and_etag(monkeypatch, tmp_path):
    local = Local(tmp_path / "bucket")
    row = entry(tmp_path)
    data = (tmp_path / row.source).read_bytes()
    row.source = "nba-latest"
    calls = []

    class Response:
        headers = {"Content-Type": "image/png", "ETag": "v1"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, n):
            yield data

    def get(url, **kwargs):
        calls.append(kwargs)
        response = Response()
        response.status_code = [503, 200, 304][len(calls) - 1]
        return response

    monkeypatch.setattr(images.requests, "get", get)
    monkeypatch.setattr(images.time, "sleep", lambda n: None)
    now = datetime.now(UTC)
    sync(local, [row], tmp_path, apply=True, now=now)
    sync(local, [row], tmp_path, apply=True, now=now + timedelta(days=31))
    assert len(calls) == 3 and calls[-1]["headers"] == {"If-None-Match": "v1"}
    assert not calls[0]["allow_redirects"]


def test_r2_offline_protocol_and_caps(monkeypatch, tmp_path):
    # No SDK keys or networks. Exercise the actual R2 adapter and delivery cache.
    objects = {}

    class Bucket:
        def get_paginator(self, name):
            return self

        def paginate(self, **kwargs):
            yield {"Contents": [dict(Key=k, Size=len(v)) for k, v in objects.items()]}

        def get_object(self, Bucket, Key):
            assert Bucket == "nbatools-artwork"
            if Key not in objects:
                raise storage.ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
            return {"Body": BytesIO(objects[Key]), "ETag": '"1"'}

        def put_object(self, Bucket, Key, Body, **kwargs):
            assert Bucket == "nbatools-artwork"
            if Key in objects:
                assert kwargs["IfMatch"] == '"1"'
            else:
                assert kwargs["IfNoneMatch"] == "*"
            objects[Key] = Body

        def generate_presigned_url(self, method, Params, ExpiresIn):
            assert method == "get_object" and ExpiresIn == 3600
            return Params["Key"]

    monkeypatch.setattr(storage, "client", lambda **kwargs: Bucket())
    monkeypatch.setattr(artwork, "client", Bucket)
    monkeypatch.setattr(artwork, "_until", 0)
    monkeypatch.setattr(artwork, "_payload", b"")
    row = entry(tmp_path)
    store = R2(apply=True)
    sync(store, [row], tmp_path, apply=True)
    row.export = False
    sync(store, [row], tmp_path, apply=True)
    assert not json.loads(artwork.delivery())["assets"][0]["export"]
    before = objects.copy()
    monkeypatch.setattr("tools.artwork.sync.MAX_BYTES", 10)
    with pytest.raises(ValueError, match="budget"):
        sync(store, [row], tmp_path, apply=True)
    assert objects == before


def test_inventory_reports_stale_broken_and_unreferenced_without_mutation(tmp_path):
    from tools.artwork.sync import inspect_store

    local = Local(tmp_path / "bucket")
    rows = [entry(tmp_path), entry(tmp_path, mark=True)]
    now = datetime.now(UTC)
    sync(local, rows, tmp_path, apply=True, now=now)
    before = local.read()
    item = artwork.decode(before[0])["assets"][rows[0].key]
    (local.root / artwork.image_key(item["files"]["thumb"])).unlink()
    extra = artwork.image_key("0" * 64)
    local.write(extra, b"retained")
    info = inspect_store(local, now=now + timedelta(days=31))
    assert info["results"] == {rows[0].key: "broken", rows[1].key: "stale"}
    assert info["unreferenced"] == [extra] and info["unreferenced_bytes"] == 8
    assert local.read() == before
    repair = sync(local, rows, tmp_path, missing=True, apply=True, now=now + timedelta(days=31))
    # One thumbnail plus the manifest's refreshed check time.
    assert repair["writes"] == 2
    assert (local.root / artwork.image_key(item["files"]["thumb"])).is_file()
    assert inspect_store(local)["results"][rows[0].key] == "present"


def test_delivery_signs_only_dedicated_image_gets(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setenv("ARTWORK_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("ARTWORK_READ_ACCESS_KEY_ID", "example")
    monkeypatch.setenv("ARTWORK_READ_SECRET_ACCESS_KEY", "example-secret")
    monkeypatch.delenv("ARTWORK_WRITE_ACCESS_KEY_ID", raising=False)
    with pytest.raises(KeyError):
        artwork.client(writer=True)
    key = artwork.image_key("f" * 64)
    url = artwork.client().generate_presigned_url(
        "get_object", Params={"Bucket": artwork.BUCKET, "Key": key}, ExpiresIn=3600
    )
    parsed = urlsplit(url)
    assert parsed.hostname == "a" * 32 + ".r2.cloudflarestorage.com"
    assert parsed.path == "/nbatools-artwork/" + key
    assert parse_qs(parsed.query)["X-Amz-Expires"] == ["3600"]
    assert "example-secret" not in url
    with pytest.raises(ValueError):
        artwork.image_key("../../nbatools-data")


def test_interrupted_batch_keeps_previous_manifest(tmp_path, monkeypatch):
    store = Local(tmp_path / "bucket")
    sync(store, [entry(tmp_path)], tmp_path, apply=True)
    before = store.read()
    write = store.write

    def fail(key, data, *args):
        if key == artwork.MANIFEST:
            raise OSError("simulated transport interruption")
        write(key, data, *args)

    monkeypatch.setattr(store, "write", fail)
    second = entry(tmp_path, 1)
    with pytest.raises(OSError):
        sync(store, [second], tmp_path, apply=True)
    assert store.read() == before
    monkeypatch.setattr(store, "write", write)
    assert sync(store, [second], tmp_path, apply=True)["writes"] == 1


def test_denied_source_is_not_requested_and_revocation_is_immediate(tmp_path, monkeypatch):
    store = Local(tmp_path / "bucket")
    row = entry(tmp_path)
    sync(store, [row], tmp_path, apply=True)
    row.acquire = False
    row.export = False
    monkeypatch.setattr(
        "tools.artwork.sync.acquire", lambda *args: pytest.fail("unauthorized request")
    )
    sync(store, [row], tmp_path, apply=True, days=0)
    assert not artwork.decode(store.read()[0])["assets"][row.key]["export"]
    row.display = False
    sync(store, [row], tmp_path, apply=True, players=[4])
    assert not artwork.decode(store.read()[0])["assets"]


def test_manifest_endpoint_never_uses_query_inputs_or_echoes_failure(monkeypatch):
    from api import artwork as route

    def request():
        handler = object.__new__(route.handler)
        handler.path = "/api/artwork?url=https://untrusted.invalid/"
        handler.wfile = BytesIO()
        headers = {}
        handler.send_response = lambda status: headers.update(status=status)
        handler.send_header = headers.__setitem__
        handler.end_headers = lambda: None
        handler.do_GET()
        return headers, handler.wfile.getvalue()

    monkeypatch.setattr(route, "delivery", lambda: b'{"version":1,"assets":[]}')
    headers, body = request()
    assert headers["status"] == 200 and headers["Cache-Control"] == "private, max-age=240"
    assert json.loads(body) == {"version": 1, "assets": []}

    def offline():
        raise OSError("sensitive SDK failure")

    monkeypatch.setattr(route, "delivery", offline)
    headers, body = request()
    assert headers["status"] == 503 and headers["Cache-Control"] == "no-store"
    assert body == b""
