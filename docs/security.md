# Privacy and security

- **Keys stay on your computer.** They are stored in a local `.env` file in plain text; protect it and never commit or share it. They are kept separate from your GitHub sign-in.
- **Local only.** The setup page listens on `127.0.0.1` with a one-time access token. The gateway also listens on `127.0.0.1` and stops when Copilot CLI exits.
- **Update check.** Starting the launcher in a terminal asks `github.com` for the newest release number. Nothing about you, your providers or your projects is sent. [Turn it off](install.md#updates).
- **No conversation storage.** Nothing adds credentials to requests or stores conversation content. `retry.log` keeps only request paths and provider error messages; diagnostics omit prompts and keys.
- **The key stays in the launcher.** Copilot CLI gets only a temporary local token.
- **Verified installs.** The installer verifies the SHA-256 of the pinned Protoverta release before installing it.
- **GitHub.** Copilot CLI may contact GitHub on its own. Set `COPILOT_OFFLINE=true` to prevent it.
- **Copilot CLI is not modified.** CopilApter passes its settings for one session only and does not edit Copilot CLI's own settings or saved sessions.

`doctor --allow-live` sends small real requests and may cost money.

Found a vulnerability? See [SECURITY.md](https://github.com/HaianCao/CopilApter/blob/main/SECURITY.md).
