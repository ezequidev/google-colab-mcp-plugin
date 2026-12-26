# Colab MCP Tool Reference (`colaboratory.googleapis.com`)

Global Streamable HTTP endpoint: `https://colaboratory.googleapis.com/mcp`

Source: [MCP Reference: colaboratory.googleapis.com](https://developers.google.com/colab/api/reference/mcp)

## Summary Table

| Tool | Read-Only | Destructive | Idempotent | Required Inputs |
| --- | --- | --- | --- | --- |
| `get_subscription` | Yes | No | Yes | — |
| `list_runtime_specs` | Yes | No | Yes | — |
| `list_runtimes` | Yes | No | Yes | — |
| `get_runtime` | Yes | No | Yes | `name` |
| `create_runtime` | No | No | With `requestId` | `runtime` |
| `delete_runtime` | No | Yes | Yes | `name` |
| `list_sessions` | Yes | No | Yes | `parent` |
| `create_session` | No | No | With `sessionId` | `parent` |
| `delete_session` | No | Yes | Yes | `name` |
| `execute_code` | No | Yes | No (resumable via `executionId`) | `code` (+ exactly one of `session` or `runtime`) |

## Shared Data Shapes

### `Key` (Runtime Spec Key)
```json
{
  "variant": "VARIANT_CPU | VARIANT_GPU | VARIANT_TPU | VARIANT_UNSPECIFIED",
  "accelerator": "NONE | T4 | L4 | A100 | ...",
  "shape": "SHAPE_STANDARD | SHAPE_HIGHMEM | SHAPE_UNSPECIFIED"
}
```

### `ConnectionInfo`
Output-only connection metadata returned by `create_runtime`, `get_runtime`,
and `list_runtimes`:
- `url`: Authenticated Jupyter runtime base URL.
- `token`: Short-lived proxy token (~1 hour). Send in header
  `X-Colab-Runtime-Proxy-Token: {token}`.
- `expireTime`: RFC 3339 expiration timestamp. Call `get_runtime` to refresh.

## Tool Details

### `get_subscription`
- **Input:** `{}`
- **Output:**
  - `name`: Always `"subscription"`.
  - `tier`: `SUBSCRIPTION_TIER_UNSPECIFIED`, `SUBSCRIPTION_TIER_FREE`,
    `SUBSCRIPTION_TIER_PRO`, or `SUBSCRIPTION_TIER_PRO_PLUS`.
- Tier comparison: https://colab.research.google.com/signup

### `list_runtime_specs`
- **Input:** `{}`
- **Output:** `runtimeSpecs[]`, each with `{ "key": Key, "eligible": boolean }`.

### `list_runtimes`
- **Input:** `{}`
- **Output:** `runtimes[]`, each with `name`, `runtimeSpec`, `version`, and
  `connectionInfo`.

### `get_runtime`
- **Input:** `{ "name": "runtimes/{runtime_id}" }`
- **Output:** Runtime object including refreshed `connectionInfo`.

### `create_runtime`
- **Input:**
  - `runtime` (required): `{ "runtimeSpec": Key, "version": "optional" }`.
    See [Colab Runtime Version FAQ](https://research.google.com/colaboratory/runtime-version-faq.html)
    for supported image versions; omit for latest.
  - `requestId` (optional, recommended): UUID4 for idempotency (AIP-155).
  - `runtimeId` (optional): RFC-1034 ID (1–63 chars: `[a-z0-9-]`, starts with
    letter, ends with letter/digit).
- **Output:** Created Runtime object (`name`, `runtimeSpec`, `version`,
  `connectionInfo`).
- **Errors:**
  - `DEADLINE_EXCEEDED`: Still creating; repeat the identical call with the same
    `requestId`.
  - `FAILED_PRECONDITION`: No capacity, usage quota exhausted, or too many
    active runtimes.
  - `RESOURCE_EXHAUSTED`: Rate limited; nothing created. Back off exponentially.
  - `ALREADY_EXISTS`: Provided `runtimeId` already exists for the user.

### `delete_runtime`
- **Input:**
  - `name` (required): `runtimes/{runtime_id}`.
  - `allowMissing` (optional): If `true`, succeeds silently if missing.
- **Output:** `{}`.
- **Irreversible:** Destroys all files, sessions, and kernel state.

### `list_sessions`
- **Input:** `{ "parent": "runtimes/{runtime_id}" }`
- **Output:** `sessions[]`, each with `{ "name": "runtimes/{runtime}/sessions/{session}" }`.
- Includes user browser notebook sessions—returns names only.

### `create_session`
- **Input:**
  - `parent` (required): `runtimes/{runtime_id}`.
  - `sessionId` (optional): 1–63 chars `[a-z0-9-]`, starts with letter, ends
    with letter/digit. Returning an open ID returns that existing session.
  - `session` (optional): Leave unset (server ignores).
- **Output:** `{ "name": "runtimes/{runtime}/sessions/{session}" }`.

### `delete_session`
- **Input:** `{ "name": "runtimes/{runtime}/sessions/{session}" }`
- **Output:** `{}`.
- Discards kernel state and aborts running `execute_code`. Runtime and files
  remain intact.

### `execute_code`
- **Input:**
  - `code` (required): Python source code.
  - `session` (mutually exclusive with `runtime`):
    `runtimes/{runtime}/sessions/{session}`. Created automatically if absent.
  - `runtime` (mutually exclusive with `session`): `runtimes/{runtime}`. Runs
    in a new session that stays open (returned in output `session`).
  - `executionId` (optional, recommended with `session`): Fresh UUID4 making
    the execution resumable.
- **Output:**
  - `stdout`, `stderr`: Aggregated text output.
  - `result`: `text/plain` representation of the final expression, if any.
  - `executionError`: `{ "name", "value", "traceback": [...] }` (mutually
    exclusive with successful completion).
  - `executionCount`: Jupyter `In[N]` integer (informational only).
  - `executionId`: Echoed UUID4 for resumption (empty if not provided).
  - `session`: `runtimes/{runtime}/sessions/{session}` where code ran.
  - `outputTruncated`: `true` if any output field exceeded 1 MiB (keeps first
    and last 512 KiB with a marker, or innermost traceback frames).
- **Notes:**
  - Sending both `session` and `runtime` (even if one is empty) is rejected.
  - 600s cutoff returns `DEADLINE_EXCEEDED`, while code keeps executing on the
    kernel. Repeat identical `(session, executionId)` to reattach. Once a result
    is returned, reusing the same `executionId` re-runs the code.
  - `notifications/cancelled` interrupts whatever the session kernel is running.
  - `ABORTED` means the kernel died/restarted; session state is lost.
  - `NOT_FOUND` means runtime stopped or does not exist.
  - `RESOURCE_EXHAUSTED` means rate limited; code did not run.

## Runtime HTTP File Transfer Protocol

Base URL: `connectionInfo.url`
Required header: `X-Colab-Runtime-Proxy-Token: {connectionInfo.token}`
Path format: absolute path **without** leading slash (e.g., `content/data.csv`).

- **Download:** `GET {url}/files/{path}` — returns raw bytes; supports `Range`.
- **Create directory:** `PUT {url}/api/contents/{path}` with JSON
  `{"type": "directory"}` (one level per request).
- **Upload file (< 50 MB):** `PUT {url}/api/contents/{path}` with JSON
  `{"type": "file", "format": "base64" | "text", "content": "..."}`. Parent
  directory must exist.
- **Upload large file (≥ 50 MB):** Send ordered pieces to the same path with
  `"chunk": 1`, `"chunk": 2`, ..., and `"chunk": -1` on the final piece.
- **Token expiry:** ~1 hour; missing/expired token returns HTTP `404`.
