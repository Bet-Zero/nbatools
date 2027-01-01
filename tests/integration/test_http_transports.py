"""Machine-readable public HTTP contract conformance across transports."""

from __future__ import annotations

import importlib
import json
import logging
import time
from http import HTTPStatus
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from nbatools.http.admission_control import BODY_LIMITS
from nbatools.http.api import app
from nbatools.http.public_errors import PUBLIC_METHOD_NOT_ALLOWED_DETAIL, REQUEST_ID_HEADER

CONTRACT = json.loads(Path("contracts/public_http_routes.json").read_text())
PUBLIC_ROUTES = CONTRACT["public_routes"]
CLIENT = TestClient(app, raise_server_exceptions=False)


def _module_name(path: str) -> str:
    return "api." + path.removeprefix("/").replace("-", "_")


def _new_vercel_handler(path: str, *, method: str):
    handler_type = importlib.import_module(_module_name(path)).handler
    handler = object.__new__(handler_type)
    handler.path = path
    handler.command = method
    handler.headers = HTTPMessage()
    handler.client_address = ("127.0.0.1", 1234)
    handler._nbatools_request_id = "req_contract"
    handler._nbatools_request_started_at = time.perf_counter()
    handler._request_started_at = time.monotonic()
    handler.connection = Mock()
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    handler.wfile = BytesIO()
    return handler


def _header_values(handler) -> dict[str, str]:
    return {call.args[0]: call.args[1] for call in handler.send_header.call_args_list}


def _matches_pattern(path: str, pattern: str) -> bool:
    return path.startswith(pattern.removesuffix("*")) if pattern.endswith("*") else path == pattern


def test_contract_body_budgets_match_shared_admission_control() -> None:
    contracted = {
        route["path"]: route["body_max_bytes"]
        for route in PUBLIC_ROUTES
        if route["body_max_bytes"] is not None
    }
    assert contracted == BODY_LIMITS


def test_contract_routes_match_fastapi_vercel_and_vercel_rewrites() -> None:
    expected = {route["path"]: route["method"] for route in PUBLIC_ROUTES}
    fastapi_methods = {
        route.path: next(iter(route.methods))
        for route in app.routes
        if getattr(route, "path", None) in expected
    }
    assert fastapi_methods == expected

    config = json.loads(Path("vercel.json").read_text())
    rewrites = {item["source"]: item["destination"] for item in config["rewrites"]}
    for path, method in expected.items():
        assert rewrites[path] == f"/api/{path.removeprefix('/').replace('-', '_')}"
        handler_type = importlib.import_module(_module_name(path)).handler
        assert handler_type.allowed_method == method
        assert hasattr(handler_type, f"do_{method}")
        assert hasattr(handler_type, "do_OPTIONS")


@pytest.mark.parametrize("route", PUBLIC_ROUTES, ids=lambda route: route["path"])
def test_wrong_methods_use_correlated_json_errors_across_transports(route) -> None:
    path = route["path"]
    expected_method = route["method"]
    wrong_method = "POST" if expected_method == "GET" else "GET"
    error_contract = CONTRACT["errors"]["method_not_allowed"]
    expected_allow = f"{expected_method}, OPTIONS"

    response = CLIENT.request(wrong_method, path)
    assert response.status_code == error_contract["status"]
    assert response.headers["content-type"].startswith(error_contract["content_type"])
    assert response.headers[REQUEST_ID_HEADER] == response.json()["request_id"]
    assert response.headers["allow"] == expected_allow
    assert response.json()["error"] == error_contract["code"]
    assert response.json()["detail"] == PUBLIC_METHOD_NOT_ALLOWED_DETAIL

    handler = _new_vercel_handler(path, method=wrong_method)
    getattr(handler, f"do_{wrong_method}")()
    headers = _header_values(handler)
    payload = json.loads(handler.wfile.getvalue())
    handler.send_response.assert_called_once_with(error_contract["status"])
    assert headers["Content-Type"] == error_contract["content_type"]
    assert headers[REQUEST_ID_HEADER] == payload["request_id"] == "req_contract"
    assert headers["Allow"] == response.headers["allow"] == expected_allow
    assert payload["error"] == error_contract["code"]
    assert payload["detail"] == PUBLIC_METHOD_NOT_ALLOWED_DETAIL


@pytest.mark.parametrize("method", ["HEAD", "PUT", "PATCH", "DELETE"])
def test_other_unsupported_verbs_use_precise_json_errors(method: str) -> None:
    error_contract = CONTRACT["errors"]["method_not_allowed"]
    response = CLIENT.request(method, "/query")
    assert response.status_code == error_contract["status"]
    assert response.headers["content-type"].startswith(error_contract["content_type"])
    assert response.headers["allow"] == "POST, OPTIONS"

    handler = _new_vercel_handler("/query", method=method)
    getattr(handler, f"do_{method}")()
    headers = _header_values(handler)
    handler.send_response.assert_called_once_with(error_contract["status"])
    assert headers["Content-Type"] == error_contract["content_type"]
    assert headers["Allow"] == response.headers["allow"]
    if method == "HEAD":
        assert response.content == handler.wfile.getvalue() == b""
    else:
        assert json.loads(handler.wfile.getvalue())["error"] == error_contract["code"]


@pytest.mark.parametrize("route", PUBLIC_ROUTES, ids=lambda route: route["path"])
def test_cors_preflight_meets_contract_across_transports(route) -> None:
    path = route["path"]
    cors = CONTRACT["cors"]
    response = CLIENT.options(
        path,
        headers={
            "Origin": "https://client.example",
            "Access-Control-Request-Method": route["method"],
            "Access-Control-Request-Headers": ", ".join(cors["required_request_headers"]),
        },
    )
    assert response.status_code == CONTRACT["intentional_differences"]["fastapi_options_status"]
    assert response.headers["access-control-allow-origin"] == cors["allow_origin"]
    for method in cors["required_methods"]:
        assert method in response.headers["access-control-allow-methods"]
    for header in cors["required_request_headers"]:
        assert header.lower() in response.headers["access-control-allow-headers"].lower()

    handler = _new_vercel_handler(path, method="OPTIONS")
    handler.do_OPTIONS()
    headers = _header_values(handler)
    handler.send_response.assert_called_once_with(
        CONTRACT["intentional_differences"]["vercel_options_status"]
    )
    assert headers["Access-Control-Allow-Origin"] == cors["allow_origin"]
    for method in cors["required_methods"]:
        assert method in headers["Access-Control-Allow-Methods"]
    for header in cors["required_request_headers"]:
        assert header in headers["Access-Control-Allow-Headers"]
    for header in cors["required_exposed_headers"]:
        assert header in headers["Access-Control-Expose-Headers"]


