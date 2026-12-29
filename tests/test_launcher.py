"""The command line and environment with which Copilot CLI is started."""

import os
import types
from contextlib import contextmanager

import pytest

from copilapter import launcher
from copilapter.config import Config, Provider
from copilapter.credentials import store_token
from copilapter.errors import CopilapterError
from copilapter.launcher import build_invocation, create_gateway, launch, preflight, token_limits

LOCAL = {"gateway_url": "http://127.0.0.1:8765", "gateway_token": "local"}


@pytest.fixture(autouse=True)
def copilot(monkeypatch, tmp_path):
    """Copilot CLI is on PATH, and nothing of the user's own settings is read."""
    for name in list(os.environ):
        if name.startswith("COPILOT_"):
            monkeypatch.delenv(name)
    monkeypatch.delenv("DEMO_TOKEN", raising=False)
    monkeypatch.setenv("COPILOT_CA_CACHE", str(tmp_path / "cache" / "models.json"))
    monkeypatch.setattr(launcher, "find_program", lambda _: "copilot.exe")
    monkeypatch.setattr(launcher, "detect_version", lambda _: (1, 0, 129))


def session(tmp_path, **settings):
    provider = Provider("demo", "Demo", "https://provider.test/v1", **settings)
    config = Config({"demo": provider}, path=tmp_path / "config.toml")
    store_token(config, "demo", "provider-key")
    return config, provider


@pytest.mark.parametrize(
    ("protocol", "address", "kind", "wire_api"),
    [
        ("chat", "http://127.0.0.1:8765/v1", "openai", "completions"),
        ("responses", "http://127.0.0.1:8765/v1", "openai", "responses"),
        ("messages", "http://127.0.0.1:8765", "anthropic", None),
    ],
)
def test_copilot_uses_the_api_of_the_provider(tmp_path, protocol, address, kind, wire_api):
    config, provider = session(tmp_path, protocol=protocol)
    args, env = build_invocation(config, provider, "vendor/model", "default", [], **LOCAL)
    assert args == ["copilot.exe", "--model", "vendor/model"]
    assert env["COPILOT_PROVIDER_BASE_URL"] == address
    assert env["COPILOT_PROVIDER_TYPE"] == kind
    assert env.get("COPILOT_PROVIDER_WIRE_API") == wire_api
    assert env["COPILOT_MODEL"] == env["COPILOT_PROVIDER_WIRE_MODEL"] == "vendor/model"


def test_only_the_local_token_reaches_copilot(tmp_path, monkeypatch):
    config, provider = session(tmp_path)
    monkeypatch.setenv("DEMO_TOKEN", "provider-key")
    args, env = build_invocation(config, provider, "m", "default", [], **LOCAL)
    assert env["COPILOT_PROVIDER_BEARER_TOKEN"] == "local"
    assert "provider-key" not in " ".join([*args, *env.values()])


def test_settings_for_another_provider_are_not_inherited(tmp_path, monkeypatch):
    config, provider = session(tmp_path, protocol="messages")
    for name in ("API_KEY", "API_KEY_COMMAND", "HEADERS", "WIRE_API", "MODEL_ID", "MAX_PROMPT_TOKENS"):
        monkeypatch.setenv("COPILOT_PROVIDER_" + name, "other")
    monkeypatch.setenv("COPILOT_PROVIDERS_CONFIG", "other.json")
    monkeypatch.setenv("COPILOT_HOME", "kept")
    monkeypatch.setenv("COPILOT_PROVIDER_VISION", "false")
    before = dict(os.environ)
    _, env = build_invocation(config, provider, "m", "default", [], **LOCAL)
    assert "other" not in env.values() and "other.json" not in env.values()
    assert env["COPILOT_HOME"] == "kept"
    assert env["COPILOT_PROVIDER_VISION"] == "false"
    assert dict(os.environ) == before


def test_pictures_are_sent_unless_the_user_turned_them_off(tmp_path):
    config, provider = session(tmp_path)
    assert build_invocation(config, provider, "m", "default", [], **LOCAL)[1]["COPILOT_PROVIDER_VISION"] == "true"


def test_the_gateway_is_reached_past_a_proxy(tmp_path, monkeypatch):
    config, provider = session(tmp_path)
    monkeypatch.setenv("NO_PROXY", "internal.test")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.test:8080")
    _, env = build_invocation(config, provider, "m", "default", [], **LOCAL)
    assert {"internal.test", "127.0.0.1", "localhost"} <= set(env["NO_PROXY"].split(","))
    assert env["HTTPS_PROXY"] == "http://proxy.test:8080"


@pytest.mark.parametrize(
    ("mode", "extra", "expected"),
    [
        ("print", ["hello"], ["-p", "hello"]),
        ("continue", [], ["--continue"]),
        ("resume", [], ["--resume"]),
        ("resume", ["id", "--allow-all-tools"], ["--resume=id", "--allow-all-tools"]),
        ("resume", ["--allow-all-tools"], ["--resume", "--allow-all-tools"]),
        ("run", ["-i", "hello"], ["-i", "hello"]),
    ],
)
def test_modes_and_further_arguments(tmp_path, mode, extra, expected):
    config, provider = session(tmp_path)
    args, _ = build_invocation(config, provider, "m", "high", extra, mode, **LOCAL)
    assert args == ["copilot.exe", "--model", "m", "--reasoning-effort", "high", *expected]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"model": " "}, "Choose a model"),
        ({"effort": "extreme"}, "effort"),
        ({"mode": "other"}, "mode"),
        ({"extra": ["a\0b"]}, "NUL"),
    ],
)
def test_unusable_choices_are_refused(tmp_path, change, message):
    config, provider = session(tmp_path)
    choice = {"model": "m", "effort": "default", "extra": [], **change}
    with pytest.raises(CopilapterError, match=message):
        build_invocation(config, provider, **choice, **LOCAL)


