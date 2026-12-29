"""API keys, kept in a ``.env`` file next to ``config.toml``."""

from __future__ import annotations

import os
from pathlib import Path

from .config import Config, config_path, secret_var
from .key_file import checked_key, delete_keys, read_keys, save_key
from .settings_store import user_path


def env_path(config: Config | None = None) -> Path:
    override = os.environ.get("COPILOT_CA_ENV_FILE")
    if override:
        return user_path(override).resolve()
    return (config.path if config and config.path else config_path()).with_name(".env")


def get_token(config: Config, provider_id: str) -> str:
    name = secret_var(provider_id)
    return read_keys(env_path(config)).get(name) or os.environ.get(name, "")


def store_token(config: Config, provider_id: str, token: str) -> None:
    save_key(env_path(config), secret_var(provider_id), checked_key(token))


def remove_token(config: Config, provider_id: str) -> None:
    delete_keys(env_path(config), {secret_var(provider_id)})
