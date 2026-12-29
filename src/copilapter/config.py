"""CopilApter's ``config.toml``: its data classes, checks, loading and saving."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

try:
    from protoverta.error_classes import RetryPolicy
except ImportError:  # A broken install must still open the setup page.
    RetryPolicy = None  # type: ignore[assignment,misc]

from .errors import CopilapterError
from .gateway_options import limits_toml, runtime_toml, validate_gateway_limits, validate_gateway_runtime
from .provider_url import normalize_base_url
from .settings_store import atomic_bytes, user_path
from .toml_text import toml_value

#: The APIs Copilot CLI speaks, in the order in which setup prefers them.
PROTOCOLS = {"chat": "Chat Completions", "responses": "Responses", "messages": "Anthropic Messages"}
EFFORTS = ("default", "low", "medium", "high", "xhigh", "max")
MODEL_LIMITS = ("context_window", "max_output_tokens")


@dataclass
class Provider:
    id: str
    display_name: str
    base_url: str
    auth_mode: str = "bearer"
    default_model: str = ""
    protocol: str = "chat"
    gateway_limits: dict = field(default_factory=dict)
    gateway_runtime: dict = field(default_factory=dict)
    model_limits: dict = field(default_factory=dict)


@dataclass
class Config:
    providers: dict[str, Provider] = field(default_factory=dict)
    default_provider: str = ""
    default_model: str = ""
    default_effort: str = "default"
    path: Path | None = None
    # The [retry] table as written; see retry_policy(). Empty means defaults.
    retry: dict = field(default_factory=dict)


def validate_model_limits(value) -> dict:
    if not isinstance(value, dict) or set(value) - set(MODEL_LIMITS):
        raise CopilapterError("model_limits accepts context_window and max_output_tokens only.")
    for number in value.values():
        if type(number) is not int or not 1 <= number <= 100_000_000:
            raise CopilapterError("Model limits must be positive whole token counts.")
    if "context_window" in value and value.get("max_output_tokens", 0) >= value["context_window"]:
        raise CopilapterError("Maximum output tokens must be smaller than the context window.")
    return dict(value)


def retry_policy(config: Config):
    """The session's error-class retry policy (Protoverta ``RetryPolicy``)."""
    if RetryPolicy is None:
        raise CopilapterError(
            "CopilApter's Protoverta component is missing or broken. Run the installer command again to repair it."
        )
    try:
        return RetryPolicy.from_mapping(config.retry)
    except ValueError as exc:
        raise CopilapterError(f"Invalid [retry] settings: {exc}") from None


def _xdg_home(variable: str, default: str) -> Path:
    """An XDG base directory (Linux/macOS); relative values are ignored as the spec requires."""
    value = os.environ.get(variable, "")
    return Path(value) if value and os.path.isabs(value) else Path.home() / default


def config_path() -> Path:
    override = os.environ.get("COPILOT_CA_CONFIG")
    if override:
        return user_path(override).resolve()
    appdata = os.environ.get("APPDATA")
    root = Path(appdata) if appdata else _xdg_home("XDG_CONFIG_HOME", ".config")
    return root / "copilapter" / "config.toml"


def cache_path(config: Config | None = None) -> Path:
    override = os.environ.get("COPILOT_CA_CACHE")
    if override:
        return user_path(override).resolve()
    if config and config.path and config.path != config_path():
        return config.path.with_name("models-cache.json")
    local = os.environ.get("LOCALAPPDATA")
    root = Path(local) if local else _xdg_home("XDG_CACHE_HOME", ".cache")
    return root / "copilapter" / "models.json"


def validate_provider_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise CopilapterError("Provider ID must contain lowercase letters, digits, _ or -.")
    return value


def secret_var(provider_id: str) -> str:
    """The variable that holds a provider's key, outside the names Copilot CLI and GitHub use."""
    name = re.sub(r"[^A-Za-z0-9]", "_", validate_provider_id(provider_id)).upper() + "_TOKEN"
    if name[0].isdigit() or name.startswith(("COPILOT_", "GITHUB_")) or name == "GH_TOKEN":
        return "COPILOT_CA_PROVIDER_" + name
    return name


def validate_base_url(value: str) -> str:
    _text(value, "base_url", required=True)
    try:
        return normalize_base_url(value)
    except ValueError as exc:
        raise CopilapterError(str(exc)) from None


def api_prefix(provider: Provider) -> str:
    """The address in front of ``/models`` and the API's own path."""
    base = validate_base_url(provider.base_url).rstrip("/")
    if provider.protocol == "messages" and not urlsplit(base).path.endswith("/v1"):
        return base + "/v1"  # Anthropic's own address is written without it.
    return base


def _text(value, field_name: str, *, required: bool = False) -> None:
    if not isinstance(value, str) or "\0" in value or (required and not value.strip()):
        raise CopilapterError(f"{field_name} must be {'non-empty ' if required else ''}text without NUL characters.")


