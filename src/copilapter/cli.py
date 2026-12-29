"""The ``copilot-ca`` command."""

from __future__ import annotations

import argparse
import sys

from .catalog import fetch_models
from .config import EFFORTS, Config, cache_path, load
from .errors import CopilapterError
from .launcher import launch, provider_key
from .updates import App, offer_update


def _provider(config: Config, provider_id: str):
    provider = config.providers.get(provider_id)
    if not provider:
        raise CopilapterError("Choose a configured provider with -p, or run copilot-ca setup.")
    return provider


_UPDATES = App("CopilApter", "copilot-ca", "COPILOT_CA_NO_UPDATE_CHECK", "-SkipCopilotInstall")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="copilot-ca", description="CopilApter — configure providers and launch GitHub Copilot CLI"
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("setup", help="Open the local configuration page")
    for name in ("run", "print", "resume", "continue"):
        cmd = sub.add_parser(name)
        cmd.add_argument("-p", "--provider")
        cmd.add_argument("-m", "--model")
        cmd.add_argument("-e", "--effort", choices=EFFORTS)
        cmd.add_argument("args", nargs=argparse.REMAINDER, help="Copilot CLI arguments after --")
    sub.add_parser("providers", help="List configured providers")
    models = sub.add_parser("models", help="List provider models")
    models.add_argument("-p", "--provider", required=True)
    doctor = sub.add_parser("doctor", help="Check a provider and model")
    doctor.add_argument("-p", "--provider", required=True)
    doctor.add_argument("-m", "--model", required=True)
    doctor.add_argument(
        "--allow-live", action="store_true", help="Send a few short test requests, which may cost money"
    )
    sub.add_parser("validate", help="Validate CopilApter configuration")
    return parser


def _doctor(config: Config, args: argparse.Namespace) -> int:
    provider = _provider(config, args.provider)
    provider_key(config, provider)
    if not args.allow_live:
        print("The settings are valid. Add --allow-live to send test requests, which may cost money.")
        return 0
    from .route_doctor import check_provider

    checks = check_provider(config, provider, args.model)
    for item in checks:
        print(f"{item['case']}: {item['outcome']} ({item['requests']} requests, {item['duration_ms']} ms)")
    return 0 if all(item["passed"] for item in checks) else 1


def _run(config: Config, args: argparse.Namespace) -> int:
    """Start Copilot CLI with the chosen or default provider and model."""
    mode = args.command or "run"
    provider_id = getattr(args, "provider", None) or config.default_provider
    provider = _provider(config, provider_id)
    # The default model belongs to the default provider only; another
    # provider would be asked for a model it does not serve.
    default_model = config.default_model if provider.id == config.default_provider else ""
    model = getattr(args, "model", None) or default_model or provider.default_model
    if not model:
        raise CopilapterError(f"No model selected for {provider.display_name}. Add -m MODEL or run copilot-ca setup.")
    effort = getattr(args, "effort", None) or config.default_effort
    extra = getattr(args, "args", [])
    if extra and extra[0] == "--":
        extra = extra[1:]
    return launch(config, provider, model, effort, extra, mode)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command != "validate":
            code = offer_update(
                _UPDATES,
                cache_path().parent,
                sys.argv[1:] if argv is None else argv,
                ask=args.command in {None, "setup", "run", "resume", "continue"},
            )
            if code is not None:
                return code
        config = load()
        first_run = args.command in (None, "run") and not config.providers and not getattr(args, "provider", None)
        if args.command == "setup" or first_run:
            from .web import serve

            if first_run:
                print(
                    "No provider is set up yet. Opening CopilApter setup: add your endpoint and API key there.",
                    file=sys.stderr,
                )
            return serve(config)
        if args.command == "validate":
            print("Configuration is valid.")
            return 0
        if args.command == "providers":
            for provider in config.providers.values():
                print(f"{provider.id}\t{provider.display_name}\t{provider.base_url}")
            return 0
        if args.command == "models":
            for item in fetch_models(config, _provider(config, args.provider)):
                print(f"{item['id']}\t{item['display_name']}")
            return 0
        if args.command == "doctor":
            return _doctor(config, args)
        return _run(config, args)
    except (CopilapterError, OSError) as exc:
        print(f"copilot-ca: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
