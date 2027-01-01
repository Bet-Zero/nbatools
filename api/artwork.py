"""Optional same-origin GET /api/artwork. No query, URL or object input."""

from http.server import BaseHTTPRequestHandler

from nbatools.artwork import delivery


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            data = delivery()
        except Exception:
            # Never include SDK errors, links or credentials in responses or logs.
            data = b""
        self.send_response(200 if data else 503)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "private, max-age=240" if data else "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
