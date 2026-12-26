---
name: colab-setup
description: >-
  Configure and verify Google Cloud authentication and endpoint connectivity for
  the Google Colab remote MCP server (colaboratory.googleapis.com). Use when
  setting up the plugin for the first time or troubleshooting 401/403, missing
  colaboratory OAuth scope, or quota project errors.
---

# Google Colab MCP Setup & Diagnostics

Use this skill when the user wants to configure, test, or troubleshoot
authentication for `https://colaboratory.googleapis.com/mcp`.

## Step 1: Verify Endpoint Reachability

Run the included diagnostic script from this skill directory:

```bash
python3 scripts/verify_endpoint.py --check-auth
```

- The script sends an unauthenticated `tools/list` request to confirm network
  reachability and that all expected Colab MCP tools are advertised.
- `--check-auth` inspects local ADC metadata (`application_default_credentials.json`)
  and `gcloud` availability without printing any tokens or secrets.

## Step 2: Enable the Colab API on a Google Cloud Project

```bash
gcloud services enable colaboratory.googleapis.com --project=YOUR_PROJECT_ID
```

Ensure the user's account has `roles/serviceusage.serviceUsageConsumer` (or
equivalent permission to consume enabled APIs) on `YOUR_PROJECT_ID`.

## Step 3: Configure Application Default Credentials (Required Scope!)

A plain `gcloud auth application-default login` does **not** include the
`https://www.googleapis.com/auth/colaboratory` scope, and every authenticated
Colab MCP tool call will be rejected without it.

Run:

```bash
gcloud auth application-default login \
  --scopes=openid,https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/colaboratory

gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

> **Remote / headless note:** Interactive `gcloud auth application-default login`
> requires a browser. In headless environments, run it on a local machine or
> pass `--no-launch-browser` and complete the OAuth URL flow manually.

## Step 4: Verify Live Tool Execution

Once authenticated, call `get_subscription` (read-only, free, no runtime
created) via the `google-colab_colab` MCP server to confirm the user's tier
(`SUBSCRIPTION_TIER_FREE`, `SUBSCRIPTION_TIER_PRO`, or
`SUBSCRIPTION_TIER_PRO_PLUS`).

## Common Failure Modes

| Error | Cause | Fix |
| --- | --- | --- |
| `401` / `UNAUTHENTICATED` | Missing or expired credentials | Re-run the `gcloud auth application-default login --scopes=...` command above |
| `403` / insufficient authentication scopes | ADC minted without `colaboratory` scope | Re-run login with `https://www.googleapis.com/auth/colaboratory` included in `--scopes` |
| `403` / quota project required or `USER_PROJECT_DENIED` | Missing quota project, API disabled, or missing IAM role | Run `gcloud auth application-default set-quota-project YOUR_PROJECT_ID`, enable `colaboratory.googleapis.com`, or grant `roles/serviceusage.serviceUsageConsumer` (or set `X-Goog-User-Project` header in `mcp_config.json`) |
