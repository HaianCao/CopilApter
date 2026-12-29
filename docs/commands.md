# Commands

`copilot-ca` works from any folder after installation. `-p` takes a **provider ID** (see `copilot-ca providers`), `-m` an exact **model ID**.

| Command | What it does |
|---|---|
| `copilot-ca` | Start Copilot CLI with the saved provider, model and effort. Opens setup the first time. |
| `copilot-ca setup` | Open the setup page. |
| `copilot-ca run [-p ID] [-m MODEL] [-e EFFORT] [-- ARGS]` | Start Copilot CLI with another provider/model for this run. |
| `copilot-ca print [-p ID] [-m MODEL] -- "PROMPT"` | Non-interactive run (`copilot -p`). |
| `copilot-ca resume [-p ID] [-m MODEL] -- SESSION_ID` | Resume a Copilot CLI session. |
| `copilot-ca continue [-p ID] [-m MODEL]` | Continue the most recent session. |
| `copilot-ca providers` | List saved providers. |
| `copilot-ca models -p ID` | List the provider's models. |
| `copilot-ca validate` | Check the configuration file. |
| `copilot-ca doctor -p ID -m MODEL` | Check a provider and model; see below. |

`-e/--effort` accepts `default`, `low`, `medium`, `high`, `xhigh`, `max`. Everything after `--` is passed to Copilot CLI unchanged, for example:

```bash
copilot-ca print -p openrouter -m MODEL_ID -- "Explain this repository"
```

The session uses one model, and so do its subagents. To use another one, leave the session and run `copilot-ca continue -m MODEL`.

:::{note}
At the end of a session Copilot CLI prints `copilot --resume=…`. Use `copilot-ca resume -- SESSION_ID` instead, or the session continues without your provider.
:::

## Checking a provider: `doctor`

```bash
copilot-ca doctor -p PROVIDER -m MODEL
```

Without `--allow-live`, `doctor` checks your configuration and makes no provider requests. With it, it sends up to eight small real requests, which **may cost money**:

```bash
copilot-ca doctor -p PROVIDER -m MODEL --allow-live
```

It checks plain and streamed answers, tool calls, tool results and the conversation history, and prints one line for each.

Run `copilot-ca --help` or `copilot-ca COMMAND --help` for the full list of options.
