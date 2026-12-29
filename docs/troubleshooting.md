# Troubleshooting

| What you see | What to do |
|---|---|
| `copilot-ca` is not found after installing | Open a **new** terminal so the updated `PATH` is used. |
| "The provider rejected this API key" when saving | Paste the key again (without `Bearer `); check that it is active and has credit. |
| "it only accepts certain official CLIs" when saving, or "unauthorized client detected" when running | The provider refuses other programs, so Copilot CLI cannot use it. Choose another provider, or use [ClaudApter](https://github.com/HaianCao/ClaudApter) or [CodexApter](https://github.com/HaianCao/CodexApter) with it. |
| `503` saying that no channel or group is available | Your key's group cannot use this model at this provider. Choose a model listed for that group, or create a key in another group. |
| `403` asking you to accept terms or data sharing | Sign in on the provider's website and accept them there. The key is fine. |
| "The provider is not working right now" when saving | The provider is down or paused. Its own message follows; try again later. |
| "No model list" / the model list is empty | Type the exact model ID from the provider's website. |
| "No supported API was found at this address", "This provider has no … endpoint" or "answered with a web page" | Check the base URL in the provider's documentation (it usually ends in `/v1`) and set **API type** to *Automatic*. |
| Copilot CLI works for minutes without an answer | The provider has a temporary problem and the request is sent again by itself. Press **Esc** to stop waiting. `retry.log` shows each attempt ([Automatic retry](retries.md)). |
| An error that starts with "422 The provider …" | The request failed for good. The message gives the provider's own status and words, and what to do. |
| "A picture or file was left out" or "could not read a picture" | The model answered without the picture: it cannot read pictures, or the provider's picture service is down. Send it again later, or choose a model that reads pictures. |
| "Setup is no longer running" on the page | The terminal with setup was closed. Run `copilot-ca setup` again. |
| "This provider does not support: …" after a session | Nothing to do. The provider refused optional parts of the requests, so they were left out ([Automatic adaptation](connections.md#automatic-adaptation)). |
| "The provider did not complete … requests" after a session | The line below it says what to do. The full list is in `retry.log`. |
| "Protoverta component is missing or broken" | Run the installer command again; it repairs the installation and keeps your settings. |
| Behind a company proxy | Set `HTTPS_PROXY` (and `NO_PROXY` for local addresses); the local gateway is reached directly. |
| "GitHub Copilot CLI was not found on PATH", although Visual Studio Code has it | Visual Studio Code only adds a placeholder. Install the CLI: `npm install -g @github/copilot`. |
| "Copilot CLI … is too old" | Run `copilot update`. Older versions ignore your provider and use the GitHub account. |
| "No token count multiplier is known for Anthropic model" | Copilot CLI estimates the tokens of models it does not know. Nothing to do. |
| A provider needs custom headers or query parameters (for example Azure `api-version`) | Not supported yet; use an OpenAI- or Anthropic-compatible endpoint for that provider. |

Still stuck? Run `copilot-ca doctor -p PROVIDER -m MODEL` and [open an issue](https://github.com/HaianCao/CopilApter/issues) with its output (never include your key).
