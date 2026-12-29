"""Settings and API keys on disk."""

import os

import pytest

from copilapter.config import Config, Provider, api_prefix, load, save, secret_var, validate, validate_base_url
from copilapter.credentials import get_token, remove_token, store_token
from copilapter.errors import CopilapterError


def one(tmp_path, provider_id="demo", **settings):
    provider = Provider(provider_id, "Demo", "https://provider.test/v1", **settings)
    return Config({provider_id: provider}, path=tmp_path / "config.toml")


def test_everything_survives_saving_and_loading(tmp_path):
    config = one(
        tmp_path,
        auth_mode="api_key",
        default_model="model\x7fid",
        protocol="responses",
        gateway_limits={"timeout": 600},
        gateway_runtime={"retry_attempts": 2},
        model_limits={"context_window": 100_000},
    )
    config.providers["demo"].display_name = "Tên \x7f riêng"
    config.default_provider, config.default_model, config.default_effort = "demo", "m", "max"
    config.retry = {"max_retries": 3}
    save(config)
    # JSON leaves U+007F as it is, which TOML forbids.
    assert "\x7f" not in config.path.read_text(encoding="utf-8")
    assert load(config.path) == config


def test_the_key_is_kept_out_of_the_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("COPILOT_CA_ENV_FILE", raising=False)
    monkeypatch.setenv("DEMO_TOKEN", "stale-key")
    config = one(tmp_path)
    save(config)
    assert get_token(config, "demo") == "stale-key"
    store_token(config, "demo", "saved-key")
    assert get_token(config, "demo") == "saved-key"
    assert "saved-key" not in config.path.read_text(encoding="utf-8")
    monkeypatch.delenv("DEMO_TOKEN")
    remove_token(config, "demo")
    assert get_token(config, "demo") == ""


@pytest.mark.parametrize(
    ("provider_id", "name"),
    [
        ("agent-router", "AGENT_ROUTER_TOKEN"),
        ("9_router", "COPILOT_CA_PROVIDER_9_ROUTER_TOKEN"),
        # Copilot CLI and GitHub's own tools read these names.
        ("gh", "COPILOT_CA_PROVIDER_GH_TOKEN"),
        ("github", "COPILOT_CA_PROVIDER_GITHUB_TOKEN"),
        ("copilot-github", "COPILOT_CA_PROVIDER_COPILOT_GITHUB_TOKEN"),
        ("copilot_provider_bearer", "COPILOT_CA_PROVIDER_COPILOT_PROVIDER_BEARER_TOKEN"),
    ],
)
def test_the_name_of_a_key(tmp_path, monkeypatch, provider_id, name):
    monkeypatch.setenv("COPILOT_CA_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("GH_TOKEN", "github-account")
    monkeypatch.delenv(name, raising=False)
    config = one(tmp_path, provider_id)
    assert secret_var(provider_id) == name
    assert get_token(config, provider_id) == ""
    store_token(config, provider_id, "provider-key")
    assert f'{name}="provider-key"' in (tmp_path / ".env").read_text(encoding="utf-8")
    assert os.environ["GH_TOKEN"] == "github-account"


def test_two_providers_cannot_share_a_key_name(tmp_path):
    config = one(tmp_path, "agent-router")
    config.providers["agent_router"] = Provider("agent_router", "Two", "https://two.test/v1")
    with pytest.raises(CopilapterError, match="collide"):
        save(config)
    assert not config.path.exists()


@pytest.mark.parametrize(
    ("address", "protocol", "prefix"),
    [
        ("https://provider.test/api/v4/", "chat", "https://provider.test/api/v4"),
        ("https://provider.test/v1", "responses", "https://provider.test/v1"),
        ("https://provider.test", "messages", "https://provider.test/v1"),
        ("https://provider.test/anthropic/v1/", "messages", "https://provider.test/anthropic/v1"),
    ],
)
def test_the_address_of_an_api(address, protocol, prefix):
    assert api_prefix(Provider("demo", "Demo", address, protocol=protocol)) == prefix


@pytest.mark.parametrize(
    "value",
    [
        "http://provider.test",
        "https://provider.test/v1/messages",
        "https://provider.test/responses",
        "https://provider.test/chat/completions",
        "https://user:pass@provider.test",
        "https://provider.test?key=secret",
        "https://[invalid",
        "https://provider.test:bad",
        "https://:443",
    ],
)
def test_unusable_addresses(value):
    with pytest.raises(CopilapterError):
        validate_base_url(value)


@pytest.mark.parametrize(
    "change", [{"protocol": "gemini"}, {"auth_mode": "cookie"}, {"display_name": ""}, {"model_limits": {"other": 1}}]
)
def test_unusable_providers(tmp_path, change):
    with pytest.raises(CopilapterError):
        validate(one(tmp_path, **change) if "display_name" not in change else renamed(tmp_path, ""))


def renamed(tmp_path, name):
    config = one(tmp_path)
    config.providers["demo"].display_name = name
    return config


def test_the_example_is_valid():
    from pathlib import Path

    example = load(Path(__file__).resolve().parents[1] / "configs" / "providers.example.toml")
    assert example.default_provider == "example" and example.providers["example"].protocol == "chat"
