"""Commands that contact the provider, from the arguments to what the user reads."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from copilapter import http_deadline
from copilapter.cli import main
from copilapter.config import Config, Provider, save

CHOICE = ["-p", "demo", "-m", "m"]


def echo(asked):
    """Repeat the question: the check looks for the word it sent."""
    message = {"role": "assistant", "content": json.dumps(asked["messages"])}
    return 200, {"id": "c", "model": "m", "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}


@pytest.fixture
def provider(tmp_path, monkeypatch):
    """A provider on this computer, and settings that use it."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            server.seen.append(self.path)
            self._send(200, {"data": [{"id": "model-a"}, {"id": "model-b"}]})

        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.seen.append(self.path)
            self._send(*server.answer(asked))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.seen, server.answer = [], echo
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("COPILOT_CA_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("COPILOT_CA_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("COPILOT_CA_CACHE", str(tmp_path / "cache.json"))
    monkeypatch.setenv("COPILOT_CA_NO_UPDATE_CHECK", "1")
    monkeypatch.setenv("DEMO_TOKEN", "synthetic")
    address = f"http://127.0.0.1:{server.server_port}/v1"
    # Waiting for a retry would only slow the test down.
    save(Config({"demo": Provider("demo", "Demo", address)}, "demo", "m", retry={"enabled": False}))
    yield server
    server.shutdown()
    server.server_close()


def test_models_are_listed(provider, capsys):
    assert main(["models", "-p", "demo"]) == 0
    assert [line.split("\t")[0] for line in capsys.readouterr().out.splitlines()] == ["model-a", "model-b"]


def test_doctor_sends_nothing_without_permission(provider, capsys):
    assert main(["doctor", *CHOICE]) == 0
    assert "--allow-live" in capsys.readouterr().out
    assert provider.seen == []


def test_doctor_tells_what_works(provider, capsys):
    assert main(["doctor", *CHOICE, "--allow-live"]) == 1  # This provider calls no tools.
    shown = capsys.readouterr().out
    assert "text: passed" in shown and "tools: passed" not in shown
    assert set(provider.seen) == {"/v1/chat/completions"}


def test_doctor_shows_a_rejected_key(provider, capsys):
    provider.answer = lambda _: (401, {"error": {"message": "bad key"}})
    assert main(["doctor", *CHOICE, "--allow-live"]) == 1
    assert "passed" not in capsys.readouterr().out


def test_the_next_address_of_a_provider_is_tried(provider, monkeypatch, capsys):
    """A name often has an IPv6 address first that nothing listens on."""
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        closed = unused.getsockname()

    def two_addresses(host, port, *_):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", target) for target in (closed, ("127.0.0.1", port))]

    monkeypatch.setattr(http_deadline.socket, "getaddrinfo", two_addresses)
    assert main(["models", "-p", "demo"]) == 0
    assert "model-a" in capsys.readouterr().out
