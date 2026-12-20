"""Serve built frontend with a real API reverse proxy for isolated browser acceptance."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "http://127.0.0.1:8765"


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/"):
            return self.proxy_api()
        local_path = Path(self.translate_path(self.path))
        return super().do_GET() if local_path.is_file() or local_path.is_dir() else self.serve_spa()

    def do_POST(self):
        return self.proxy_api()

    def do_PATCH(self):
        return self.proxy_api()

    def do_PUT(self):
        return self.proxy_api()

    def do_DELETE(self):
        return self.proxy_api()

    def do_OPTIONS(self):
        return self.proxy_api()

    def proxy_api(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        headers = {key: value for key, value in self.headers.items() if key.lower() not in {"host", "connection", "content-length"}}
        request = Request(API + self.path, data=body if body else None, headers=headers, method=self.command)
        try:
            with urlopen(request, timeout=60) as response:
                content = response.read()
                self.send_response(response.status)
                for key, value in response.headers.items():
                    if key.lower() not in {"transfer-encoding", "connection", "content-length", "date", "server"}:
                        self.send_header(key, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
        except HTTPError as error:
            content = error.read()
            self.send_response(error.code)
            self.send_header("Content-Type", error.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except URLError as error:
            content = str(error).encode()
            self.send_response(502)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    def serve_spa(self):
        self.path = "/index.html"
        return super().do_GET()

    def log_message(self, format, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", 5178), Handler).serve_forever()
