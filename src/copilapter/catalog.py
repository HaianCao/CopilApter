"""Model lists: reading them from a provider and keeping them on disk."""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import urllib.error
import urllib.request
from dataclasses import replace
from http.client import HTTPException
from pathlib import Path

from .config import Config, Provider, api_prefix, cache_path
from .connection_probe import UNREACHABLE, UNREADABLE_MODEL_LIST, USER_AGENT, friendly_http_error, uncompressed
from .credentials import get_token
from .errors import CopilapterError
from .http_deadline import Deadline, DeadlineHTTPHandler, DeadlineHTTPSHandler, attach_deadline
from .key_file import checked_key
from .settings_store import SettingsGuard, atomic_bytes, user_path

_UNSET = object()


def _headers(config: Config, provider: Provider, *, token=_UNSET) -> dict[str, str]:
    if token is _UNSET:
        token = get_token(config, provider.id)
    if not token:
        raise CopilapterError(f"No API key is saved for {provider.display_name}. Run copilot-ca setup and paste it.")
    token = checked_key(token)
    headers = {"accept": "application/json", "User-Agent": USER_AGENT}
    if provider.protocol == "messages":
        headers["anthropic-version"] = "2023-06-01"
    headers["Authorization" if provider.auth_mode == "bearer" else "x-api-key"] = (
        f"Bearer {token}" if provider.auth_mode == "bearer" else token
    )
    return headers


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if fp is not None:
            fp.close()
        raise CopilapterError(
            "The provider redirected the request to another address, so your key was not sent. Check the base URL."
        )


_OPENER = urllib.request.build_opener(_NoRedirect(), DeadlineHTTPHandler(), DeadlineHTTPSHandler())


# Model lists are shallow. Python 3.14 parses very deep JSON without an error, so the depth is
# limited here.
MAX_JSON_DEPTH = 64


def _within_depth(value, limit=MAX_JSON_DEPTH):
    pending = [(value, 1)]
    while pending:
        item, depth = pending.pop()
        if isinstance(item, dict | list):
            if depth > limit:
                return False
            pending.extend((child, depth + 1) for child in (item.values() if isinstance(item, dict) else item))
    return True


def _decode_json(raw):
    try:
        value = json.loads(raw)
        if not _within_depth(value):
            raise ValueError("catalog JSON nesting is too deep")
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise ValueError("Invalid catalog JSON.") from None
    return value


def _open_catalog(provider: Provider, request, *, timeout):
    """Open a model-list request, turning provider errors into one actionable sentence."""
    try:
        return uncompressed(_OPENER.open(request, timeout=timeout))
    except urllib.error.HTTPError as exc:
        try:
            body = uncompressed(exc).read(4096) if exc.fp is not None else b""
        except (OSError, ValueError):
            body = b""
        exc.close()
        raise CopilapterError(f"{provider.display_name}: {friendly_http_error(exc.code, body)}") from None
    except (urllib.error.URLError, OSError, HTTPException):
        raise CopilapterError(f"{provider.display_name}: {UNREACHABLE}") from None


# Fields in which providers report token limits. Nothing is estimated: some providers report none.
# The first positive integer wins.
_CONTEXT_FIELDS = (
    "context_window_tokens",
    "context_window",
    "context_length",
    "max_input_tokens",
    "top_provider.context_length",
)
_OUTPUT_FIELDS = ("max_output_tokens", "max_completion_tokens", "top_provider.max_completion_tokens")
_GATEWAY_CONTEXT_FIELD, _GATEWAY_OUTPUT_FIELD = "context_length", "top_provider.max_completion_tokens"
_MAX_REPORTED_TOKENS = 2**31 - 1


def _reported_number(entry, paths):
    for path in paths:
        value = entry
        for key in path.split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if type(value) is int and 0 < value <= _MAX_REPORTED_TOKENS:
            return value
    return None


def reported_limits(entry) -> dict:
    """``context_window_tokens`` and ``max_output_tokens`` a model list reports, or ``None``."""
    return {
        "context_window_tokens": _reported_number(entry, _CONTEXT_FIELDS),
        "max_output_tokens": _reported_number(entry, _OUTPUT_FIELDS),
    }


def _present_limits(entry) -> dict:
    """Only the limits that were reported, so models without them keep their usual shape."""
    return {key: value for key, value in reported_limits(entry).items() if value is not None}


def _identity(config, provider, *, token=_UNSET):
    from .gateway_options import catalog_policy_fingerprint

    if token is _UNSET:
        token = get_token(config, provider.id)
    return {
        "base_url": provider.base_url,
        "protocol": provider.protocol,
        "auth_mode": provider.auth_mode,
        "credential_fingerprint": hashlib.sha256((token or "").encode()).hexdigest(),
        "catalog_policy_file": provider.gateway_runtime.get("catalog_policy_file", ""),
        "catalog_policy_fingerprint": catalog_policy_fingerprint(config.path, provider),
    }


class _CatalogDeadline(Deadline):
    """Own a catalog timeout while retaining caller cancellation/socket tracking."""

    def __init__(self, seconds, parent):
        self.parent = parent
        super().__init__(seconds)

    def remaining(self):
        remaining = super().remaining()
        return min(remaining, self.parent.remaining()) if self.parent is not None else remaining

    def bind(self, sock):
        super().bind(sock)
        if self.parent is not None:
            self.parent.bind(sock)


