"""Check a built app shell and validate protected preview access."""

from __future__ import annotations

import argparse
import re
from urllib.parse import urlsplit

import requests

PUBLIC_APP = "https://nbatools.vercel.app"
AUTH_HEADERS = frozenset(
    {
        "authorization",
        "cookie",
        "x-vercel-protection-bypass",
        "x-vercel-set-bypass-cookie",
        "x-vercel-trusted-oidc-idp-token",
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Public origin or local development app")
    args = parser.parse_args()
    loopback = re.fullmatch(r"http://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?", args.origin)
    if args.origin != PUBLIC_APP and not loopback:
        raise PreviewVerificationError("Use the public NBA Tools origin or a loopback app")
    with requests.Session() as session:
        check_application_shell(_request(session, "GET", args.origin + "/"))
    print("Application shell passed.")


if __name__ == "__main__":
    main()
