"""Statistical search endpoint."""

from nbatools.http.vercel_http import SearchHandler


class handler(SearchHandler):
    endpoint = "/structured-query"
