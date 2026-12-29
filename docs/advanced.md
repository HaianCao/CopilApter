# Advanced

## Copilot CLI's own options

Everything after `--` goes to Copilot CLI unchanged:

```bash
copilot-ca run -- --allow-tool "shell(git:*)"
copilot-ca run -- --additional-mcp-config @servers.json
```

Your own Copilot CLI settings, MCP servers, instructions and agents are used as usual.

## Diagnostics

Set [`diagnostics_dir`](config-file.md#gateway-runtime) to record per-session diagnostics. Diagnostics never include prompts or keys; reopen setup and open **Recorded sessions** to view the last report. For checks against the real provider, see [`doctor`](commands.md#checking-a-provider-doctor).

## Connection details

```text
Copilot CLI ──▶ Protoverta (127.0.0.1) ──▶ provider
```

Copilot CLI speaks Chat Completions, Responses and Anthropic Messages, so requests keep the API of your provider. The local [Protoverta](https://haiancao.github.io/Protoverta/) gateway between them retries failed requests, leaves out what the provider refuses, repairs broken answers and explains final failures. It starts and stops with the session. Copilot CLI gets only a temporary local token.

For the session, CopilApter sets Copilot CLI's `COPILOT_PROVIDER_*` variables and `COPILOT_MODEL`, and ignores your own values of them and of `COPILOT_PROVIDERS_CONFIG`. Nothing is changed outside the session.

### Model limits

Copilot CLI is given the prompt limit from the provider's model list when it reports one, and otherwise assumes 128,000 tokens. Values in [`model_limits`](config-file.md#example) always win.

### What adaptation leaves out

1. When a provider refuses a request as invalid, the request is sent again at once with only its essential parts: the conversation, the tools and their results.
2. If that works, the optional parts are tried again one at a time in later requests. Only what this model refuses stays out.
3. When the session ends, one line in the terminal says what was left out. Every step is in `retry.log`.

Pictures are left out only as a last resort, and a note in the conversation tells the model that a picture is missing. An output limit above the provider's maximum, or above the room left beside the conversation, is lowered to fit.

## GitHub features

Models come from your provider, so no GitHub account is needed for them. Features that run at GitHub, such as delegating work to the cloud agent, still need a sign-in. With `COPILOT_OFFLINE=true`, Copilot CLI does not contact GitHub at all.
