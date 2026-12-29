"""Settings the page does not show survive an edit."""

import json
import queue
import re
import threading
from unittest.mock import patch
from urllib.request import Request, urlopen

import pytest

from copilapter.config import Config, Provider, load
from copilapter.web import _APP, serve


@pytest.fixture
def save(tmp_path):
    """Start setup with one provider and return a function that posts an edit."""
    provider = Provider("demo", "Demo", "https://one.test/v1", protocol="messages")
    provider.auth_mode = "api_key"
    provider.gateway_runtime = {"retry_attempts": 2}
    provider.gateway_limits = {"timeout": 60}
    config = Config(providers={"demo": provider}, path=tmp_path / "config.toml")
    opened = queue.Queue()
    with patch("copilapter.web.webbrowser.open", side_effect=opened.put):
        thread = threading.Thread(target=serve, args=(config,), daemon=True)
        thread.start()
        url = opened.get(timeout=5)
    page = urlopen(url, timeout=5).read().decode()
    token = re.search(r"const SESSION_TOKEN = '([^']+)'", page)[1]

    def post(**changes):
        body = {"id": "demo", "display_name": "Demo", "base_url": "https://one.test/v1", **changes}
        request = Request(
            url.split("?")[0] + "api/provider",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", _APP["header"]: token},
        )
        with urlopen(request, timeout=5):
            return load(config.path).providers["demo"]

    return post


def test_an_edit_keeps_hidden_settings(save):
    saved = save(display_name="Renamed", protocol="messages", model_limits={"context_window": 9000})
    assert (saved.display_name, saved.auth_mode) == ("Renamed", "api_key")
    assert saved.gateway_runtime == {"retry_attempts": 2} and saved.gateway_limits == {"timeout": 60}
    assert saved.model_limits == {"context_window": 9000}


@pytest.mark.parametrize("protocol", ["chat", "responses", "messages"])
def test_every_api_change_can_be_saved(save, protocol):
    saved = save(protocol=protocol)
    assert saved.protocol == protocol
    assert saved.gateway_runtime == {"retry_attempts": 2}
