"""Start Copilot CLI with a provider through the local gateway.

Copilot CLI speaks Chat Completions, Responses and Messages, so both sides of
the gateway use the API of the provider and nothing has to be translated.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

from .catalog import cached_model_limits
from .command import command_prefix, find_program, foreground_child
from .config import EFFORTS, Config, Provider, api_prefix, cache_path, config_path, retry_policy, secret_var
from .credentials import get_token
from .errors import CopilapterError
from .gateway_options import runtime_options, session_options, validate_gateway_limits
from .harness import MINIMUM_VERSION, describe, detect_version, too_old
from .key_file import checked_key
from .provider_url import bypass_loopback_proxy
from .retry_log import RetryLog, show_report

#: Pictures and PDFs travel inside every request; Anthropic accepts 32 MB as well.
MAX_REQUEST_BYTES = 32 * 1024 * 1024
#: Copilot CLI sends a request again after ten minutes of silence. Ending the retries
#: before that shows the reason and keeps two copies from being sent at once.
_LONGEST_WAIT = 540
#: Room for the answer when neither the user nor the provider names a limit.
_ANSWER_TOKENS = 32_000
#: Settings of another provider; a providers file would win over the variables.
_INHERITED_SETTINGS = ("COPILOT_MODEL", "COPILOT_PROVIDERS_CONFIG")
#: Folder of the placeholder that Visual Studio Code puts on PATH in place of the CLI.
_EDITOR_SHIM = "copilot-shim"
_MODES = {"run": [], "print": ["-p"], "continue": ["--continue"], "resume": ["--resume"]}


def token_limits(provider: Provider, reported: dict) -> dict[str, str]:
    """Copilot CLI's limits, from ``model_limits`` or else from the provider's model list.

    Copilot CLI assumes 128,000 tokens for a model it does not know.
    """
    manual = provider.model_limits
    context = manual.get("context_window") or reported.get("context_window_tokens")
    output = manual.get("max_output_tokens")
    if output and context and output >= context:  # Half leaves room for a conversation; none would be left otherwise.
        output = max(1, context // 2)
    longest = output or reported.get("max_output_tokens")
    env = {}
    if context and context > 1:
        room = output or min(longest or _ANSWER_TOKENS, context // 4)
        env["COPILOT_PROVIDER_MAX_PROMPT_TOKENS"] = str(max(1, context - room))
    if output is None and provider.protocol == "messages" and longest:
        # Only the Messages API requires a limit in each request.
        output = min(longest, context // 2) if context else longest
    if output:
        env["COPILOT_PROVIDER_MAX_OUTPUT_TOKENS"] = str(output)
    return env


def session_limits(config: Config, provider: Provider, model: str) -> dict[str, str]:
    try:
        reported = cached_model_limits(config, provider, model)
    except (OSError, RuntimeError, ValueError):
        reported = {}  # Never fail a launch over the optional catalog cache.
    return token_limits(provider, reported)


def _child_environment(provider: Provider, model: str, gateway_url: str, gateway_token: str) -> dict[str, str]:
    """Copilot CLI's environment: where it connects and with which key."""
    vision = os.environ.get("COPILOT_PROVIDER_VISION") or "true"
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("COPILOT_PROVIDER_") and name not in _INHERITED_SETTINGS
    }
    env.pop(secret_var(provider.id), None)
    messages = provider.protocol == "messages"
    env.update(
        COPILOT_PROVIDER_BASE_URL=gateway_url if messages else gateway_url + "/v1",
        COPILOT_PROVIDER_TYPE="anthropic" if messages else "openai",
        COPILOT_PROVIDER_BEARER_TOKEN=gateway_token,
        COPILOT_MODEL=model,
        # Whatever model a subagent asks for, the provider is sent this one.
        COPILOT_PROVIDER_WIRE_MODEL=model,
        # Copilot CLI drops pictures otherwise. The gateway leaves them out for a model that refuses them.
        COPILOT_PROVIDER_VISION=vision,
    )
    if not messages:
        env["COPILOT_PROVIDER_WIRE_API"] = "responses" if provider.protocol == "responses" else "completions"
    bypass_loopback_proxy(env)
    return env


def _find_program() -> str | None:
    found = find_program("copilot")
    if found is None or Path(found).parent.name.casefold() != _EDITOR_SHIM:
        return found
    for folder in os.get_exec_path():
        if Path(folder).name.casefold() != _EDITOR_SHIM:
            other = shutil.which("copilot", path=folder)
            if other and os.path.isabs(other):  # Windows also looks in the current folder.
                return other
    return None


