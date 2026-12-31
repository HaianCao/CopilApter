# Changelog

All notable changes to CopilApter are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.1.0] - 2026-12-31

Requires Protoverta 0.6.1; the installer pins and verifies its wheel.

First version: start GitHub Copilot CLI with your own model provider.

### Added
- `copilot-ca` starts the official Copilot CLI with a saved provider and model. Setup finds the provider's API (Chat Completions, Responses or Anthropic Messages), address and authentication from the base URL and the key.
- The local Protoverta gateway retries temporary failures, leaves out what a provider refuses and explains final failures.
- Installers and uninstallers for Windows, Linux and macOS, and an update offer at start.
