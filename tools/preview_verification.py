"""Preflight and authenticate hosted NBA Tools checks without warming the query worker."""

from __future__ import annotations

import argparse
import re
from hashlib import sha256
from urllib.parse import urlsplit

import requests

PUBLIC_APP = "https://nbatools.vercel.app"
APP_FORM_LABEL = "Ask an NBA question"
APP_BOOTSTRAP = frozenset({"/health", "/freshness"})
BROWSER_HEADERS = frozenset({"accept", "content-type", "user-agent", "origin", "referer"})
AUTH_HEADERS = frozenset(
    {
        "authorization",
        "cookie",
        "x-vercel-protection-bypass",
        "x-vercel-set-bypass-cookie",
        "x-vercel-trusted-oidc-idp-token",
    }
)
REENCODED_HEADERS = frozenset(
    {
        "content-encoding",
        "content-length",
        "transfer-encoding",
        "connection",
        "keep-alive",
        "set-cookie",
        "trailer",
        "upgrade",
        "proxy-authenticate",
        "proxy-authorization",
    }
)


class PreviewVerificationError(ValueError):
    """A bounded preview check could not be performed."""


def check_application_shell(response: requests.Response) -> None:
    """Check the root, title and built module before relying on an exchange cookie."""
    if not (
        response.status_code == 200
        and response.headers.get("Content-Type", "").lower().startswith("text/html")
        and re.search(r"<title>\s*nbatools\s*</title>", response.text, re.I)
        and re.search(r"""<div\b[^>]*\bid=["']root["']""", response.text, re.I)
        and re.search(r"""<script\b[^>]*\bsrc=["']/assets/[^"']+\.js["']""", response.text, re.I)
    ):
        raise PreviewVerificationError("Expected the nbatools application shell")


def _request(session: requests.Session, method: str, url: str, **kwargs) -> requests.Response:
    return session.request(method, url, allow_redirects=False, verify=True, timeout=18, **kwargs)


def _marker(response: requests.Response) -> dict:
    return {"status": response.status_code, "request_id": response.headers.get("x-vercel-id")}


def exchange_share(session: requests.Session, origin: str, secret: str) -> dict:
    """Check preview protection and exchange an already-authorized, deployment-scoped share.

    The caller binds the origin to the READY Vercel deployment and owns link revocation.
    A new session prevents existing credentials from making the anonymous check misleading.
    """
    if (
        not re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", origin)
        or origin == PUBLIC_APP
        or not secret
        or session.cookies
        or session.auth
        or any(key.lower() in AUTH_HEADERS for key in session.headers)
    ):
        raise PreviewVerificationError("Expected an immutable preview origin and a clean session")
    try:
        anonymous = _request(session, "GET", origin + "/")
        location = urlsplit(anonymous.headers.get("location", ""))
        redirects = {302, 303, 307, 308}
        if not (
            anonymous.status_code in {401, 403}
            or anonymous.status_code in redirects
            and location.hostname == "vercel.com"
        ):
            raise PreviewVerificationError("Preview protection was not observed")
        exchange = _request(session, "GET", origin + "/", params={"_vercel_share": secret})
        if exchange.status_code not in redirects or not session.cookies:
            raise PreviewVerificationError("Preview exchange did not establish a session")
        app = _request(session, "GET", origin + "/")
        check_application_shell(app)
    except requests.RequestException:
        raise PreviewVerificationError("Preview exchange transport failed") from None
    return {
        "anonymous": _marker(anonymous),
        "exchange": _marker(exchange),
        "application": _marker(app),
    }


def browser_context(
    browser, session: requests.Session, origin: str, *, retain_query=None, **options
):
    """Render the real hosted app while using the environment's trusted CA.

    In preflight, omit retain_query to prohibit all query POSTs. For a browser
    case, supply a callback to preserve the actual response before UI assertions.
    """
    context = browser.new_context(service_workers="block", **options)
    expected = urlsplit(origin)
    query_started = False

    def handle(route):
        nonlocal query_started
        request = route.request
        url = urlsplit(request.url)
        if (url.scheme, url.netloc) != (expected.scheme, expected.netloc):
            route.abort()
            return
        if request.method == "POST" and url.path == "/query" and retain_query and not query_started:
            query_started = True
        elif request.method not in {"GET", "HEAD"} or not (
            url.path in {"/", "/favicon.svg"}
            or url.path.startswith("/assets/")
            or retain_query
            and url.path in APP_BOOTSTRAP
        ):
            route.abort()
            return
        headers = {
            key: val for key, val in request.headers.items() if key.lower() in BROWSER_HEADERS
        }
        try:
            response = _request(
                session,
                request.method,
                request.url,
                headers=headers,
                data=request.post_data_buffer if request.method == "POST" else None,
            )
        except requests.RequestException:
            route.abort()
            return
        if request.method == "POST":
            # Preserve real request identity and bytes even when a later viewport check fails.
            retain_query(
                response.content,
                _marker(response)
                | {
                    "sha256": sha256(response.content).hexdigest(),
                },
            )
        route.fulfill(
            status=response.status_code,
            headers={
                key: val
                for key, val in response.headers.items()
                if key.lower() not in REENCODED_HEADERS
            },
            body=response.content,
        )

    context.route("**/*", handle)
    return context


def preflight(origin: str, chromium_path: str | None) -> None:
    """Prove the real shell and browser transport before asking for protected access."""
    loopback = re.fullmatch(r"http://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?", origin)
    if origin != PUBLIC_APP and not loopback:
        raise PreviewVerificationError("Use the public NBA Tools origin or a loopback app")
    from playwright.sync_api import sync_playwright

    with requests.Session() as session, sync_playwright() as driver:
        check_application_shell(_request(session, "GET", origin + "/"))
        browser = driver.chromium.launch(executable_path=chromium_path)
        try:
            context = browser_context(browser, session, origin)
            page = context.new_page()
            page.goto(origin, wait_until="domcontentloaded", timeout=20_000)
            page.get_by_label(APP_FORM_LABEL).wait_for(state="visible", timeout=10_000)
        finally:
            browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default=PUBLIC_APP)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    preflight(args.origin, args.chromium)
    print("App shell, TLS-verified browser transport and query form passed. Queries sent: 0.")


if __name__ == "__main__":
    main()
