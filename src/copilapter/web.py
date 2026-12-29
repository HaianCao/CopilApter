"""The settings page: its data, saving changes, and the local server behind it."""

from __future__ import annotations

import copy
import secrets
import threading
import webbrowser
from dataclasses import replace
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .catalog import _identity, cached_models, fetch_models, store_catalog
from .config import (
    EFFORTS,
    PROTOCOLS,
    Config,
    Provider,
    api_prefix,
    config_path,
    save,
    validate,
    validate_base_url,
    validate_model_limits,
    validate_provider_id,
)
from .connection_probe import check_connection, find_api
from .credentials import env_path, get_token, remove_token, store_token
from .errors import CopilapterError
from .gateway_options import diagnostic_report, validate_gateway_limits, validate_gateway_runtime
from .http_deadline import Deadline
from .launcher import launch, preflight
from .settings_store import SettingsGuard, atomic_bytes
from .web_http import SettingsHandler, SetupHTTPServer, render_page

#: How the shared page differs between the launchers.
_APP: dict[str, object] = {
    "command": "copilot-ca",
    "header": "X-Copilapter-Token",
    "themeKey": "copilapter-theme",
    "native": list(PROTOCOLS),
    "efforts": list(EFFORTS),
    "effortDefault": "default",
    "effortKey": "effort",
    "choiceKey": "effort",
}
_HTML = render_page(Path(__file__).with_name("web_template.html"), "CopilApter", "Copilot CLI", _APP)


def public_config(config: Config) -> dict[str, Any]:
    return {
        "providers": [
            {
                "id": p.id,
                "display_name": p.display_name,
                "base_url": p.base_url,
                "auth_mode": p.auth_mode,
                "default_model": p.default_model,
                "protocol": p.protocol,
                "gateway_limits": p.gateway_limits,
                "gateway_runtime": p.gateway_runtime,
                "model_limits": p.model_limits,
                "has_key": bool(get_token(config, p.id)),
            }
            for p in config.providers.values()
        ],
        "defaults": {
            "provider": config.default_provider,
            "model": config.default_model,
            "effort": config.default_effort,
        },
    }


def persist_provider_change(config: Config, updated: Config, provider_id: str, token: str | None) -> None:
    """Persist a provider edit and its secret, restoring the secret if config saving fails."""
    validate(updated)
    target = env_path(config)
    previous = target.read_bytes() if token is not None and target.exists() else None
    try:
        if token is not None:
            if token:
                store_token(config, provider_id, token)
            else:
                remove_token(config, provider_id)
        save(updated)
    except Exception as exc:
        if token is not None:
            try:
                if previous is None:
                    target.unlink(missing_ok=True)
                else:
                    atomic_bytes(target, previous)
            except OSError:
                raise CopilapterError(
                    "Saving settings and restoring the API key failed. Check local storage permissions."
                ) from exc
        raise
    config.providers = updated.providers
    config.default_provider = updated.default_provider
    config.default_model = updated.default_model
    config.default_effort = updated.default_effort
    config.path = updated.path


def probe_urls(base_url: str, protocol: str) -> tuple[str, str]:
    """Model-list and endpoint URLs exactly as the launcher and gateway use them."""
    prefix = api_prefix(Provider("probe", "probe", base_url, protocol=protocol))
    path = {"chat": "/chat/completions", "messages": "/messages", "responses": "/responses"}[protocol]
    return prefix + "/models", prefix + path


def _entered_or_saved_key(config: Config, body: dict) -> str:
    token = str(body.get("api_key") or "")
    if not token:
        try:
            token = get_token(config, validate_provider_id(str(body.get("id", "")).strip()))
        except CopilapterError:
            token = ""
    return token


def _notes(result) -> list[str]:
    if result.official_client_only:
        note = (
            "This provider answered that it only accepts certain official CLIs, so it may refuse Copilot CLI as well."
        )
        return [note + " The settings were saved; enter the model ID yourself to try it."]
    return list(result.notes)


def _detect_api(config: Config, body: dict, token: str, probe) -> tuple[dict, list[str]]:
    """Resolve ``protocol: auto``: find the provider's API, address and key header."""
    first = next(iter(PROTOCOLS))
    if not token:
        return {**body, "protocol": first, "auth_mode": "bearer"}, [
            f"Without an API key the provider API cannot be found, so {PROTOCOLS[first]} was assumed."
        ]
    try:
        base_url, protocol, result = find_api(str(body.get("base_url", "")), token, PROTOCOLS, probe_urls, probe)
    except CopilapterError:
        return {**body, "protocol": first, "auth_mode": "bearer"}, []  # Saving reports the invalid URL.
    if result.key_rejected:
        raise CopilapterError(result.notes[-1])
    body = {**body, "base_url": base_url, "protocol": protocol or first}
    if body.get("auth_mode") in (None, "", "auto"):
        body["auth_mode"] = result.auth_mode or "bearer"
    notes = _notes(result)
    if protocol is not None:
        notes.insert(0, f"Found the {PROTOCOLS[protocol]} API at {base_url}.")
    return body, notes


