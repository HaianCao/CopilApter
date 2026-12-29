# How CopilApter connects

You do not choose a connection. Enter the base URL and the API key, and setup does the rest:

- it finds out which API the provider has: Chat Completions, Responses or Anthropic Messages;
- it finds out how the provider wants to receive the key;
- it starts Copilot CLI with that API, the model and its limits.

Your API key stays on your computer and is sent only to your provider.

## Automatic adaptation

Providers support different parts of the same API. When one refuses a request, CopilApter sends it again without the optional parts and remembers for this session what the model does not accept. When a model is offered through another API of the provider, the request is converted for that one. After the session, one line in the terminal says what was left out.

## What cannot be fixed automatically

- A refused key, a used-up allowance or an overloaded model. The error message says what to do.
- A provider that only accepts requests from certain official programs.
- A model that is too weak for Copilot CLI. Try another one from the list.

How it works in detail: [Connection details](advanced.md#connection-details).