def _note_skipped(items):
    """Tell the user when the provider's catalog had entries that were left out."""
    skipped = getattr(items, "skipped", 0)
    if skipped:
        noun = "entry" if skipped == 1 else "entries"
        print(f"Note: skipped {skipped} invalid {noun} in the provider's model list.", file=sys.stderr)


def _gateway_models(config, provider, headers=None, budget=None, *, timeout=12):
    try:
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("Catalog timeout must be a finite positive number.")
        from protoverta.discovery import CatalogPolicy, fetch_catalog

        policy = CatalogPolicy(
            pagination="after_id" if provider.protocol == "messages" else "none",
            context_field=_GATEWAY_CONTEXT_FIELD,
            output_field=_GATEWAY_OUTPUT_FIELD,
            invalid_entries="skip",
        )
        policy_file = provider.gateway_runtime.get("catalog_policy_file")
        if policy_file:
            path = user_path(policy_file)
            if not path.is_absolute():
                path = (config.path.parent if config.path else Path.cwd()) / path
            policy = CatalogPolicy.load(path, provider.base_url)
        policy = replace(policy, timeout=min(timeout, policy.timeout))
        with _CatalogDeadline(policy.timeout, budget) as active_budget:
            active_budget.remaining()

            def upstream_open(request, *, timeout):
                attach_deadline(request, active_budget)
                return _open_catalog(provider, request, timeout=min(timeout, active_budget.remaining()))

            request_headers = _headers(config, provider) if headers is None else headers
            # Every model with a valid ID is listed; unusable details such as token limits are
            # dropped.
            items = fetch_catalog(api_prefix(provider), request_headers, policy, upstream_open=upstream_open)
            _note_skipped(items)
            return [item.as_dict() for item in items]
    except ImportError:
        raise CopilapterError(
            "Gateway discovery needs the Protoverta component. Run the installer command again to repair it."
        ) from None
    except (ValueError, OSError, TypeError):
        raise CopilapterError(f"{provider.display_name}: {UNREADABLE_MODEL_LIST}") from None


def _read_models(headers, read, error_type):
    """Read a model list as an ordinary request, then as an Anthropic one if that gives nothing.

    With ``anthropic-version`` some providers rename models, leave some out or
    list none at all. Anthropic's own API refuses requests without it.
    """
    if "anthropic-version" not in headers:
        return read(headers)
    try:
        models = read({name: value for name, value in headers.items() if name != "anthropic-version"})
        if any(models):
            return models
    except error_type as error:
        if UNREACHABLE in str(error):
            raise
    return read(headers)


def store_catalog(config, provider_id, entry):
    path = cache_path(config)
    try:
        with SettingsGuard(path).edit():
            try:
                existing = _decode_json(path.read_text(encoding="utf-8")) if path.exists() else {}
            except ValueError:
                # A damaged cache is replaced. I/O errors are handled below.
                existing = {}
            if not isinstance(existing, dict):
                existing = {}
            existing[provider_id] = entry
            atomic_bytes(path, json.dumps(existing, ensure_ascii=False).encode("utf-8"))
    except (OSError, ValueError):
        pass  # Catalog caching must never break a successful live discovery.


def fetch_models(
    config: Config, provider: Provider, *, timeout=12, cache_sink=None, budget=None, token=_UNSET
) -> list[dict[str, str]]:
    if token is _UNSET:
        token = get_token(config, provider.id)
    headers = _headers(config, provider, token=token)
    identity = _identity(config, provider, token=token)

    def read(headers):
        items = _gateway_models(config, provider, headers, budget, timeout=timeout)
        return [{"id": item["id"], "display_name": item["display_name"], **_present_limits(item)} for item in items]

    result = _read_models(headers, read, CopilapterError)
    entry = {"identity": identity, "saved_at": time.time(), "models": result}
    if cache_sink is not None:
        cache_sink(entry)
    else:
        store_catalog(config, provider.id, entry)
    return result


def cached_models(config: Config, provider: Provider) -> tuple[list[dict[str, str]], bool]:
    try:
        data = _decode_json(cache_path(config).read_text(encoding="utf-8"))
        entry = data.get(provider.id, {})
        if entry.get("identity") != _identity(config, provider) or not isinstance(entry.get("models"), list):
            return [], True
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or not item["id"]
            or not isinstance(item.get("display_name"), str)
            for item in entry["models"]
        ):
            return [], True
        saved_at, now = entry.get("saved_at"), time.time()
        # Comparing also rejects NaN, infinity and integers too large for a float.
        if type(saved_at) not in (int, float) or not 0 <= saved_at <= now:
            return entry["models"], True
        return entry["models"], now - saved_at > 86_400
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return [], True


def cached_model_limits(config, provider, model, *, token=_UNSET) -> dict:
    """Reported limits for ``model`` from this provider's catalog cache, or ``{}``."""
    try:
        with cache_path(config).open("rb") as source:
            raw = source.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            return {}
        entry = _decode_json(raw).get(provider.id, {})
        if not isinstance(entry, dict) or entry.get("identity") != _identity(config, provider, token=token):
            return {}
        models = entry.get("models", [])
        if not isinstance(models, list) or len(models) > 100000:
            return {}
        item = next((value for value in models if isinstance(value, dict) and value.get("id") == model), None)
        return reported_limits(item) if item else {}
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError, RecursionError):
        return {}
