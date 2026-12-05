from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests

from tools.preview_verification import (
    PreviewVerificationError,
    browser_context,
    check_application_shell,
    exchange_share,
)

ORIGIN = "https://nbatools-example-verified.vercel.app"
SHELL = '<title>nbatools</title><script src="/assets/index-built.js"></script><div id="root"></div>'


def sample(code=200, *, body=SHELL, headers=None):
    response = requests.Response()
    response.status_code = code
    response._content = body.encode()
    response.headers.update(headers or {"Content-Type": "text/html"})
    return response


def test_shell_requires_actual_application_markup():
    check_application_shell(sample())
    with pytest.raises(PreviewVerificationError):
        check_application_shell(sample(body=SHELL.replace("nbatools", "Log in to Vercel")))
    with pytest.raises(PreviewVerificationError):
        check_application_shell(sample(body=SHELL.replace("/assets/", "/elsewhere/")))


def test_exchange_verifies_protection_and_final_page_in_one_tls_checked_session():
    with requests.Session() as session:

        def reply(method, url, **kwargs):
            assert method == "GET" and url == ORIGIN + "/"
            assert kwargs["allow_redirects"] is False and kwargs["verify"] is True
            if kwargs.get("params"):
                session.cookies.set("preview", "fictitious")
                return sample(307)
            if session.cookies:
                return sample()
            return sample(302, headers={"location": "https://vercel.com/sso-api"})

        session.request = Mock(side_effect=reply)
        report = exchange_share(session, ORIGIN, "fictional-preview-grant")
        assert [step["status"] for step in report.values()] == [302, 307, 200]
        assert session.request.call_count == 3
        assert "fictional-preview-grant" not in repr(report)


def test_exchange_rejects_unprotected_root_without_sending_the_share():
    with requests.Session() as session:
        session.request = Mock(return_value=sample())
        with pytest.raises(PreviewVerificationError, match="protection"):
            exchange_share(session, ORIGIN, "fictional-preview-grant")
        session.request.assert_called_once()
        assert "params" not in session.request.call_args.kwargs


def test_browser_route_sends_at_most_one_query_and_preserves_response_before_render():
    browser = Mock()
    retain = Mock()
    session = Mock()
    session.request.return_value = sample(
        headers={"x-vercel-id": "request-id", "content-encoding": "br", "set-cookie": "discard"}
    )
    context = browser_context(browser, session, ORIGIN, retain_query=retain)
    browser.new_context.assert_called_once_with(service_workers="block")
    handle = context.route.call_args.args[1]

    def dispatch(method, url):
        route = Mock()
        route.request = SimpleNamespace(
            method=method,
            url=url,
            headers={
                "content-type": "application/json",
                "cookie": "forbidden-in-forwarded-headers",
            },
            post_data_buffer=b'{"query":"fixture"}',
        )
        handle(route)
        return route

    first = dispatch("POST", ORIGIN + "/query")
    assert not first.abort.called
    retain.assert_called_once()
    assert retain.call_args.args[1]["request_id"] == "request-id"
    assert first.fulfill.call_args.kwargs["headers"] == {"x-vercel-id": "request-id"}
    assert session.request.call_args.kwargs["headers"] == {"content-type": "application/json"}
    assert session.request.call_args.kwargs["verify"] is True
    dispatch("POST", ORIGIN + "/query").abort.assert_called_once()
    dispatch("GET", ORIGIN + "/readiness").abort.assert_called_once()
    dispatch("GET", "https://elsewhere.vercel.app/assets/index.js").abort.assert_called_once()
    session.request.assert_called_once()


def test_preflight_browser_transport_blocks_queries():
    browser, session, route = Mock(), Mock(), Mock()
    route.request.method, route.request.url = "POST", ORIGIN + "/query"
    context = browser_context(browser, session, ORIGIN)
    context.route.call_args.args[1](route)
    route.abort.assert_called_once()
    session.request.assert_not_called()


@pytest.mark.parametrize("header", ["Cookie", "x-vercel-protection-bypass", "Authorization"])
def test_exchange_rejects_authenticated_session_before_anonymous_check(header):
    with requests.Session() as session:
        session.headers[header] = "fictional-credential"
        session.request = Mock()
        with pytest.raises(PreviewVerificationError, match="clean session"):
            exchange_share(session, ORIGIN, "fictional-preview-grant")
        session.request.assert_not_called()