def detect_connection(config: Config, body: dict, probe=check_connection) -> tuple[dict, list[str]]:
    """Resolve automatic settings before saving a provider.

    Uses the pasted key, or the saved one when editing. Never generates text.
    A key both auth styles reject is an error; anything else is saved with notes.
    """
    protocol = str(body.get("protocol", "chat"))
    if protocol != "auto" and body.get("auth_mode") != "auto":
        return body, []
    token = _entered_or_saved_key(config, body)
    if protocol == "auto":
        return _detect_api(config, body, token, probe)
    body = {**body, "auth_mode": "bearer"}
    if not token or protocol not in PROTOCOLS:
        return body, []
    try:
        models_url, endpoint_url = probe_urls(str(body.get("base_url", "")), protocol)
    except CopilapterError:
        return body, []  # Saving reports the invalid URL.
    result = probe(models_url, endpoint_url, token, protocol_label=PROTOCOLS[protocol])
    if result.key_rejected:
        raise CopilapterError(result.notes[-1])
    return {**body, "auth_mode": result.auth_mode or "bearer"}, _notes(result)


def save_provider(config: Config, body: dict) -> None:
    """Add or change the provider the page's form describes."""
    provider_id = validate_provider_id(str(body.get("id", "")).strip())
    display_name = str(body.get("display_name", "")).strip()
    if not display_name:
        raise CopilapterError("Display name is required.")
    old = config.providers.get(provider_id) or Provider(provider_id, display_name, "")

    def value(name: str) -> Any:
        return body.get(name, getattr(old, name))

    provider = Provider(
        provider_id,
        display_name,
        validate_base_url(str(body.get("base_url", ""))),
        str(value("auth_mode")),
        str(body.get("default_model", "")).strip() or old.default_model,
        str(value("protocol")),
        validate_gateway_limits(value("gateway_limits"), "gateway"),
        validate_gateway_runtime(value("gateway_runtime"), "gateway"),
        validate_model_limits(value("model_limits")),
    )
    updated = copy.deepcopy(config)
    updated.providers[provider_id] = provider
    persist_provider_change(config, updated, provider_id, str(body["api_key"]) if body.get("api_key") else None)


def _configured(config: Config, provider_id: str) -> Provider:
    provider = config.providers.get(provider_id)
    if not provider:
        raise CopilapterError("Choose a configured provider.")
    return provider


def _choice(config: Config, body: dict) -> tuple[Provider, str, str]:
    """The provider, model and effort chosen on the page."""
    provider = _configured(config, str(body.get("provider", "")))
    return provider, str(body.get("model", "")).strip(), str(body.get("effort", "default"))


def save_default(config: Config, body: dict) -> None:
    provider, model, effort = _choice(config, body)
    if not model or effort not in EFFORTS:
        raise CopilapterError("Choose a model and valid effort level.")
    updated = copy.deepcopy(config)
    updated.default_provider, updated.default_model, updated.default_effort = provider.id, model, effort
    # Also used by `-p` when another provider is the default.
    updated.providers[provider.id].default_model = model
    persist_provider_change(config, updated, provider.id, None)


def remove_provider(config: Config, provider_id: str) -> None:
    updated = copy.deepcopy(config)
    del updated.providers[provider_id]
    if updated.default_provider == provider_id:
        updated.default_provider = updated.default_model = ""
    persist_provider_change(config, updated, provider_id, "")


