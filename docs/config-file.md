# Configuration file

The setup page writes everything for you. Edit the file by hand only for options the page does not show, such as [`[retry]`](retries.md).

| File | Windows | Linux / macOS |
|---|---|---|
| Settings | `%APPDATA%\copilapter\config.toml` | `~/.config/copilapter/config.toml` |
| API keys | `.env` next to `config.toml` | `.env` next to `config.toml` |

Check the file after editing:

```bash
copilot-ca validate
```

## Example

```toml
schema_version = 1

[defaults]
provider = "openrouter"
model = "MODEL_ID"
effort = "default"

[retry]
max_retries = 5

[[providers]]
id = "openrouter"
display_name = "OpenRouter"
base_url = "https://openrouter.ai/api/v1"
protocol = "chat"              # chat, responses or messages
auth_mode = "bearer"           # or "api_key" (x-api-key header)
```

Common provider keys:

| Key | Meaning |
|---|---|
| `base_url` | Provider API address. |
| `protocol` | `chat`, `responses` or `messages`. |
| `auth_mode` | `bearer` or `api_key` (`x-api-key` header). Setup's *Automatic* choice is saved as one of these. |
| `model_limits` | Limits of the model, when the provider reports none or wrong ones: `{ context_window = 131072, max_output_tokens = 16384 }`. |

## Advanced provider settings

Most people never need these. The setup page does not show them, but keeps them when you edit a provider.

### Gateway limits

`gateway_limits = { timeout = 600 }`

| Key | Limit | Default |
|---|---|---|
| `timeout` | Socket I/O timeout (seconds) | 300 |
| `total_timeout` | Total request deadline (seconds) | 3600 |
| `progress_timeout` | No-content-progress timeout (seconds) | 300 |
| `max_concurrent_requests` | Concurrent requests | 16 |
| `max_stream_bytes` | Total stream bytes | 33554432 (32 MiB) |
| `max_stream_items` | Stream items | 1024 |
| `max_tool_argument_bytes` | Tool argument bytes | 8388608 (8 MiB) |

### Gateway runtime

`gateway_runtime = { retry_attempts = 2 }`

| Key | Meaning |
|---|---|
| `retry_attempts` | HTTP attempts, 1 to 4 (1 disables). Retries only explicit temporary rejections before a response. Separate from [automatic retry](retries.md). |
| `retry_max_wait` | Longest single wait, in seconds. |
| `shared_admission_db` | Absolute path of a database shared by every session on the same account. |
| `shared_requests`, `shared_window`, `shared_concurrency` | Requests per window (in seconds) and concurrent requests across those sessions. |
| `context_preflight` | `"estimate"` or `"reject_estimate"`: check the request size against the context window before sending. |
| `token_count_mode` | `"estimate"` or `"native"`: how the token count endpoint answers. |
| `prompt_caching` | `"ephemeral"`, for providers certified for it. |
| `openrouter_provider` | Pin one OpenRouter upstream; disables OpenRouter's fallback. |
| `diagnostics_dir` | Folder for per-session [diagnostics](advanced.md#diagnostics), without prompts or keys. |
| `provider_profiles_file` | A Protoverta provider profile file with recorded provider behaviour. |
| `catalog_policy_file` | Which model-list metadata to trust. |
| `require_verified_routes`, `require_current_evidence`, `evidence_max_age_days` | Only allow routes with recorded [`doctor`](commands.md#checking-a-provider-doctor) evidence, of the current version, no older than this. |

## API keys

Keys are saved as `PROVIDER_ID_TOKEN=...` in the `.env` file, in plain text. Protect it and never commit or share it. A key in the file wins over an environment variable with the same name; the environment variable is used only when the file has no value. Names that Copilot CLI or GitHub use themselves, such as `GITHUB_TOKEN`, get the prefix `COPILOT_CA_PROVIDER_`. Provider IDs must give distinct variable names (`a-b` and `a_b` both become `A_B_TOKEN`).

## Environment variables

| Variable | Effect |
|---|---|
| `COPILOT_CA_CONFIG` | Path of `config.toml`. |
| `COPILOT_CA_CACHE` | Path of the model cache file. |
| `COPILOT_CA_ENV_FILE` | Path of the `.env` key file. |
| `COPILOT_CA_NO_UPDATE_CHECK` | `1` turns off the [update check](install.md#updates). |
| `COPILOT_PROVIDER_VISION` | `false` keeps pictures from being sent. |
| `COPILOT_OFFLINE` | `true` keeps Copilot CLI from contacting GitHub. |
| `HTTPS_PROXY`, `NO_PROXY` | Reach providers through a proxy. |
