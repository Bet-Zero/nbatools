"""Reserved search endpoint."""

from nbatools.http.vercel_http import DisabledSearchHandler


class handler(DisabledSearchHandler):
    endpoint = "/structured-query"