@pytest.mark.parametrize("path", ["/query", "/structured-query", "/query-feedback"])
@pytest.mark.parametrize(
    ("raw_body", "detail"),
    [
        (b"", "Request body must be a JSON object"),
        (b"{", "Request body must be valid JSON"),
        (b"[]", "Request body must be a JSON object"),
    ],
)
def test_malformed_bodies_share_json_validation_errors(
    path: str, raw_body: bytes, detail: str
) -> None:
    error_contract = CONTRACT["errors"]["validation_error"]
    response = CLIENT.post(
        path,
        content=raw_body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == error_contract["status"]
    assert response.headers["content-type"].startswith(error_contract["content_type"])
    assert response.json()["error"] == error_contract["code"]
    assert response.json()["detail"] == detail
    assert response.headers[REQUEST_ID_HEADER] == response.json()["request_id"]

    handler = _new_vercel_handler(path, method="POST")
    handler.headers["Content-Length"] = str(len(raw_body))
    handler.rfile = BytesIO(raw_body)
    getattr(handler, "do_POST")()
    payload = json.loads(handler.wfile.getvalue())
    handler.send_response.assert_called_once_with(error_contract["status"])
    assert payload["error"] == error_contract["code"]
    assert payload["detail"] == detail
    assert _header_values(handler)[REQUEST_ID_HEADER] == payload["request_id"]


def test_endpoint_validation_errors_are_correlated_across_transports() -> None:
    error_contract = CONTRACT["errors"]["validation_error"]
    raw_body = b"{}"
    response = CLIENT.post(
        "/query-feedback",
        content=raw_body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == error_contract["status"]
    assert response.json()["error"] == error_contract["code"]
    assert response.headers[REQUEST_ID_HEADER] == response.json()["request_id"]

    handler = _new_vercel_handler("/query-feedback", method="POST")
    handler.headers["Content-Length"] = str(len(raw_body))
    handler.rfile = BytesIO(raw_body)
    handler.do_POST()
    payload = json.loads(handler.wfile.getvalue())
    headers = _header_values(handler)
    assert payload["error"] == response.json()["error"]
    assert payload["detail"] == response.json()["detail"]
    assert headers[REQUEST_ID_HEADER] == payload["request_id"]


def test_early_body_rejections_keep_cors_headers() -> None:
    response = CLIENT.post(
        "/query",
        content=b"x" * (BODY_LIMITS["/query"] + 1),
        headers={"Content-Type": "application/json", "Origin": "https://client.example"},
    )
    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers[REQUEST_ID_HEADER] == response.json()["request_id"]


@pytest.mark.parametrize(
    ("path", "fastapi_target", "vercel_target", "error_name"),
    [
        (
            "/freshness",
            "nbatools.http.api.build_freshness_info",
            "api.freshness.freshness_response",
            "unexpected_error",
        ),
        (
            "/readiness",
            "nbatools.http.api.build_readiness_info",
            "api.readiness.readiness_response",
            "readiness_unavailable",
        ),
    ],
)
def test_unexpected_errors_follow_contract_and_keep_cors(
    path: str,
    fastapi_target: str,
    vercel_target: str,
    error_name: str,
) -> None:
    error_contract = CONTRACT["errors"][error_name]
    with patch(fastapi_target, side_effect=RuntimeError("private failure")):
        response = CLIENT.get(path, headers={"Origin": "https://client.example"})
    assert response.status_code == error_contract["status"]
    assert response.headers["content-type"].startswith(error_contract["content_type"])
    assert response.headers["access-control-allow-origin"] == CONTRACT["cors"]["allow_origin"]
    assert response.headers[REQUEST_ID_HEADER] == response.json()["request_id"]
    assert response.json()["error"] == error_contract["code"]
    assert "private failure" not in response.text

    handler = _new_vercel_handler(path, method="GET")
    with patch(vercel_target, side_effect=RuntimeError("private failure")):
        handler.do_GET()
    payload = json.loads(handler.wfile.getvalue())
    assert b"private failure" not in handler.wfile.getvalue()
    headers = _header_values(handler)
    handler.send_response.assert_called_once_with(error_contract["status"])
    assert headers["Content-Type"] == error_contract["content_type"]
    assert headers["Access-Control-Allow-Origin"] == CONTRACT["cors"]["allow_origin"]
    assert headers[REQUEST_ID_HEADER] == payload["request_id"]
    assert payload["error"] == error_contract["code"]


def test_early_and_unexpected_fastapi_failures_emit_one_completion_event(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="nbatools.operational")
    malformed = CLIENT.post(
        "/query",
        content=b"{",
        headers={"Content-Type": "application/json"},
    )
    with patch("nbatools.http.api.build_freshness_info", side_effect=RuntimeError("private")):
        unexpected = CLIENT.get("/freshness")

    events = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "nbatools.operational"
        and json.loads(record.message).get("event") == "public_request_complete"
    ]
    assert [(event["endpoint"], event["status"]) for event in events] == [
        ("/query", malformed.status_code),
        ("/freshness", unexpected.status_code),
    ]
    assert [event["request_id"] for event in events] == [
        malformed.headers[REQUEST_ID_HEADER],
        unexpected.headers[REQUEST_ID_HEADER],
    ]


def test_contract_records_intentional_local_only_route_differences() -> None:
    differences = CONTRACT["intentional_differences"]
    config = json.loads(Path("vercel.json").read_text())
    sources = [item["source"] for item in config["rewrites"]]
    fastapi_paths = [getattr(route, "path", "") for route in app.routes]

    for pattern in differences["fastapi_local_only_routes"]:
        assert any(_matches_pattern(path, pattern) for path in fastapi_paths)
    for pattern in differences["production_absent_routes"]:
        assert not any(_matches_pattern(source, pattern) for source in sources)

    extensions = differences["fastapi_local_cors_extensions"]
    response = CLIENT.options(
        "/api/admin/feedback/groups/example/triage",
        headers={
            "Origin": "https://client.example",
            "Access-Control-Request-Method": extensions["methods"][0],
            "Access-Control-Request-Headers": extensions["request_headers"][0],
        },
    )
    assert response.status_code == differences["fastapi_options_status"]
    for method in extensions["methods"]:
        assert method in response.headers["access-control-allow-methods"]
    for header in extensions["request_headers"]:
        assert header.lower() in response.headers["access-control-allow-headers"].lower()


@pytest.mark.parametrize("path", ["/query", "/structured-query"])
def test_invalid_search_across_transports(path: str, caplog: pytest.LogCaptureFixture):
    body = {"query": "private user request", "route": "irrelevant"}
    expected = CONTRACT["errors"]["validation_error"]
    response = CLIENT.post(path, json=body)
    assert response.status_code == expected["status"]
    payload = response.json()
    assert payload.pop("request_id") == response.headers[REQUEST_ID_HEADER]
    assert payload["error"] == expected["code"]
    assert payload["ok"] is False and "result" not in payload

    handler = _new_vercel_handler(path, method="POST")
    raw = json.dumps(body).encode()
    handler.headers["Content-Length"] = str(len(raw))
    handler.rfile = BytesIO(raw)
    handler.do_POST()
    handler.send_response.assert_called_once_with(expected["status"])
    hosted = json.loads(handler.wfile.getvalue())
    assert hosted.pop("request_id") == _header_values(handler)[REQUEST_ID_HEADER]
    assert hosted == payload
    assert "private user request" not in (response.text + caplog.text)


@pytest.mark.parametrize("path", ["/health", "/routes"])
def test_operational_endpoints_remain_available(path):
    response = CLIENT.get(path)
    assert response.status_code == 200
    handler = _new_vercel_handler(path, method="GET")
    handler.do_GET()
    handler.send_response.assert_called_once_with(200)
    payload = json.loads(handler.wfile.getvalue())
    assert response.json() == payload
    if path == "/routes":
        assert payload["routes"] == ["structured-query", "query"]
        assert "steps" in payload["request_schema"]["properties"]
        assert "analysis" in payload["analysis_schema"]["properties"]
        assert "stages" in payload["study_schema"]["properties"]
        operations = payload["operations"]
        structured = operations["structured-query"]
        assert structured["method"] == operations["query"]["method"] == "POST"
        assert set(structured["identities"]) == {"season", "season_type"}
        assert structured["page"]["page_size"]["maximum"] == 50
        assert structured["page"]["pair_logs"]["default"] is False
        assert operations["query"]["optional"]["page_size"] == structured["page"]["page_size"]
        assert structured["limits"] == dict(
            bytes=8192, depth=12, object_members=192, array_items=128
        )
        assert operations["query"]["limits"] == dict(
            bytes=4096, depth=4, object_members=64, array_items=20
        )
    else:
        assert payload["status"] == "ok" and payload["version"]


def test_search_quota_still_shared_between_endpoints(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setenv("NBATOOLS_ADMISSION_CONTROLS", "true")
    controller = AdmissionController(query_limit=1)
    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", controller)
    assert CLIENT.post("/structured-query", json={}).status_code == 422
    rejected = CLIENT.post("/query", json={})
    assert rejected.status_code == 429
    assert rejected.json()["error"] == "rate_limited"
    assert int(rejected.headers["Retry-After"]) > 0


def test_native_preview_observes_only_admitted_pinned_successes(tmp_path, monkeypatch):
    from nbatools.data import candidate_preview, data_source
    from nbatools.deadlines import remaining_query_work
    from nbatools.http.admission_control import AdmissionController
    from tests.integration.test_data_source import (
        FakeR2Client,
        _configure_r2,
        published_generation_objects,
    )

    objects, pin = published_generation_objects("candidate", {"raw/example.csv": b"verified"})
    client = FakeR2Client(objects)
    _configure_r2(monkeypatch, tmp_path, client)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv(data_source.DATA_GENERATION_ENV, "candidate")
    monkeypatch.setenv(candidate_preview.MANIFEST_ENV, pin)
    monkeypatch.setattr(
        "nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController(query_limit=3)
    )

    def search(endpoint, body):
        assert remaining_query_work() is not None
        with data_source.data_generation_context() as generation:
            assert data_source.data_path("raw/example.csv").read_bytes() == b"verified"
            return (200, {"ok": True, "generation": generation}) if body else (422, {"ok": False})

    def post(path, body, status):
        handler = _new_vercel_handler(path, method="POST")
        handler.headers["Content-Length"] = str(len(body))
        handler.rfile = BytesIO(body)
        handler.do_POST()
        handler.send_response.assert_called_once_with(status)
        return _header_values(handler).get(candidate_preview.QUALIFICATION_HEADER)

    monkeypatch.setattr("nbatools.http.search.run_search", search)
    try:
        first = json.loads(post("/query", b'{"query":"example"}', 200))
        repeat = json.loads(post("/structured-query", b'{"metric":"pts"}', 200))
        assert first["worker"] == repeat["worker"]
        assert first["invocation"] + 1 == repeat["invocation"]
        assert first["disk_cache_empty"] and not repeat["disk_cache_empty"]
        assert first["manifest_sha256"] == repeat["manifest_sha256"] == pin
        assert first["generation"] == repeat["generation"] == "candidate"
        assert first["elapsed_ms"] >= 0
        assert post("/query", b"{}", 422) is None
        assert post("/query", b"{}", 429) is None
        assert client.get_calls == [
            "generations/candidate/metadata/generation_manifest.json",
            "generations/candidate/raw/example.csv",
        ]
    finally:
        data_source.reset_data_source_cache()


def test_storage_error_is_redacted(monkeypatch):
    from nbatools.http.query_feedback import FeedbackStorageError

    def fail(*args, **kwargs):
        raise FeedbackStorageError("private storage credentials")

    monkeypatch.setattr("nbatools.http.query_feedback.store_feedback_record", fail)
    response = CLIENT.post(
        "/query-feedback",
        json={
            "feedback_source": "user_submitted",
            "feedback_type": "other",
            "query": "example",
        },
    )
    assert response.status_code == 500
    assert response.json()["error"] == "feedback_storage_error"
    assert "private storage credentials" not in response.text


def test_static_asset_must_stay_inside_dist(tmp_path):
    from nbatools.http.api_ui import ui_asset_response

    root = tmp_path / "dist"
    root.mkdir()
    secret = tmp_path / "private"
    secret.write_text("private")
    (root / "link").symlink_to(secret)
    for path in ("../private", "link"):
        status, data, _ = ui_asset_response(path, root)
        assert status == 404 and b"private" not in data


@pytest.mark.parametrize("filename", ["favicon.svg", "icons.svg"])
def test_ui_assets_in_local_server(tmp_path, monkeypatch, filename):
    monkeypatch.setattr("nbatools.http.api._UI_DIR", tmp_path)
    (tmp_path / filename).write_text("<svg/>")
    response = CLIENT.get("/" + filename)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text == "<svg/>"


def test_bundled_type_and_license_content_types(tmp_path):
    from nbatools.http.api_ui import ui_asset_response

    for file, mime in [("face.woff2", "font/woff2"), ("OFL.txt", "text/plain; charset=utf-8")]:
        (tmp_path / file).write_bytes(b"example")
        assert ui_asset_response(file, tmp_path) == (200, b"example", mime)


def both(path, body, status=200):
    response = CLIENT.post(path, json=body)
    handler = _new_vercel_handler(path, method="POST")
    raw = json.dumps(body).encode()
    handler.headers["Content-Length"] = str(len(raw))
    handler.rfile = BytesIO(raw)
    handler.do_POST()
    handler.send_response.assert_called_once_with(status)
    assert response.status_code == status, response.text[:200]
    hosted = json.loads(handler.wfile.getvalue())
    local = response.json()
    for payload in (hosted, local):
        payload.pop("request_id", None)
    assert hosted == local
    return local


@pytest.mark.needs_data
def test_box_scope_and_batch_limits_across_transports(restored_data, monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    scope = dict(
        game_id="0022500003",
        season="2025-26",
        season_type="Regular Season",
        generation=restored_data.name,
    )
    path = "/structured-query"
    nearby = ["0022500622", "0022500726"]
    response = both(path, {"box": scope | {"nearby": nearby}})
    assert response["box"]["game_id"] == scope["game_id"]
    assert [b["game_id"] for b in response["nearby"]] == nearby
    for changes in (
        dict(nearby=nearby * 2),
        dict(nearby=["0022500622", "0022500003"]),
        dict(nearby=nearby, include_inactive=True),
        dict(nearby=["../../file"]),
        dict(nearby=[22500622]),
    ):
        assert both(path, {"box": scope | changes}, 422)["error"] == "validation_error"
    assert both(path, {"box": scope | {"generation": "old"}}, 409)["error"] == "generation_changed"


@pytest.mark.needs_data
def test_qualified_rate_round_trip_and_sample_edits(restored_data, monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"
    words = "Best 3P% 2025-26 in wins minimum 12 games and 4 attempts per game"
    preview = both(path, {"interpret": words})
    request = preview["request"]
    assert request["steps"] == [{"wl": "W"}] and not request.get("min_attempts")
    assert request["analysis"]["having"] == [{"column": "avg_fg3a", "op": "ge", "value": 4}]
    assert request["analysis"]["minimums"] == [{"stat": "games", "by": ["player"], "minimum": 12}]
    assert preview["generation"] == restored_data.name
    edit = both(path, {"previous": request, "interpret": "In losses instead"})
    assert edit["request"] == request | {"steps": [{"wl": "L"}]}
    page = dict(request=edit["request"], generation=edit["generation"], page_size=4)
    result = both(path, page)["result"]
    direct = both("/query", {"query": words.replace("wins", "losses"), "page_size": 4})["result"]
    for key in ("rows", "request", "generation", "complete", "group_count"):
        assert direct[key] == result[key]
    assert len(result["rows"]) == 4
    assert both(path, page | {"generation": "old"}, 409)["error"] == "generation_changed"


@pytest.mark.needs_data
def test_paired_drill_is_one_bounded_page_across_adapters(restored_data, monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"
    query = "Maxey PPG w/o Embiid in wins in 2025-26"
    summary = both("/query", {"query": query})["result"]
    sides = [summary, summary["counterpart"]]
    base = dict(generation=restored_data.name, drill=0, page_size=38, pair_logs=True)
    for first, other in [sides, sides[::-1]]:
        page = base | dict(request=first["request"])
        pair = both(path, page)["result"]
        assert pair["counterpart"]["page_size"] == 38 - len(pair["rows"][0]["value"])
        assert "counterpart" not in pair["counterpart"]
        for log, expected in [(pair, first), (pair["counterpart"], other)]:
            assert log["generation"] == restored_data.name
            assert log["cutoff"] == summary["cutoff"]
            assert log["request"] == expected["request"] and not log["has_more"]
            games = log["rows"][0]["value"]
            assert [g["game_id"] for g in games] == expected["rows"][0]["game_ids"]
            # Independent sums from the season's player and team CSVs.
            assert (len(games), sum(g["pts"] for g in games), sum(g["ast"] for g in games)) == (
                (16, 479, 101) if expected is summary else (22, 671, 161)
            )
        assert "counterpart" not in both(path, page | dict(page_size=37))["result"]
    assert "counterpart" not in both(path, page | dict(pair_logs=False))["result"]
    assert both(path, page | dict(generation="old"), 409)["error"] == "generation_changed"


def test_paired_log_validation(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    request = dict(
        season="2025-26",
        season_type="Regular Season",
        player_ids=[3],
        metric="pts",
        calculation="average",
        steps=[dict(player_id=12, state="without")],
    )
    page = dict(generation="pinned", drill=0, request=request, pair_logs=True)
    for change in (
        dict(offset=1),
        dict(drill=1),
        dict(drill=None),
        dict(generation=None),
        dict(pair_logs="yes"),
        dict(pair_logs=1),
        dict(request=request | dict(steps=[])),
        dict(request=request | dict(player_ids=[3, 4])),
    ):
        assert both("/structured-query", page | change, 422)["error"] == "validation_error"


def test_search_budgets_and_strict_ids():
    base = {
        "season": "2025-26",
        "season_type": "Regular Season",
        "calculation": "count",
        "metric": "pts",
    }
    for ids in ([True], ["1"], [0], [1, 1]):
        assert (
            both("/structured-query", dict(base, player_ids=ids), 422)["error"]
            == "validation_error"
        )
    assert (
        both("/structured-query", {"request": base, "offset": 10}, 422)["error"]
        == "validation_error"
    )
    assert (
        both("/structured-query", {"request": base, "drill": 0}, 422)["error"] == "validation_error"
    )
    assert (
        both("/structured-query", {"request": base, "page_size": 51}, 422)["error"]
        == "validation_error"
    )


@pytest.mark.needs_data
def test_structured_journey(restored_data, monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"

    def board(minimum=5, maximum=None, metric="pts", **changes):
        return dict(
            {
                "season": "2025-26",
                "season_type": "Regular Season",
                "steps": [{"wl": "W"}, {"stat": "ast", "min_value": minimum, "max_value": maximum}],
                "metric": metric,
                "calculation": "average",
                "rank": "desc",
                "minimum": 10,
            },
            **changes,
        )

    for request, count, leader, games, total, unit in [
        (board(6), 59, 1629029, 36, 1276, "PPG"),
        (board(5, 5), 9, 1628983, 10, 311, "PPG"),
        (board(metric="ast"), 91, 203999, 42, 480, "APG"),
        (board(), 91, 1629029, 38, 1344, "PPG"),
    ]:
        result = both(path, request)["result"]
        top = result["rows"][0]
        assert result["group_count"] == count and result["unit"] == unit
        assert (top["rank"], top["player_id"], top["value"]) == (1, leader, total / games)
        assert (top["sample"]["performances"], top["sample"]["total"]) == (games, total)
    assert result["generation"] == restored_data.name
    page = {"request": result["request"], "generation": result["generation"], "page_size": 7}
    later = both(path, dict(page, offset=7))["result"]
    assert later["rows"] == result["rows"][7:14] and later["qualified"] == result["qualified"]
    assert both(path, dict(page, generation="different"), 409)["error"] == "generation_changed"
    log = []
    page["page_size"] = 13
    for offset in range(0, games, 13):
        detail = both(path, dict(page, offset=offset, drill=0))["result"]
        row = detail["rows"][0]
        assert detail["has_more"] == (offset + 13 < games)
        assert row["sample"] == top["sample"] and row["rank"] == 1
        log.extend(row["value"])
    assert [r["game_id"] for r in log] == top["game_ids"]
    for side, n, points in [("home", 20, 709), ("away", 18, 635)]:
        values = [g["pts"] for g in log if g["venue"] == side]
        assert (len(values), sum(values)) == (n, points)


@pytest.mark.needs_data
def test_english_replays_the_same_request(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    question = "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?"
    for text, count in [
        (question, 91),
        (question.replace("at least", "exactly"), 9),
        (question.replace("five", "six"), 59),
        (question.replace("points", "assists"), 91),
    ]:
        english = both("/query", {"query": text})["result"]
        direct = both("/structured-query", english["request"])["result"]
        assert english["group_count"] == count
        for key in ["matched", "qualified", "generation", "rows", "unit", "cutoff"]:
            assert english[key] == direct[key]


@pytest.mark.needs_data
@pytest.mark.parametrize(
    ("question", "kind", "day", "game", "wins"),
    [
        ("Lakers record on August 1 2020", "Regular Season", "2020-08-01", "0021901243", 0),
        (
            "Lakers record in the playoffs on October 11 2020",
            "Playoffs",
            "2020-10-11",
            "0041900406",
            1,
        ),
    ],
)
def test_delayed_season_calendar_matches_structured_scope(
    monkeypatch, question, kind, day, game, wins
):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    request = dict(
        subject="team",
        team_ids=[1610612747],
        season="2019-20",
        season_type=kind,
        start_date=day,
        end_date=day,
        metric="pts",
        calculation="record",
    )
    direct = both("/structured-query", request)["result"]
    assert direct["rows"][0]["game_ids"] == [game] and direct["matched"]["wins"] == wins
    translated = both("/query", {"query": question})["result"]
    assert translated["request"] == direct["request"] and translated["rows"] == direct["rows"]


@pytest.mark.needs_data
def test_nested_group_roundtrip(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    body = {
        "season": "2022-23",
        "season_type": "Regular Season",
        "metric": "pts",
        "calculation": "total",
        "rank": "desc",
        "group_by": ["player", "team"],
        "steps": [
            {
                "op": "and",
                "conditions": [
                    {
                        "op": "or",
                        "conditions": [
                            {"stat": "pts", "min_value": 37, "strict_min": True},
                            {"stat": "ast", "min_value": 10, "strict_min": True},
                        ],
                    },
                    {"stat": "pts", "owner": "opponent", "max_value": 110, "strict_max": True},
                ],
            }
        ],
    }
    result = both("/structured-query", {"request": body})["result"]
    assert result["matched"]["performances"] == 176
    opened = both(
        "/structured-query",
        {"request": result["request"], "drill": 0, "generation": result["generation"]},
    )["result"]
    assert opened["rows"][0]["sample"] == result["rows"][0]["sample"]
    body["steps"] = [{"stat": "pts", "min_value": 10}] * 32
    result = both("/structured-query", body)["result"]
    assert (
        both(
            "/structured-query",
            {"request": result["request"], "generation": result["generation"], "offset": 1},
        )["result"]["rows"][0]
        == result["rows"][1]
    )


@pytest.mark.needs_data
def test_builder_identity_directory(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    result = both(
        "/structured-query", {"identities": {"season": "2025-26", "season_type": "Regular Season"}}
    )
    assert len(result["teams"]) == 30 and len(result["players"]) == 582
    assert "PHI" in result["split_options"]
    for team, choices in result["split_options"].items():
        assert 1 <= len(choices) <= 3
        assert all(team in result["clubs"][str(pid)] for pid in choices)
    assert {"id": 1629029, "name": "Luka Dončić"} in result["players"]
    assert {"id": 1610612747, "name": "Los Angeles Lakers", "abbr": "LAL"} in result["teams"]


@pytest.mark.needs_data
def test_playoff_directory_includes_teams_that_missed_the_playoffs(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    result = both(
        "/structured-query", {"identities": {"season": "2023-24", "season_type": "Playoffs"}}
    )
    assert len(result["teams"]) == 30
    assert {"id": 1610612758, "name": "Sacramento Kings", "abbr": "SAC"} in result["teams"]
    players = {p["id"] for p in result["players"]}
    assert 1629029 in players and 1627734 not in players  # Luka played, Sabonis did not.


def test_unreviewed_source_errors_stay_private(monkeypatch):
    from nbatools.engine import EvidenceUnavailable

    def bad_input(*_):
        raise EvidenceUnavailable("private source /some/path, player X")

    monkeypatch.setattr("nbatools.http.search.answer", bad_input)
    result = both(
        "/structured-query",
        {
            "season": "2025-26",
            "season_type": "Regular Season",
            "metric": "pts",
            "calculation": "count",
        },
        422,
    )
    assert result["error"] == "missing_evidence"
    assert "private" not in result["detail"] and "/some/path" not in result["detail"]


@pytest.mark.needs_data
def test_shared_unavailable_scope_and_bad_drill(monkeypatch, restored_data):
    from datetime import date, timedelta

    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"
    current = dict(
        season="2026-27", season_type="Regular Season", metric="pts", calculation="count"
    )
    slice_dir = restored_data / "qualified_slices/2026-27_regular_season"
    through = date.fromisoformat(json.loads((slice_dir / "receipt.json").read_bytes())["through"])
    for changes, note in (
        (dict(start_date=(through + timedelta(days=1)).isoformat()), "latest verified final"),
        (dict(season="2024-25", season_type="Playoffs", period="Q1"), "Q1 boxes"),
    ):
        rejected = both(path, {**current, **changes}, 422)
        assert rejected["error"] == "missing_evidence"
        assert note in rejected["detail"]
    usage = dict(current, metric="usg_pct", calculation="rate", player_ids=[1641705])
    if (restored_data / "metadata/team-turnovers/2026-27_regular_season.json").is_file():
        rate = both(path, dict(usage, end_date="2026-12-10"))["result"]
        assert rate["complete"] and rate["rows"][0]["value"] == pytest.approx(36.8074944862)
        assert any("Estimated usage" in note for note in rate["notes"])
    else:
        rejected = both(path, usage, 422)
        assert rejected["error"] == "missing_evidence" and "team turnovers" in rejected["detail"]
    # Counting appearances does not need team turnovers.
    count = both(path, dict(current, metric="usg_pct", player_ids=[1641705]))["result"]
    assert count["complete"] and count["rows"][0]["value"] > 0
    bad_drill = both(path, dict(request=current, drill=1001, generation=count["generation"]), 422)
    assert bad_drill["error"] == "validation_error" and "group" in bad_drill["detail"]


@pytest.mark.parametrize("multi", [False, True])
def test_search_with_no_room_for_paging_rejected_before_execution(monkeypatch, multi):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())

    def unexpected(*_):
        raise AssertionError("Never start statistical work for an unpageable result")

    monkeypatch.setattr("nbatools.http.search.answer", unexpected)
    step = dict(
        stat="pts", min_value=10, max_value=130, strict_min=True, strict_max=True, owner="team"
    )
    body = dict(
        season="2025-26",
        season_type="Regular Season",
        calculation="count",
        metric="pts",
        steps=[step] * 31,
    )
    if multi:
        body.pop("calculation")
        body.pop("metric")
        body["analysis"] = dict(version="1", measures=["avg_pts", "avg_ast", "ft_pct"])
    # Both fit the raw transport, but the resolved
    # groups and mandatory navigation fields together would exceed the cap.
    refused = both("/structured-query", body, 422)
    assert refused["error"] == "json_budget_exceeded" and "page" in refused["detail"]


@pytest.mark.needs_data
def test_side_evidence_is_the_same_in_both_adapters(monkeypatch, restored_data):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    request = {
        "season": "2025-26",
        "season_type": "Regular Season",
        "subject": "team",
        "team_ids": [1610612747],
        "metric": "pts",
        "calculation": "record",
        "steps": [
            {"player_id": p, "conditions": [{"stat": "pts", "min_value": 30}]}
            for p in [2544, 1629029]
        ],
    }
    response = both(
        "/structured-query",
        dict(request=request, generation=restored_data.name, drill=0, page_size=2),
    )["result"]
    assert not response["context_only"] and response["has_more"]
    row = response["rows"][0]
    assert row["sample"]["wins"] == 3 and len(row["value"]) == 2
    for game in row["value"]:
        assert [p["player_id"] for p in game["participants"]] == [2544, 1629029]
        assert all(
            p["stats"]["pts"] >= 30 and p["appearance_team_abbr"] == "LAL"
            for p in game["participants"]
        )
    request["steps"] = [{"player_id": 203076, "state": "missed"}]
    context = both("/structured-query", request)["result"]
    assert context["context_only"] and not context["rows"]


@pytest.mark.needs_data
def test_stat_lines_and_resolved_inspection_across_transports(monkeypatch, restored_data):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    query = "Which players averaged at least 25 points, 7 rebounds and 7 assists over 50 or more regular-season games in 2024–25? Include shooting percentages and turnovers."
    english = both("/query", dict(query=query))["result"]
    path = "/structured-query"
    assert english["definition_version"] == "1" and english["group_count"] == 2
    assert english["request"]["group_by"] == "player"
    request = english["request"]
    assert both(path, request)["result"] == english
    page = dict(request=request, page_size=1, generation=english["generation"])
    for offset in [0, 1]:
        result = both(path, dict(page, offset=offset))["result"]
        assert result["rows"] == english["rows"][offset : offset + 1]
        assert result["has_more"] == (offset == 0)
    row = both(path, dict(page, drill=1, offset=2))["result"]["rows"][0]
    assert row["values"] == english["rows"][1]["values"]
    assert row["value"][0]["game_id"] == english["rows"][1]["game_ids"][2]
    assert (
        both(path, dict(page, drill=0, generation="changed"), 409)["error"] == "generation_changed"
    )
    assert both(path, dict(page, drill=5), 422)["error"] == "validation_error"
    bad = dict(request, analysis=dict(request["analysis"], rank_by="avg_invented"))
    assert both(path, bad, 422)["error"] == "validation_error"


@pytest.mark.needs_data
def test_partial_leaderboard_evidence_across_transports_and_legacy_order(
    monkeypatch, restored_data
):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    question = "Top 10 FG% in 2002–03, minimum 20 regular season games"
    english = both("/query", dict(query=question))["result"]
    assert not english["complete"] and not english["membership_complete"]
    assert english["group_count"] == 10 and not english["has_more"]
    assert english["possible_entrants"] == ["Reggie Slater"]
    assert [r["rank"] for r in english["rows"]] == [*range(1, 10), None]
    last = english["rows"][-1]
    assert last["tied"] is None and last["evidence"]["rank_range"] == [10, 11]
    assert last["evidence"]["eligibility_complete"] and not last["evidence"]["membership_complete"]
    request = english["request"]
    assert request["analysis"]["top"] == 10
    path = "/structured-query"
    final_page = both(
        path, dict(request=request, generation=restored_data.name, offset=9, page_size=3)
    )["result"]
    assert final_page["rows"] == [last] and not final_page["has_more"]
    # The legacy display limit does not select a top set. Raw position
    # numbers stay available for compatibility, with the same certainty.
    original = dict(request)
    del original["analysis"]
    legacy = both(path, dict(original, minimum=20, limit=10))["result"]
    tenth = legacy["rows"][-1]
    assert tenth["player_id"] == last["player_id"] and tenth["rank"] == 10
    assert not tenth["evidence"]["position_complete"] and tenth["evidence"]["rank_range"] == [
        10,
        11,
    ]
    assert not legacy["rank_complete"] and not legacy["complete"]
    assert any("provisional" in n.lower() for n in legacy["notes"])


@pytest.mark.needs_data
def test_comparison_across_transports_and_unpaged_stage_inspections(monkeypatch, restored_data):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    query = (
        "Top 5 increases in points per game from regular season to playoffs in 2023-24 "
        "minimum 50 regular season games and 10 playoff games without a drop in FG%"
    )
    result = both("/query", dict(query=query))["result"]
    assert result["definition_version"] == "2.1"
    path = "/structured-query"
    request = result["request"]
    assert both(path, request)["result"] == result
    page = dict(request=request, generation=result["generation"], page_size=2)
    assert both(path, dict(page, offset=2))["result"]["rows"] == result["rows"][2:4]
    group = both(path, dict(page, view="regular"))["result"]
    assert group["group_count"] > 200 and group["has_more"]
    drill = both(path, dict(page, drill=0, offset=66))["result"]
    assert [g["stage"] for g in drill["support"]["records"]] == ["regular", "post"]
    assert drill["support"]["count"] == 84
    assert (
        both(path, dict(page, generation="wrong", view="regular"), 409)["error"]
        == "generation_changed"
    )
    assert both(path, dict(page, view="other"), 422)["error"] == "validation_error"
    assert both(path, dict(page, drill=6), 422)["error"] == "validation_error"


@pytest.mark.needs_data
def test_time_and_opponent_dependence_on_both_http_adapters(monkeypatch, restored_data):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    for text, stat, value in [
        (
            "Points in Nikola Jokic's first 100 career appearances before age 21 from 2015-16 through 2016-17",
            "total_pts",
            493,
        ),
        (
            "Who averaged 25+ points and 7+ assists against top 5 defenses in at least 3 seasons from 2018-19 through 2023-24 minimum 5 games per season?",
            "seasons",
            5,
        ),
    ]:
        result = both("/query", dict(query=text))["result"]
        page = dict(request=result["request"], generation=restored_data.name, page_size=1)
        first = both("/structured-query", page)["result"]
        assert first["rows"] == result["rows"][:1]
        assert first["rows"][0]["values"][stat] == value
        inspected = both("/structured-query", dict(page, drill=0))["result"]
        record = inspected["support"]["records"][0]
        if stat == "seasons":
            assert record["links"][0]["row"]["rank"] <= 5 and result["group_count"] == 3
        else:
            assert record["context"]["ordinal"] == 52 and record["context"]["age"] == 20


@pytest.mark.needs_data
def test_period_results_and_prior_period_evidence_across_transports(monkeypatch, restored_data):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    text = (
        "Top 5 players by fourth quarter eFG% in wins after losing the third quarter "
        "in 2024-25 minimum 35 FGA"
    )
    result = both("/query", dict(query=text))["result"]
    path = "/structured-query"
    request = result["request"]
    direct = both(path, request)["result"]
    assert result == direct | {
        "notes": [
            "Regular season by default.",
            "Match the qualifying team and game before calculating the selected period.",
            *direct["notes"],
        ],
        "note_info": [
            {"code": "default_regular"},
            {"code": "period_link"},
            *direct["note_info"],
        ],
    }
    assert result["complete"] and result["generation"] == restored_data.name
    assert [s["period"] for s in result["stages"]] == ["Q3", "Q4"]
    assert result["rows"][0]["labels"]["player"] == "Norman Powell"
    assert result["rows"][0]["rate_inputs"]["efg_pct"] == [31.5, 39]
    page = dict(request=request, generation=restored_data.name, page_size=2)
    drill = both(path, dict(page, drill=0, offset=2))["result"]["support"]
    assert drill["count"] == 9 and len(drill["records"]) == 2
    for record in drill["records"]:
        assert record["game"]["stats"]["period"] == "Q4" and record["game"]["wl"] == "W"
        match = record["links"][0]["row"]
        assert match["keys"]["game"] == record["game"]["game_id"]
        assert match["values"]["avg_margin"] < 0 < match["values"]["avg_final_margin"]
    bad = both(
        "/query",
        dict(query="Top 3 teams per quarter by average points in the 2024-25 playoffs"),
        422,
    )
    assert bad["error"] == "missing_evidence" and "Conflicting" in bad["detail"]
    assert (
        both(path, dict(page, generation="previous", drill=0), 409)["error"] == "generation_changed"
    )


@pytest.mark.needs_data
def test_credited_shots_or_missing_coverage_across_transports(monkeypatch, restored_data):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    text = (
        "Top 5 players by assisted corner threes by shooter and passer "
        "in games 0022500003 0022500622 and 0022500726"
    )
    if not (restored_data / "raw/court_sources/2025-26_regular_season").is_dir():
        error = both("/query", dict(query=text), 422)
        assert error["error"] == "missing_evidence" and "shot" in error["detail"]
        return
    result = both("/query", dict(query=text))["result"]
    request = result["request"]
    path = "/structured-query"
    assert both(path, request)["result"] == result
    assert result["complete"] and result["group_count"] == 6
    row = result["rows"][0]
    assert row["labels"] == {"player": "OG Anunoby", "passer": "Mikal Bridges"}
    assert row["values"]["total_fg3m"] == 3
    page = dict(request=request, generation=restored_data.name, page_size=2, drill=0)
    first = both(path, page)["result"]
    last = both(path, dict(page, offset=2))["result"]
    assert first["has_more"] and not last["has_more"]
    events = first["support"]["records"] + last["support"]["records"]
    assert len({(r["game"]["game_id"], r["action"]["source_order_number"]) for r in events}) == 3
    for record in events:
        shot = record["action"]
        assert shot["player_id"] == row["keys"]["player"] and shot["fg3m"]
        assert shot["passer_id"] == row["keys"]["passer"] and "Corner" in shot["area"]


@pytest.mark.needs_data
def test_english_builder_and_cli_share_qualified_period_evidence(
    monkeypatch, restored_data, capsys
):
    from nbatools.cli.main import query, structured_query
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    text = "Jabari Smith Jr. second quarter field goal percentage in 2025-26"
    direct = both("/query", {"query": text})["result"]
    saved = both("/structured-query", direct["request"])["result"]
    # English can explain defaults that the resolved settings already specify.
    assert set(saved["notes"]) <= set(direct["notes"])
    assert direct == saved | {
        "notes": ["Regular season by default.", *saved["notes"]],
        "note_info": [{"code": "default_regular"}, *saved["note_info"]],
    }
    query(text)
    assert json.loads(capsys.readouterr().out)["result"] == direct
    stage = dict(
        kind="games",
        name="sample",
        season="2025-26",
        season_type="Regular Season",
        subject="player",
        period="Q2",
        by=["player"],
        player_ids=[1631095],
        measures=["fg_pct"],
    )
    request = dict(version="2", stages=[stage])
    named = both("/structured-query", request)["result"]
    structured_query(json.dumps(request))
    assert json.loads(capsys.readouterr().out)["result"] == named
    assert not direct["complete"] and not named["complete"]
    a, b = direct["rows"][0], named["rows"][0]
    assert a["value"] is None and b["values"]["fg_pct"] is None
    assert (
        [a["sample"]["numerator"], a["sample"]["denominator"]]
        == b["rate_inputs"]["fg_pct"]
        == [113, None]
    )
    for key in ("eligibility_complete", "membership_complete", "rate_ranges", "value_ranges"):
        assert a["evidence"][key] == b["evidence"][key]
    # One possible attempt could meet 253. A verified match cannot be claimed.
    stage["minimums"] = [dict(stat="fga", by=["player"], minimum=253)]
    for payload in [request, dict(direct["request"], min_attempts=253)]:
        answer = both("/structured-query", payload)["result"]
        assert not answer["complete"] and not answer["rows"]
        assert answer["additional_possible_groups"] == 1 and answer["possible_entrants"]
        if "period" in payload:
            assert "Possible additions include Jabari Smith Jr." in " ".join(answer["notes"])


def test_unsupported_passer_denominator_has_a_safe_explanation(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    stage = dict(
        name="attempts",
        kind="games",
        season="2025-26",
        season_type="Regular Season",
        basis="shots",
        shots={"assisted_by": [1628969]},
        game_ids=["0022500003"],
        measures=["fg_pct"],
    )
    for scope in (stage, stage | dict(shots={}, by=["player", "passer"])):
        result = both("/structured-query", dict(version="2", stages=[scope]), 422)
        assert result["error"] == "unsupported"
        assert "Misses have no credited passer" in result["detail"] and "points" in result["detail"]


def test_safe_wording_failure_distinct_from_clarification_and_calculation(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    question = "Who scored the most points in 2025-26 with dunk touchdowns?"
    for endpoint, message in [
        ("/query", {"query": question}),
        ("/structured-query", {"interpret": question}),
    ]:
        issue = both(endpoint, message, 422)
        assert issue["error"] == "unsupported"
        assert issue["problem"] == {"kind": "wording", "clause": "dunk touchdowns"}
        assert "result" not in issue
    choice = both("/query", {"query": "Best shooter in 2024-25"}, 422)
    assert choice["problem"] == {"kind": "choice"}


def test_presentation_size_cannot_bypass_engine_limits(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    for size in (None, 0, True, -1, 51, 100, "25", 25.5):
        payload = both("/query", {"query": "Maxey stats", "page_size": size}, 422)
        assert payload["error"] == "validation_error"


@pytest.mark.needs_data
def test_english_presentation_sizes_preserve_legacy_ordinals_and_ties(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    question = {
        "query": "Who averaged the most points in wins with at least five assists "
        "in 2025-26, minimum ten such games?"
    }
    legacy = both("/query", question)["result"]
    assert legacy["page_size"] == len(legacy["rows"]) == 20
    for n in (10, 25, 50):
        result = both("/query", {**question, "page_size": n})["result"]
        direct = both("/structured-query", {"request": legacy["request"], "page_size": n})["result"]
        assert result["group_count"] == direct["group_count"] == legacy["group_count"]
        assert result["page_size"] == len(result["rows"]) == n
        assert result["rows"] == direct["rows"]
        assert result["rows"][:20] == legacy["rows"][:n]


@pytest.mark.needs_data
def test_study_display_order_is_a_checked_continuation_across_adapters(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    base = both("/query", {"query": "Top 6 in median points in 2025-26", "page_size": 10})["result"]
    page = dict(
        request=base["request"], generation=base["generation"], order_by="-games", page_size=2
    )
    data = both("/structured-query", page)["result"]
    expected = sorted(range(len(base["rows"])), key=lambda i: -base["rows"][i]["values"]["games"])
    assert [x["drill_index"] for x in data["rows"]] == expected[:2]
    assert data["rows"][0]["keys"] == base["rows"][expected[0]]["keys"]
    assert data["leaders"][0] == base["rows"][0]
    for invalid in ({"order_by": "avg_ast"}, {"drill": 0}, {"generation": None}):
        assert both("/structured-query", page | invalid, 422)["error"] == "validation_error"


def test_ambiguity_names_the_affected_phrase_without_making_it_a_removable_clause(monkeypatch):
    from nbatools.http.admission_control import AdmissionController
    from nbatools.interpretation.language import PlayerChoice

    def ambiguous(query):
        raise PlayerChoice("lee", "Choose a player.", needs_id=True)

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    monkeypatch.setattr("nbatools.interpretation.interpret", ambiguous)
    for path, key in (("/query", "query"), ("/structured-query", "interpret")):
        issue = both(path, {key: "Baker vs Lee PPG in wins"}, 422)
        assert issue["problem"] == {"kind": "choice", "clause": "lee", "resolve_as": "player_id"}


@pytest.mark.needs_data
def test_choose_between_same_named_players_in_english(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    question = "Marcus Williams PPG in 2007–08"
    issue = both("/query", dict(query=question), 422)
    assert issue["problem"] == {
        "kind": "choice",
        "clause": "marcus williams",
        "resolve_as": "player_id",
    }
    games = []
    for pid, teams in ((200766, ["NJN"]), (201173, ["LAC", "SAS"])):
        query = question.replace("Marcus Williams", f"player #{pid}")
        result = both("/query", dict(query=query))["result"]
        assert result["request"]["player_ids"] == [pid]
        (row,) = result["rows"]
        assert sorted(row["team_abbrs"]) == teams
        assert row["sample"]["average"] == row["sample"]["total"] / row["sample"]["games"]
        games.append(set(row["game_ids"]))
    assert all(games) and games[0] != games[1]


def test_contextual_preview_uses_validated_previous_request_on_both_transports(monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"
    original = both(path, {"interpret": "Player ID 2544 APG in home wins 2025-26"})["request"]
    preview = both(path, {"interpret": "Against the Celtics", "previous": original})
    assert preview["request"] == original | {"opponent_ids": [1610612738]}
    assert "result" not in preview
    changed = both(path, {"interpret": "When he scored 30+", "previous": preview["request"]})
    assert changed["request"]["steps"] == [*original["steps"], {"stat": "pts", "min_value": 30}]
    assert changed["request"]["opponent_ids"] == [1610612738]
    assert (
        both(path, {"interpret": "By month", "previous": {"query": "invalid"}}, 422)["error"]
        == "validation_error"
    )
    unknown = both(path, {"interpret": "When he was 100% healthy", "previous": original}, 422)
    assert unknown["error"] == "unsupported" and unknown["problem"]["kind"] == "operation"
    ambiguous = both(
        path,
        {"interpret": "Against the Lakers", "previous": original | {"team_ids": [1610612747]}},
        422,
    )
    assert ambiguous["error"] == "clarification" and ambiguous["problem"]["kind"] == "choice"


@pytest.mark.needs_data
@pytest.mark.parametrize(("side", "other"), [("with", "without"), ("without", "with")])
def test_signed_split_round_trip_on_both_transports(restored_data, monkeypatch, side, other):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"
    ordinary = both(path, {"interpret": "Maxey PPG with and without Embiid in 2025-26 wins"})
    original = ordinary["request"]
    assert "split_difference" not in original
    assert (
        both(path, {"previous": original, "interpret": "How much more?"}, 422)["error"]
        == "clarification"
    )
    question = (
        f"How many more points per game did Tyrese Maxey average {side} Joel Embiid "
        f"than {other} him in 2025–26 regular-season wins?"
    )
    request = original | {"split_difference": f"{side}_minus_{other}"}
    preview = both(path, {"interpret": question})
    assert preview["generation"] == restored_data.name
    assert preview["request"] == request and "result" not in preview
    edit = both(path, {"previous": original, "interpret": f"How much more {side} him?"})
    assert edit["request"] == request
    result = both("/query", {"query": question})["result"]
    assert result["request"] == request and result["complete"]
    assert [r["group"]["presence"] for r in result["rows"]] == ["with", "without"]
    assert result["differences"]["primary"] == 671 / 22 - 479 / 16
    assert both(path, request)["result"] == result
    short = both(
        path, {"interpret": "How much more did Maxey average with Embiid in 2025–26 wins?"}
    )
    assert "Average interpreted as points per game." in short["notes"]
    assert short["request"] == original | {"split_difference": "with_minus_without"}


@pytest.mark.needs_data
def test_signed_split_drills_and_validation_on_both_transports(restored_data, monkeypatch):
    from nbatools.http.admission_control import AdmissionController

    monkeypatch.setattr("nbatools.http.api_handlers.ADMISSION_CONTROLLER", AdmissionController())
    path = "/structured-query"
    original = dict(
        season="2025-26",
        season_type="Regular Season",
        subject="player",
        player_ids=[1630178],
        split_by_player=203954,
        metric="pts",
        calculation="average",
        group_by="player",
        minimum=1,
        rank=None,
        steps=[{"wl": "W"}],
    )
    request = original | {"split_difference": "without_minus_with"}
    page = dict(request=request, generation=restored_data.name)
    for source in (original, request):
        detail = both(path, dict(page, request=source, drill=1))["result"]
        assert detail["request"] == source and "differences" not in detail
        assert detail["rows"][0]["group"]["presence"] == "without"
        assert len(detail["rows"][0]["value"]) == 16
    first = both(path, dict(page, page_size=1))["result"]
    assert first["has_more"] and "differences" not in first
    assert both(path, dict(page, generation="stale"), 409)["error"] == "generation_changed"
    for invalid in (
        dict(page, page_size=51),
        dict(page, pair_logs=True, drill=0),
        dict(request=request, drill=1),
        dict(request=request, offset=1),
        request | {"split_difference": "reverse"},
        {"previous": request | {"split_by_player": None}, "interpret": "in losses"},
    ):
        assert both(path, invalid, 422)["error"] == "validation_error"
