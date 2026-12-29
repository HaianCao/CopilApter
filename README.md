<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/CopilApter_black.png">
    <img src="assets/CopilApter_white.png" width="224" alt="CopilApter logo">
  </picture>
  <p><strong>Use GitHub Copilot CLI with the model provider you choose.</strong></p>
  <p>Paste a base URL and an API key, pick a model, and run. CopilApter never modifies the official GitHub Copilot CLI.</p>
  <p>
    <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-1a7f5a?style=flat-square"></a>
    <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white">
    <img alt="Windows, Linux and macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-0078d4?style=flat-square">
    <a href="https://github.com/HaianCao/CopilApter/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/HaianCao/CopilApter/ci.yml?branch=main&style=flat-square&label=tests"></a>
    <a href="https://haiancao.github.io/CopilApter/"><img alt="Documentation" src="https://img.shields.io/badge/docs-online-1a7f5a?style=flat-square"></a>
  </p>
  <p><a href="https://haiancao.github.io/CopilApter/"><strong>Documentation</strong></a> &middot; <a href="https://haiancao.github.io/CopilApter/quickstart.html">Quick start</a> &middot; <a href="https://haiancao.github.io/CopilApter/setup-page.html">Setup page</a> &middot; <a href="https://haiancao.github.io/CopilApter/troubleshooting.html">Troubleshooting</a></p>
</div>

---

GitHub Copilot CLI can use your own model provider. CopilApter sets it up for you: it finds out which API the provider has (Chat Completions, Responses or Anthropic Messages), starts the official CLI with it, and lets the local [Protoverta](https://github.com/HaianCao/Protoverta) gateway retry, adapt and explain requests that fail. Keys stay on your computer. A GitHub account is not needed for the models of your provider.

## Install

**Windows** (PowerShell):

```powershell
& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/HaianCao/CopilApter/main/scripts/install.ps1")))
```

**Linux / macOS**:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CopilApter/main/scripts/install.sh | bash
```

Requires Python 3.11+ (Windows can install it for you). The official GitHub Copilot CLI is installed if missing. No administrator rights or `sudo`.

## Update

`copilot-ca` tells you at start when a new version is out and asks whether to update. You can also run the **same install command again**. Your providers and API keys are kept, and the new version is checked before it replaces the current one, so a failed update leaves `copilot-ca` working.

## Uninstall

**Windows** (PowerShell):

```powershell
& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/HaianCao/CopilApter/main/scripts/uninstall.ps1")))
```

**Linux / macOS**:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CopilApter/main/scripts/uninstall.sh | bash
```

This removes CopilApter and its `PATH` entries, not the official GitHub Copilot CLI. Your settings and keys are kept unless you choose to delete them (Windows asks; on Linux/macOS add `-s -- --delete-data` after `bash`). Options: [Installation](https://haiancao.github.io/CopilApter/install.html).

## Use

1. Open a **new** terminal and run `copilot-ca`. The setup page opens in your browser.
2. Paste your provider's base URL and API key, and select **Save provider**. Base URLs of OpenAI, Anthropic, Google Gemini, DeepSeek, OpenRouter, NVIDIA NIM, Groq and others: [Providers](https://haiancao.github.io/CopilApter/providers.html).
3. Pick a model and select **Run Copilot CLI**.

<p align="center"><img src="docs/images/setup-page.png" width="640" alt="CopilApter setup page"></p>

Next time, `copilot-ca` starts with your saved provider and model:

```bash
copilot-ca                                # launch with saved defaults
copilot-ca setup                          # change provider or model
copilot-ca run -p PROVIDER -m MODEL_ID    # another provider/model for one run
copilot-ca print -p PROVIDER -m MODEL_ID -- "Explain this repository"
copilot-ca providers
copilot-ca models -p PROVIDER
```

## Documentation

| | |
|---|---|
| [Setup page](https://haiancao.github.io/CopilApter/setup-page.html) | Every field, model and effort |
| [Providers](https://haiancao.github.io/CopilApter/providers.html) | Base URLs of well-known providers, choosing a model |
| [Commands](https://haiancao.github.io/CopilApter/commands.html) | All `copilot-ca` commands and `doctor` checks |
| [How it connects](https://haiancao.github.io/CopilApter/connections.html) | What setup does for you, what is adapted automatically |
| [Automatic retry](https://haiancao.github.io/CopilApter/retries.html) | What is retried and how to change it |
| [Configuration file](https://haiancao.github.io/CopilApter/config-file.html) | `config.toml`, API keys, environment variables |
| [Troubleshooting](https://haiancao.github.io/CopilApter/troubleshooting.html) | Common errors and fixes |
| [Privacy and security](https://haiancao.github.io/CopilApter/security.html) | Where keys live and what runs locally |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup and checks, and [SECURITY.md](SECURITY.md) to report a security issue.

## License

CopilApter is licensed under the [MIT License](LICENSE).
