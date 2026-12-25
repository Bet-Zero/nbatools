"""Loopback-only R2 substitute. No credentials, proxying or raw directory access."""

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nbatools.artwork import BUCKET, MANIFEST, decode, public_index
from tools.artwork.storage import digest


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        origin = self.headers.get("Origin")
        if origin != self.server.origin:
            self.send_error(403)
            return
        try:
            state = decode((self.server.folder / MANIFEST).read_bytes())
            if self.path == "/api/artwork":

                def link(key):
                    return f"http://127.0.0.1:{self.server.server_port}/{BUCKET}/{key}"

                data = json.dumps(public_index(state, link)).encode()
                mime = "application/json"
            else:
                match = re.fullmatch(f"/{BUCKET}/v1/images/([a-f0-9]{{64}})\\.webp", self.path)
                if not match or not any(
                    row["display"] is True
                    and match[1] in (row["files"]["card"], row["files"]["thumb"])
                    for row in state["assets"].values()
                ):
                    self.send_error(404)
                    return
                data = (self.server.folder / self.path.split("/", 2)[2]).read_bytes()
                if digest(data) != match[1]:
                    self.send_error(500)
                    return
                mime = "image/webp"
        except (ValueError, OSError, KeyError):
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Cache-Control",
            "no-store" if mime == "application/json" else "private, max-age=3600, immutable",
        )
        self.end_headers()
        self.wfile.write(data)


def server(folder, origin, port=0):
    if not re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d{1,5}", origin):
        raise ValueError("Expected a loopback frontend origin")
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.origin = origin
    httpd.folder = folder
    return httpd


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, default=Path("../.artwork/nbatools"))
    parser.add_argument("--origin", default="http://localhost:5173")
    args = parser.parse_args()
    with server(args.local, args.origin, 5190) as s:
        s.serve_forever()