def test_a_release_that_ignores_the_provider_is_refused(tmp_path, monkeypatch):
    config, provider = session(tmp_path)
    monkeypatch.setattr(launcher, "detect_version", lambda _: (0, 0, 400))
    with pytest.raises(CopilapterError, match=r"0\.0\.400 is too old.*copilot update"):
        build_invocation(config, provider, "m", "default", [], **LOCAL)
    monkeypatch.setattr(launcher, "detect_version", lambda _: None)
    assert build_invocation(config, provider, "m", "default", [], **LOCAL)


def test_a_missing_cli_is_explained(tmp_path, monkeypatch):
    config, provider = session(tmp_path)
    monkeypatch.setattr(launcher, "find_program", lambda _: None)
    with pytest.raises(CopilapterError, match="npm install -g @github/copilot"):
        build_invocation(config, provider, "m", "default", [], **LOCAL)


@pytest.mark.parametrize("installed", [True, False])
def test_the_placeholder_of_visual_studio_code_is_passed_over(tmp_path, monkeypatch, installed):
    name = "copilot.exe" if os.name == "nt" else "copilot"
    folders = [tmp_path / "copilot-shim", tmp_path / "bin"]
    for folder in folders if installed else folders[:1]:
        folder.mkdir()
        (folder / name).write_bytes(b"")
        (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, folders)))
    monkeypatch.setattr(launcher, "find_program", lambda _: str(folders[0] / name))
    if installed:
        assert [os.path.normcase(part) for part in launcher.find_copilot()] == [os.path.normcase(folders[1] / name)]
    else:
        with pytest.raises(CopilapterError, match="not found on PATH"):
            launcher.find_copilot()


@pytest.mark.parametrize("protocol", ["chat", "responses", "messages"])
@pytest.mark.parametrize("address", ["https://provider.test/api", "https://provider.test/api/v1/"])
def test_the_gateway_adapts_requests_and_explains_failures(tmp_path, protocol, address):
    config, provider = session(tmp_path, protocol=protocol, auth_mode="api_key")
    provider.base_url = address
    gateway, _ = create_gateway(config, provider)
    expected = address.rstrip("/")
    if protocol == "messages" and not expected.endswith("/v1"):
        expected += "/v1"
    assert gateway.upstream_base_url == expected and gateway.upstream_protocol == protocol
    assert gateway.client_profile == "copilot" and gateway.adapt_requests and gateway.cli_notices
    assert gateway.retry_policy.enabled and gateway.auth_style == "x-api-key"
    assert gateway.inbound_token != "provider-key"


def test_retries_can_be_turned_off(tmp_path):
    config, provider = session(tmp_path)
    config.retry = {"enabled": False}
    assert create_gateway(config, provider)[0].retry_policy is None


def test_preflight_reports_a_missing_key(tmp_path):
    config, provider = session(tmp_path)
    preflight(config, provider, "m", "default")
    (tmp_path / ".env").unlink()
    with pytest.raises(CopilapterError, match="No API key"):
        preflight(config, provider, "m", "default")


def test_the_gateway_closes_with_copilot(tmp_path, monkeypatch):
    config, provider = session(tmp_path)
    events = []

    @contextmanager
    def gateway_session(gateway, **_):
        events.append("open")
        try:
            yield "http://127.0.0.1:8765"
        finally:
            events.append("closed")

    def run(args, env, check):
        events.append(env["COPILOT_PROVIDER_BASE_URL"])
        return types.SimpleNamespace(returncode=3)

    gateway = create_gateway(config, provider)[0]
    monkeypatch.setattr(launcher, "create_gateway", lambda *_: (gateway, gateway_session))
    monkeypatch.setattr(launcher.subprocess, "run", run)
    assert launch(config, provider, "m", "default", []) == 3
    assert events == ["open", "http://127.0.0.1:8765/v1", "closed"]


def test_a_cli_that_cannot_start_is_reported(tmp_path, monkeypatch):
    config, provider = session(tmp_path)

    def run(*_, **__):
        raise PermissionError("blocked by policy")

    monkeypatch.setattr(launcher.subprocess, "run", run)
    with pytest.raises(CopilapterError, match="blocked by policy"):
        launch(config, provider, "m", "default", [])


def test_an_answer_limit_above_the_context_leaves_room_for_the_conversation(tmp_path):
    _, provider = session(tmp_path)
    provider.model_limits = {"max_output_tokens": 200_000}
    env = token_limits(provider, {"context_window_tokens": 100_000})
    assert env["COPILOT_PROVIDER_MAX_PROMPT_TOKENS"] == env["COPILOT_PROVIDER_MAX_OUTPUT_TOKENS"] == "50000"
