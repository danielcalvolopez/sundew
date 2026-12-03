import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent

import functools
import http.server
import threading

import pytest

SITE = ROOT / "tests" / "fixtures" / "site"


@pytest.fixture(scope="session")
def site_url():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        """Static fixture site. Records the Host of every request; /bounce-off and /bounce-local redirect.
        "localhost:<port>" reaches this same server but counts as off-domain for a 127.0.0.1 target.
        /bounce-cookie sets sid=new on its 302 to /whoami, which shows the Cookie header it received.
        /bounce-204 and /bounce-download 302 to a 204 and to an attachment. A POST to /bounce-post 302s to
        /form.html; one to /post.html (or /post.html?c=1) 303s back to itself (plus #c). Every request's
        "METHOD path" is recorded too."""

        def log_message(self, *args):
            pass

        def do_GET(self):
            HOSTS.append(self.headers.get("Host", ""))
            REQUESTS.append(f"GET {self.path}")
            port = self.server.server_port
            redirects = {"/bounce-off": f"http://localhost:{port}/index.html", "/bounce-local": "/form.html",
                         "/bounce-twice": "/bounce-off", "/bounce-frag": "/form.html#top",
                         "/bounce-204": "/empty", "/bounce-download": "/file"}
            if self.path in redirects:
                self.send_response(302)
                self.send_header("Location", redirects[self.path])
                self.end_headers()
                return
            if self.path == "/bounce-cookie":
                self.send_response(302)
                self.send_header("Set-Cookie", "sid=new; Path=/")
                self.send_header("Location", "/whoami")
                self.end_headers()
                return
            if self.path == "/empty":
                self.send_response(204)
                self.end_headers()
                return
            if self.path == "/file":
                self.send_response(200)
                self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition", 'attachment; filename="export.csv"')
                self.send_header("Content-Length", "4")
                self.end_headers()
                self.wfile.write(b"a,b\n")
                return
            if self.path == "/whoami":
                body = f"<title>Whoami</title><p>cookie: {self.headers.get('Cookie', '')}</p>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            HOSTS.append(self.headers.get("Host", ""))
            REQUESTS.append(f"POST {self.path}")
            redirects = {"/bounce-post": (302, "/form.html"), "/post.html": (303, "/post.html"),
                         "/post.html?c=1": (303, "/post.html?c=1#c")}
            status, location = redirects.get(self.path, (404, None))
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

    handler = functools.partial(Quiet, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


HOSTS: list[str] = []
REQUESTS: list[str] = []


@pytest.fixture
def hosts():
    """Hosts requested from the fixture server during one test."""
    HOSTS.clear()
    return HOSTS


@pytest.fixture
def requests_seen():
    """"METHOD path" of every request to the fixture server during one test."""
    REQUESTS.clear()
    return REQUESTS


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()
