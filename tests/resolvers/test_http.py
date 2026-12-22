import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agentproof.resolvers.base import Verdict
from agentproof.resolvers.http import resolve_url


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/ok":
            body = b"hello agentproof"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/missing":
            body = b"not found"
            self.send_response(404)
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


@pytest.fixture
def closed_port_url():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    host, port = sock.getsockname()
    sock.close()
    return f"http://{host}:{port}"


def test_resolve_url_confirmed(base_url):
    result = resolve_url(f"{base_url}/ok", expected_status=200, contains="agentproof")
    assert result.verdict == Verdict.CONFIRMED
    assert result.evidence
    assert json.dumps(result.to_dict())


def test_resolve_url_contradicted_status(base_url):
    result = resolve_url(f"{base_url}/missing", expected_status=200)
    assert result.verdict == Verdict.CONTRADICTED


def test_resolve_url_contradicted_content(base_url):
    result = resolve_url(f"{base_url}/ok", contains="nope")
    assert result.verdict == Verdict.CONTRADICTED


def test_resolve_url_unresolvable_connection_refused(closed_port_url):
    result = resolve_url(closed_port_url, timeout=2.0)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_resolve_url_unresolvable_bad_scheme():
    result = resolve_url("ftp://example.invalid/file")
    assert result.verdict == Verdict.UNRESOLVABLE