def serve(config: Config) -> int:
    """Run the page until it is closed or starts Copilot CLI; returns the exit code."""
    session_token = secrets.token_urlsafe(32)
    requested_run: tuple[Provider, str, str] | None = None
    state_lock = threading.RLock()
    guard = SettingsGuard(config.path or config_path())
    refreshes = set()

    class Handler(SettingsHandler):
        page = _HTML
        brand = "CopilApter"
        token = session_token
        token_header = str(_APP["header"])

        def _get(self, path: str, query: dict[str, str]) -> None:
            wanted = query.get("provider", "")
            try:
                if path == "/api/config":
                    with state_lock:
                        self._json(public_config(config))
                elif path == "/api/diagnostics":
                    self._json(diagnostic_report(config.path or config_path(), _configured(config, wanted)))
                elif path == "/api/models":
                    models, stale = cached_models(config, _configured(config, wanted))
                    self._json({"models": models, "stale": stale})
                else:
                    self._error("Not found", HTTPStatus.NOT_FOUND)
            except (CopilapterError, OSError) as exc:
                self._error(exc)

        def do_POST(self) -> None:
            if not self._authorized():
                self._error("Unauthorized", HTTPStatus.FORBIDDEN)
                return
            path = urlsplit(self.path).path
            notes: list[str] = []
            try:
                self.connection.settimeout(15)
                body = self._body()
                if path == "/api/models/refresh":
                    self._refresh(body)
                    return
                if path == "/api/provider":
                    # Network checks run before taking the settings lock.
                    body, notes = detect_connection(config, body)
                with state_lock, guard.edit():
                    self._post(path, body, notes)
            except TimeoutError:
                self._error("Setup request timed out.", HTTPStatus.REQUEST_TIMEOUT)
            except CopilapterError as exc:
                self._error(exc)
            except (OSError, ValueError):
                self._error(
                    "Could not save settings. Reopen setup if settings changed elsewhere; "
                    "check local storage permissions."
                )

        def _refresh(self, body):
            with state_lock, guard.edit():
                snapshot = copy.deepcopy(config)
                provider = snapshot.providers.get(str(body.get("provider", "")))
                if provider is None:
                    raise CopilapterError("Choose a configured provider.")
                credential = get_token(snapshot, provider.id)
                identity = _identity(snapshot, provider, token=credential)
                budget = Deadline(12)
                refreshes.add(budget)
            entries: list[Any] = []
            try:
                with budget:
                    models = fetch_models(
                        snapshot, provider, cache_sink=entries.append, budget=budget, token=credential
                    )
                with state_lock, guard.edit():
                    current = config.providers.get(provider.id)
                    if (
                        requested_run is not None
                        or current is None
                        # Choosing a default model does not affect the model list.
                        or replace(current, default_model=provider.default_model) != provider
                        or _identity(config, current) != identity
                        or (entries and entries[0]["identity"] != identity)
                    ):
                        raise CopilapterError("Provider settings changed during refresh. Refresh models again.")
                    if entries:
                        store_catalog(config, provider.id, entries[0])
                self._json({"models": models})
            finally:
                with state_lock:
                    refreshes.discard(budget)

        def _post(self, path: str, body: dict, notes: list[str]) -> None:
            nonlocal requested_run
            try:
                if path == "/api/provider":
                    save_provider(config, body)
                    self._json({**public_config(config), "notes": notes})
                elif path == "/api/default":
                    save_default(config, body)
                    self._json(public_config(config))
                elif path == "/api/run":
                    choice = _choice(config, body)
                    preflight(config, *choice)
                    requested_run = choice
                    self._json({"ready": True})
                    threading.Thread(target=server.shutdown, daemon=True).start()
                else:
                    self._error("Not found", HTTPStatus.NOT_FOUND)
            except TimeoutError:
                raise  # do_POST answers it with 408.
            except (CopilapterError, OSError) as exc:
                self._error(exc)

        def do_DELETE(self) -> None:
            if not self._authorized():
                self._error("Unauthorized", HTTPStatus.FORBIDDEN)
                return
            try:
                with state_lock, guard.edit():
                    self._delete(parse_qs(urlsplit(self.path).query).get("provider", [""])[0])
            except (OSError, ValueError):
                self._error("Could not remove provider. Reopen setup if settings changed elsewhere.")

        def _delete(self, provider_id: str) -> None:
            if provider_id not in config.providers:
                self._error("Unknown provider", HTTPStatus.NOT_FOUND)
                return
            try:
                remove_provider(config, provider_id)
                self._json(public_config(config))
            except (CopilapterError, OSError) as exc:
                self._error(exc)

    server = SetupHTTPServer(("127.0.0.1", 0), Handler)
    Handler.port = server.server_port
    url = f"http://127.0.0.1:{server.server_port}/?token={session_token}"
    print("CopilApter setup is open in your browser. Press Ctrl+C to stop it.")
    print(f"If no page opened, use this address on this computer: {url}", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        with state_lock:
            pending = tuple(refreshes)
        for budget in pending:
            budget.cancel()
        server.server_close()
    if requested_run:
        return launch(config, *requested_run, [])
    return 0
