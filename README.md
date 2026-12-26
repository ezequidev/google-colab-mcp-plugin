# Google Colab

Connect your coding agent to Google Colab's remote Model Context Protocol (MCP)
server (`https://colaboratory.googleapis.com/mcp`) to inspect eligible
CPU/GPU/TPU hardware, manage runtimes and Jupyter kernel sessions, execute
Python code with resumable `executionId` support, and transfer files over the
runtime HTTP proxy.

See the official
[MCP Reference: colaboratory.googleapis.com](https://developers.google.com/colab/api/reference/mcp)
for full service details.

## Included Components

### Remote MCP Server (`google-colab_colab`)

Configured in [`mcp_config.json`](./mcp_config.json) over Streamable HTTP with
`authProviderType: "google_credentials"` and `timeoutSeconds: 600` (matching
Colab's 600-second `execute_code` window).

| Tool | Purpose |
| --- | --- |
| `get_subscription` | Returns Colab tier (`free`, `Pro`, `Pro+`). |
| `list_runtime_specs` | Lists runtime specs (`variant`, `accelerator`, `shape`) and eligibility. |
| `list_runtimes` | Lists active runtimes with specs and `connectionInfo`. |
| `get_runtime` | Fetches a runtime and refreshes its `connectionInfo` proxy token. |
| `create_runtime` | Provisions an eligible runtime (idempotent with UUID4 `requestId`). |
| `delete_runtime` | Permanently deletes a runtime, its files, and its sessions. |
| `list_sessions` | Lists open Jupyter kernel sessions on a runtime (including user notebooks). |
| `create_session` | Opens (or returns) a kernel session for isolated state. |
| `delete_session` | Closes a session and aborts any running execution (files persist). |
| `execute_code` | Runs Python in a kernel; returns text output (1 MiB cap per field). |

### Agent Rule ([`rules/AGENTS.md`](./rules/AGENTS.md))

Always-on guardrails enforcing runtime reuse, session isolation, mutually
exclusive `execute_code` targets, resumable UUID4 `executionId` handling, HTTP
file transfers instead of base64 in tool calls, safe deletion boundaries, and
auth/quota troubleshooting guidance.

### Skills

- **`colab-workflows`** ([`skills/colab-workflows/SKILL.md`](./skills/colab-workflows/SKILL.md)):
  End-to-end workflows for runtime provisioning, stateful/parallel execution,
  and cleanup. Includes:
  - [`references/tools.md`](./skills/colab-workflows/references/tools.md) — full
    tool input/output schema and HTTP proxy reference.
  - [`scripts/colab_files.py`](./skills/colab-workflows/scripts/colab_files.py) —
    zero-dependency Python helper for `mkdir`, chunked `upload`, and `download`
    over `X-Colab-Runtime-Proxy-Token`.
- **`colab-setup`** ([`skills/colab-setup/SKILL.md`](./skills/colab-setup/SKILL.md)):
  Setup and diagnostics workflow for enabling the API, minting credentials with
  the required scope, and troubleshooting `401`/`403` errors. Includes:
  - [`scripts/verify_endpoint.py`](./skills/colab-setup/scripts/verify_endpoint.py) —
    zero-dependency endpoint reachability (`tools/list`) and safe ADC metadata
    check.

## Prerequisites & Authentication

Calling tools on `https://colaboratory.googleapis.com/mcp` requires:

1. **A Google Cloud project with the Colab API enabled:**

   ```bash
   gcloud services enable colaboratory.googleapis.com --project=YOUR_PROJECT_ID
   ```

   Ensure your account has `roles/serviceusage.serviceUsageConsumer` on that
   project.

2. **Application Default Credentials (ADC) with the `colaboratory` scope:**

   > **Important:** A plain `gcloud auth application-default login` does **not**
   > include `https://www.googleapis.com/auth/colaboratory`, and Colab MCP tool
   > calls will be rejected without it.

   ```bash
   gcloud auth application-default login \
     --scopes=openid,https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/colaboratory

   gcloud auth application-default set-quota-project YOUR_PROJECT_ID
   ```

### Alternative Authentication Options

- **Explicit quota project header:** If you hit a `403` quota-project error when
  using ADC, add `"headers": { "X-Goog-User-Project": "YOUR_PROJECT_ID" }` to
  the `colab` server entry in `mcp_config.json`.
- **OAuth 2.0 Bearer Token:** To use an access token carrying the `colaboratory`
  scope instead of ADC (tokens expire regularly), replace `authProviderType`
  with:

  ```json
  {
    "mcpServers": {
      "colab": {
        "url": "https://colaboratory.googleapis.com/mcp",
        "headers": {
          "Authorization": "Bearer YOUR_ACCESS_TOKEN",
          "X-Goog-User-Project": "YOUR_PROJECT_ID"
        },
        "timeoutSeconds": 600
      }
    }
  }
  ```

## Installation

### Clone from GitHub

```bash
git clone https://github.com/ezequidev/google-colab-mcp-plugin.git
```

### Using the Antigravity CLI

```bash
agy plugin validate --strict ./google-colab-mcp-plugin
agy plugin install ./google-colab-mcp-plugin
agy plugin list
```

### Manual Installation

- **Global:** Copy `google-colab-mcp-plugin/` to `~/.gemini/config/plugins/google-colab/`.
- **Workspace:** Copy `google-colab-mcp-plugin/` to `<workspace>/.agents/plugins/google-colab/`.

## Verify Setup

```bash
python3 google-colab-mcp-plugin/skills/colab-setup/scripts/verify_endpoint.py --check-auth
```

Once connected, try asking:

- *"Check my Colab subscription tier, eligible GPU/TPU specs, and any active runtimes."*
- *"Reuse an existing Colab runtime (or create an eligible one), open a session, and run a Python script."*
- *"Help me set up and verify authentication for the Google Colab MCP server."*

## Limitations

- `execute_code` returns **text only** (no rendered plots or images) and
  truncates individual output fields above 1 MiB. Save plots/artifacts to disk
  and fetch them with `colab_files.py download`.
- Each `execute_code` call has a 600-second cutoff; repeat the identical
  `(session, executionId)` call to reattach.
- Live compute unit balance is not exposed by the MCP server (`get_subscription`
  returns the subscription tier only).

## Resources

- [Colab MCP Reference](https://developers.google.com/colab/api/reference/mcp)
- [Google Cloud MCP Servers Overview](https://docs.cloud.google.com/mcp/overview)
- [Set Up Authentication to Google MCP Servers](https://docs.cloud.google.com/mcp/set-up-authentication-mcp-servers)
- [Colab Plans & Tiers](https://colab.research.google.com/signup)
- [Colab Runtime Version FAQ](https://research.google.com/colaboratory/runtime-version-faq.html)
