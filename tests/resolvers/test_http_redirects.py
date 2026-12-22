import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agentproof.resolvers.base import Verdict
from agentproof.resolvers.http import resolve_url


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/ok":
            body = b"hello agentproof"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, fmt, *args):
        pass


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    thread.join()


@pytest.fixture
def base_url(server):
    host, port = server.server_address
    return f"http://{host}:{port}"


def test_no_follow_redirect_confirmed(base_url):
    result = resolve_url(f"{base_url}/redirect", expected_status=302, follow_redirects=False)
    assert result.verdict == Verdict.CONFIRMED
    observed = result.evidence[0].observed
    assert observed["location"].endswith("/ok")


def test_follow_redirect_contradicted_on_redirect_status(base_url):
    result = resolve_url(f"{base_url}/redirect", expected_status=302)
    assert result.verdict == Verdict.CONTRADICTED
    observed = result.evidence[0].observed
    assert observed["redirected"] is True


def test_follow_redirect_confirmed_on_200(base_url):
    result = resolve_url(f"{base_url}/redirect", expected_status=200)
    assert result.verdict == Verdict.CONFIRMED
