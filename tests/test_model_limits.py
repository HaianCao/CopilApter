"""Token limits: what a provider reports, what the user sets, and what Copilot CLI is given."""

import pytest

from copilapter.catalog import reported_limits
from copilapter.config import Config, Provider, load, save, validate_model_limits
from copilapter.errors import CopilapterError
from copilapter.launcher import token_limits

PROMPT, OUTPUT = "COPILOT_PROVIDER_MAX_PROMPT_TOKENS", "COPILOT_PROVIDER_MAX_OUTPUT_TOKENS"


def test_model_limits_round_trip(tmp_path):
    limits = {"context_window": 128000, "max_output_tokens": 32000}
    provider = Provider("demo", "Demo", "https://example.test/v1", model_limits=limits)
    config = Config({"demo": provider}, path=tmp_path / "config.toml")
    save(config)
    assert load(config.path).providers["demo"].model_limits == limits


@pytest.mark.parametrize(
    "value",
    [
        {"context_window": 0},
        {"context_window": True},
        {"context_window": "128000"},
        {"other": 1},
        {"context_window": 1000, "max_output_tokens": 1000},
    ],
)
def test_invalid_model_limits_are_rejected(value):
    with pytest.raises(CopilapterError):
        validate_model_limits(value)


def test_reported_limits_read_provider_fields_and_ignore_invalid_values():
    openrouter = {
        "id": "m",
        "context_length": 1_000_000,
        "top_provider": {"context_length": 1_000_000, "max_completion_tokens": 65536},
    }
    assert reported_limits(openrouter) == {"context_window_tokens": 1_000_000, "max_output_tokens": 65536}
    assert reported_limits({"id": "m", "context_length": 1_048_576}) == {
        "context_window_tokens": 1_048_576,
        "max_output_tokens": None,
    }
    assert reported_limits({"id": "m"}) == {"context_window_tokens": None, "max_output_tokens": None}
    assert reported_limits({"context_length": "128000", "max_output_tokens": True}) == {
        "context_window_tokens": None,
        "max_output_tokens": None,
    }
    assert reported_limits({"context_window_tokens": 200000, "max_output_tokens": 8192}) == {
        "context_window_tokens": 200000,
        "max_output_tokens": 8192,
    }


@pytest.mark.parametrize(
    ("protocol", "manual", "reported", "expected"),
    [
        ("chat", {}, {}, {}),
        ("chat", {}, {"context_window_tokens": 200_000}, {PROMPT: "168000"}),
        ("chat", {}, {"context_window_tokens": 200_000, "max_output_tokens": 8_000}, {PROMPT: "192000"}),
        # An output limit as large as the window must not leave the prompt without room.
        ("chat", {}, {"context_window_tokens": 40_000, "max_output_tokens": 40_000}, {PROMPT: "30000"}),
        (
            "chat",
            {"context_window": 100_000, "max_output_tokens": 20_000},
            {"context_window_tokens": 1_000_000, "max_output_tokens": 50_000},
            {PROMPT: "80000", OUTPUT: "20000"},
        ),
        ("messages", {}, {"max_output_tokens": 8_000}, {OUTPUT: "8000"}),
        (
            "messages",
            {},
            {"context_window_tokens": 40_000, "max_output_tokens": 40_000},
            {PROMPT: "30000", OUTPUT: "20000"},
        ),
        ("chat", {"max_output_tokens": 500}, {}, {OUTPUT: "500"}),
        ("chat", {"context_window": 1}, {}, {}),
    ],
)
def test_limits_given_to_copilot(protocol, manual, reported, expected):
    provider = Provider("demo", "Demo", "https://example.test/v1", protocol=protocol, model_limits=manual)
    assert token_limits(provider, reported) == expected