def _validate_provider(provider_id: str, provider: Provider) -> None:
    validate_provider_id(provider_id)
    if not isinstance(provider, Provider):
        raise CopilapterError("Each configured provider must be a Provider object.")
    for name in ("id", "display_name", "base_url", "auth_mode", "default_model", "protocol"):
        _text(getattr(provider, name), "provider." + name, required=name != "default_model")
    if provider.id != provider_id:
        raise CopilapterError(f"Invalid provider: {provider_id}")
    if provider.protocol not in PROTOCOLS:
        raise CopilapterError(f"Invalid protocol for {provider_id}.")
    if provider.auth_mode not in {"bearer", "api_key"}:
        raise CopilapterError(f"Invalid auth mode for {provider_id}.")
    validate_base_url(provider.base_url)
    validate_gateway_limits(provider.gateway_limits, "gateway")
    validate_gateway_runtime(provider.gateway_runtime, "gateway")
    validate_model_limits(provider.model_limits)


def validate(config: Config) -> None:
    if not isinstance(config, Config) or not isinstance(config.providers, dict):
        raise CopilapterError("Configuration providers must be a mapping of provider IDs to providers.")
    for name in ("default_provider", "default_model", "default_effort"):
        _text(getattr(config, name), name)
    if config.default_effort not in EFFORTS:
        raise CopilapterError("Invalid effort level.")
    used: set[str] = set()
    for provider_id, provider in config.providers.items():
        _validate_provider(provider_id, provider)
        name = secret_var(provider_id)
        if name in used:
            raise CopilapterError(f"Provider IDs collide on the same secret name: {name}.")
        used.add(name)
    if config.default_provider and config.default_provider not in config.providers:
        raise CopilapterError("Default provider does not exist.")
    if not isinstance(config.retry, dict):
        raise CopilapterError("[retry] must be a TOML table.")
    if RetryPolicy is not None:  # Without the core, launching reports the repair step.
        retry_policy(config)


def _providers(items) -> dict[str, Provider]:
    if not isinstance(items, list):
        raise CopilapterError("providers must be an array of TOML tables ([[providers]]).")
    providers: dict[str, Provider] = {}
    for item in items:
        if not isinstance(item, dict):
            raise CopilapterError("Each providers entry must be a TOML table.")
        provider = Provider(**item)
        validate_provider_id(provider.id)
        if provider.id in providers:
            raise CopilapterError(f"Duplicate provider: {provider.id}")
        providers[provider.id] = provider
    return providers


def load(path: Path | None = None) -> Config:
    path = path or config_path()
    if not path.exists():
        return Config(path=path)
    try:
        # Editors on Windows may put a byte order mark in front.
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        if type(raw.get("schema_version", 1)) is not int or raw.get("schema_version", 1) != 1:
            raise CopilapterError("Unsupported config schema version.")
        defaults = raw.get("defaults", {})
        if not isinstance(defaults, dict):
            raise CopilapterError("defaults must be a TOML table.")
        config = Config(
            _providers(raw.get("providers", [])),
            defaults.get("provider", ""),
            defaults.get("model", ""),
            defaults.get("effort", "default"),
            path,
            raw.get("retry", {}),
        )
        validate(config)
        return config
    except UnicodeDecodeError as exc:
        raise CopilapterError(f"{path} is not UTF-8 text. Save it as UTF-8 in your editor.") from exc
    except (OSError, tomllib.TOMLDecodeError, TypeError, KeyError, ValueError) as exc:
        raise CopilapterError(f"Cannot read the settings in {path}: {exc}") from exc


def save(config: Config) -> None:
    validate(config)
    path = config.path or config_path()
    lines = [
        "schema_version = 1",
        "",
        "[defaults]",
        f"provider = {toml_value(config.default_provider, ensure_ascii=True)}",
        f"model = {toml_value(config.default_model, ensure_ascii=True)}",
        f"effort = {toml_value(config.default_effort, ensure_ascii=True)}",
    ]
    if config.retry:
        # Written as the user set it.
        lines += ["", "[retry]"] + [f"{key} = {toml_value(config.retry[key])}" for key in sorted(config.retry)]
    for provider in config.providers.values():
        lines += ["", "[[providers]]"]
        for name in ("id", "display_name", "base_url", "auth_mode", "default_model", "protocol"):
            lines.append(f"{name} = {toml_value(getattr(provider, name))}")
        if provider.gateway_limits:
            lines.append("gateway_limits = " + limits_toml(provider.gateway_limits))
        if provider.gateway_runtime:
            lines.append("gateway_runtime = " + runtime_toml(provider.gateway_runtime))
        if provider.model_limits:
            limits = ", ".join(f"{key} = {number}" for key, number in sorted(provider.model_limits.items()))
            lines.append("model_limits = { " + limits + " }")
    atomic_bytes(path, ("\n".join(lines) + "\n").encode("utf-8"))
    config.path = path
