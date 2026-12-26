---
trigger: always_on
description: Operational guardrails for managing Google Colab runtimes, sessions, code execution, and authentication via the colaboratory.googleapis.com MCP server.
---

# Google Colab MCP Guardrails

When managing Colab runtimes, Jupyter kernel sessions, or executing Python code
through the `google-colab_colab` MCP server
(`https://colaboratory.googleapis.com/mcp`):

1.  **Reuse runtimes before creating new ones**:
    -   Always call `list_runtimes` first to check for an existing runtime to
        reuse.
    -   Before calling `create_runtime`, call `list_runtime_specs` (and
        optionally `get_subscription`) to pick a spec where `eligible` is
        `true`.
    -   Always pass a new UUID4 as `requestId` on `create_runtime` so retries
        are idempotent. If `create_runtime` fails with `DEADLINE_EXCEEDED`, the
        runtime is still provisioning—repeat the **identical** call (same
        `requestId`) to wait for it instead of creating a duplicate.
    -   On `FAILED_PRECONDITION`, try another eligible spec, reuse an existing
        runtime, or report the quota/capacity issue. On `RESOURCE_EXHAUSTED`,
        retry with exponential backoff.

2.  **Isolate state with sessions, not runtimes**:
    -   Create a new session (`create_session`) instead of a new runtime when
        you need isolated imports/variables.
    -   Reuse sessions you opened and close only sessions you opened with
        `delete_session` when finished (each open session consumes kernel
        memory). Never close unknown sessions from `list_sessions`—they may
        belong to the user's open notebooks.

3.  **Follow `execute_code` safety rules**:
    -   Set **exactly one** target field: either `session`
        (`runtimes/{runtime_id}/sessions/{session_id}`) **or** `runtime`
        (`runtimes/{runtime_id}`), and **omit the other field completely**
        (sending both, even if one is empty, is rejected).
    -   Always pass a fresh UUID4 as `executionId` for every new execution in a
        `session`.
    -   If a call returns `DEADLINE_EXCEEDED` (600s cutoff) or `UNAVAILABLE`,
        repeat the **identical** call (same `session` and `executionId`) to
        reattach and retrieve output without re-running the code. Prefer this
        over spawning background processes and polling.
    -   Do **not** issue parallel `execute_code` calls to the same session; they
        queue and can time out. Use one session per concurrent task and close
        each when done.
    -   Remember that `execute_code` returns **text only** (no rendered plots or
        images) and caps each output field (`stdout`, `stderr`, `result`, error
        `value`/`traceback`) at 1 MiB (`outputTruncated: true`).
    -   On `ABORTED`, the kernel died/restarted (e.g., OOM) and all session
        state was lost—diagnose and fix the cause before re-running.
    -   On `NOT_FOUND`, the runtime stopped or no longer exists; call
        `list_runtimes` and only call `create_runtime` if none is available.

4.  **Transfer files via HTTP, never base64 in `execute_code`**:
    -   Call `get_runtime` to obtain `connectionInfo.url` and
        `connectionInfo.token`, then transfer files over HTTP with the header
        `X-Colab-Runtime-Proxy-Token: {connectionInfo.token}` (see the
        `colab-workflows` skill and its `scripts/colab_files.py` helper).
    -   Proxy tokens expire at `connectionInfo.expireTime` (~1 hour); call
        `get_runtime` again if requests return `404`.
    -   Paths use absolute paths without the leading slash (e.g.,
        `content/data.csv` for `/content/data.csv`).

5.  **Protect user data on destructive operations**:
    -   Never call `delete_runtime` unless the user explicitly asks, or to free
        a runtime you created when `create_runtime` fails due to too many
        active runtimes. `delete_runtime` permanently destroys all files and
        sessions on the runtime.

6.  **Diagnose authentication and quota errors clearly**:
    -   If tool calls return `UNAUTHENTICATED` (`401`) or `PERMISSION_DENIED`
        (`403`) citing missing scope or quota project, instruct the user to run
        the `colab-setup` skill checks: enable `colaboratory.googleapis.com` on
        their GCP project, authenticate ADC with the required
        `https://www.googleapis.com/auth/colaboratory` scope (plain
        `gcloud auth application-default login` omits it), and set the quota
        project via `gcloud auth application-default set-quota-project`.
    -   Cite the canonical reference when needed:
        `https://developers.google.com/colab/api/reference/mcp`.