def find_copilot() -> list[str]:
    executable = _find_program()
    if not executable:
        raise CopilapterError(
            "GitHub Copilot CLI was not found on PATH. Install it with: npm install -g @github/copilot"
        )
    try:
        return command_prefix(executable, "copilot", "@github/copilot")
    except ValueError as exc:
        raise CopilapterError(str(exc)) from None


def build_invocation(
    config: Config,
    provider: Provider,
    model: str,
    effort: str,
    extra: list[str],
    mode: str = "run",
    *,
    gateway_url: str,
    gateway_token: str,
) -> tuple[list[str], dict[str, str]]:
    """The command line and environment that start Copilot CLI with this provider."""
    if not model.strip():
        raise CopilapterError("Choose a model or enter its exact model ID.")
    if effort not in EFFORTS:
        raise CopilapterError("Invalid effort level.")
    if mode not in _MODES:
        raise CopilapterError("Unsupported launch mode.")
    prefix = find_copilot()
    version = detect_version(prefix)
    if version is not None and too_old(version):
        # It would ignore the provider and use the user's GitHub account instead.
        raise CopilapterError(
            f"Copilot CLI {describe(version)} is too old to use your own provider. "
            f"Update it to {describe(MINIMUM_VERSION)} or newer: copilot update"
        )
    env = _child_environment(provider, model, gateway_url, gateway_token)
    env.update(session_limits(config, provider, model))
    args = [*prefix, "--model", model]
    if effort != "default":
        args += ["--reasoning-effort", effort]
    if mode == "resume" and extra and not extra[0].startswith("-"):
        args.append("--resume=" + extra[0])  # Its value has to be in the same argument.
        extra = extra[1:]
    else:
        args += _MODES[mode]
    args += extra
    if any(not isinstance(arg, str) or "\0" in arg for arg in args):
        raise CopilapterError("CLI arguments must be strings without NUL characters.")
    return args, env


def provider_key(config: Config, provider: Provider) -> str:
    token = get_token(config, provider.id)
    if not token:
        raise CopilapterError(f"No API key is saved for {provider.display_name}. Run copilot-ca setup and paste it.")
    return checked_key(token)


def create_gateway(config: Config, provider: Provider):
    """The configuration of this session's gateway, and the function that runs it."""
    try:
        from protoverta.core import Protocol
        from protoverta.server import GatewayConfig, gateway_session
    except ImportError as exc:
        raise CopilapterError("A part of CopilApter is missing. Run its installer again.") from exc
    key = provider_key(config, provider)
    options: dict[str, Any] = {
        "client_profile": "copilot",
        "max_body_bytes": MAX_REQUEST_BYTES,
        "adapt_requests": True,
        "cli_notices": True,
        "retry_log": RetryLog(cache_path(config).parent / "retry.log"),
    }
    try:
        options.update(runtime_options(provider.gateway_runtime, "gateway", config.path or config_path()))
        options.update(validate_gateway_limits(provider.gateway_limits, "gateway"))
        policy = retry_policy(config)
        if policy.enabled and policy.max_retries:
            options["retry_policy"] = replace(policy, max_total_seconds=min(policy.max_total_seconds, _LONGEST_WAIT))
        gateway = GatewayConfig(
            Protocol(provider.protocol),
            api_prefix(provider),
            key,
            secrets.token_urlsafe(32),
            "x-api-key" if provider.auth_mode == "api_key" else "bearer",
            **options,
        )
    except (ImportError, OSError, TypeError, ValueError) as exc:
        raise CopilapterError(f"Cannot start the local gateway for {provider.display_name}: {exc}") from exc
    return gateway, gateway_session


def preflight(config: Config, provider: Provider, model: str, effort: str) -> None:
    """Report whatever would stop the launch while the setup page is still open."""
    create_gateway(config, provider)
    build_invocation(config, provider, model, effort, [], gateway_url="http://127.0.0.1:0", gateway_token="preflight")


def launch(config: Config, provider: Provider, model: str, effort: str, extra: list[str], mode: str = "run") -> int:
    gateway, gateway_session = create_gateway(config, provider)
    try:
        with (
            session_options(config.path or config_path(), provider) as observer,
            gateway_session(gateway, **observer) as origin,
        ):
            args, env = build_invocation(
                config, provider, model, effort, extra, mode, gateway_url=origin, gateway_token=gateway.inbound_token
            )
            with foreground_child():
                code = subprocess.run(args, env=env, check=False).returncode
    except OSError as exc:
        raise CopilapterError(f"Could not start Copilot CLI: {exc}") from exc
    show_report(gateway.retry_log)
    return code
