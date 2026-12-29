"""Cache identity describes the credential actually sent, even during edits."""

from types import SimpleNamespace

from protoverta import discovery

from copilapter import catalog
from copilapter.config import Config, Provider
from copilapter.credentials import store_token


def test_cache_entry_identity_uses_the_original_request_credential(tmp_path, monkeypatch):
    monkeypatch.setenv("COPILOT_CA_ENV_FILE", str(tmp_path / ".env"))
    provider = Provider("fixture", "Fixture", "https://example.test/v1")
    config = Config({"fixture": provider}, path=tmp_path / "config.toml")
    store_token(config, "fixture", "synthetic-original")
    expected = catalog._identity(config, provider)
    captured, entries = [], []

    def request(base, headers, policy, **options):
        captured.append(headers.get("Authorization"))
        store_token(config, "fixture", "synthetic-replacement")
        return [SimpleNamespace(as_dict=lambda: {"id": "m", "display_name": "M"})]

    monkeypatch.setattr(discovery, "fetch_catalog", request)
    catalog.fetch_models(config, provider, cache_sink=entries.append)
    assert captured == ["Bearer synthetic-original"]
    assert entries[0]["identity"] == expected
    assert entries[0]["identity"] != catalog._identity(config, provider)
