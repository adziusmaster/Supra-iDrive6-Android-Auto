#!/usr/bin/env python3
"""Serve a release folder to the head unit's fs-http driver (no flash drive needed).

fs-http (on the head unit) reads files in 1 MiB blocks with HTTP Range requests and
lists a folder from an index page with one <a href> per line. Python's built-in
http.server ignores Range, so this adds it.

    python3 tools/serve_release.py <folder> <laptop-ip-on-enet> [port]

Use port 8000: the head unit's OBD firewall (anchor filter_OBD) only lets TCP to
22, 23, 80, 8000, 6801, 6811, 851 and 3804 through on the ENET port. See updating.md.
"""
import http.server
import io
import os
import re
import sys


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    root, bind = sys.argv[1], sys.argv[2]
    port = int(sys.argv[3]) if len(sys.argv) > 3 else 8000

    class Handler(http.server.SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # keep-alive, as fs-http recommends

        def __init__(self, *a, **k):
            super().__init__(*a, directory=root, **k)

        def _reply(self, code, data, headers=()):
            self.send_response(code)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return io.BytesIO(data)

        def send_head(self):
            path = self.translate_path(self.path)
            if os.path.isdir(path):
                links = "".join(f'<li><a href="{n}">{n}</a></li>\n' for n in sorted(os.listdir(path)))
                body = f"<html><body><h1>Index of /</h1><ul>\n{links}</ul></body></html>\n".encode()
                return self._reply(200, body, [("Content-Type", "text/html")])
            if not os.path.isfile(path):
                self.send_error(404)
                return None
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
                if not m:
                    return self._reply(200, f.read(), [("Accept-Ranges", "bytes")])
                start = int(m.group(1) or 0)
                end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
                if start >= size:
                    return self._reply(416, b"", [("Content-Range", f"bytes */{size}")])
                f.seek(start)
                data = f.read(end - start + 1)
            return self._reply(206, data, [("Accept-Ranges", "bytes"),
                                           ("Content-Range", f"bytes {start}-{end}/{size}")])

    print(f"Serving {root} on http://{bind}:{port}/ (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer((bind, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
