---
name: colab-workflows
description: >-
  Provision and reuse Google Colab runtimes, manage Jupyter kernel sessions, run
  stateful or parallel Python code with resumable execution IDs, and transfer
  files over the runtime HTTP proxy. Use when executing Python on Colab GPUs,
  TPUs, or CPUs, running notebook cells remotely, or moving datasets/artifacts
  to or from a Colab runtime.
---

# Google Colab Workflows

Follow these workflows when using the `google-colab_colab` MCP server
(`https://colaboratory.googleapis.com/mcp`). For full parameter and output
schemas for all 10 tools, read [references/tools.md](./references/tools.md).

## 1. Check Account Tier, Eligible Specs, and Active Runtimes

1. Call `list_runtimes` to see if an existing runtime can be reused.
2. Call `list_runtime_specs` (and optionally `get_subscription`) before
   creating a runtime to inspect eligible `variant` (`VARIANT_CPU`,
   `VARIANT_GPU`, `VARIANT_TPU`), `accelerator` (e.g., `"NONE"`, `"T4"`,
   `"L4"`, `"A100"`), and `shape` (`SHAPE_STANDARD`, `SHAPE_HIGHMEM`).

## 2. Provision a Runtime (Only When None Can Be Reused)

1. Generate a fresh UUID4 for `requestId` (e.g., via `python3 -c "import uuid; print(uuid.uuid4())"`).
2. Call `create_runtime` with:
   - `requestId`: UUID4 string (for idempotency)
   - `runtime`: `{"runtimeSpec": {"variant": "...", "accelerator": "...", "shape": "..."}}`
   - Optional `runtimeId`: RFC-1034 identifier (`1-63` lowercase chars/digits/hyphens)
   - Optional `runtime.version`: specific runtime image version (omit for latest)
3. Handle errors:
   - `DEADLINE_EXCEEDED`: The runtime is still being provisioned. Repeat the
     **identical** `create_runtime` call with the same `requestId`.
   - `FAILED_PRECONDITION`: No capacity, quota exhausted, or too many active
     runtimes. Pick another eligible spec, reuse an existing runtime, or ask the
     user before deleting an existing runtime you created.
   - `RESOURCE_EXHAUSTED`: Rate limit; nothing was created. Retry with
     exponential backoff.

## 3. Run Stateful Code in a Dedicated Session

1. Open a session with `create_session(parent="runtimes/{runtime_id}")` (optionally
   supplying a readable `sessionId` matching `[a-z][a-z0-9-]*[a-z0-9]`).
2. Save the returned session name (`runtimes/{runtime_id}/sessions/{session_id}`).
3. For each cell/step, generate a **new UUID4** `executionId` and call
   `execute_code` with:
   - `session`: `runtimes/{runtime_id}/sessions/{session_id}`
   - `code`: Python source string
   - `executionId`: fresh UUID4 string
   - **Leave `runtime` completely omitted** (never pass both fields).
4. Inspect `stdout`, `stderr`, `result`, `executionError`, and
   `outputTruncated`. Remember plots/images are not returned—save them to disk
   (e.g., `/content/plot.png`) and download via HTTP if needed.
5. Handle execution failures:
   - `DEADLINE_EXCEEDED` (600s cutoff) or `UNAVAILABLE`: Repeat the **identical**
     call (same `session` and `executionId`) to reattach and wait for the
     running execution without running it twice.
   - `ABORTED`: The kernel crashed or restarted (often OOM); variables/imports
     are gone. Fix the root cause before re-running.
   - `NOT_FOUND`: The runtime stopped. Call `list_runtimes` before creating a
     new runtime.
6. Close **only the sessions you opened** with
   `delete_session(name="runtimes/{runtime_id}/sessions/{session_id}")` once
   finished. Files written on the runtime persist across sessions.

## 4. Parallel Execution Across Tasks

- Never run concurrent `execute_code` calls against the same `session` (calls
  serialize and can time out).
- Call `create_session` once per independent task, run each task on its own
  session with its own `executionId`, and close every session you opened with
  `delete_session` when complete.

## 5. Transfer Files Without Bloating Context

Use the bundled zero-dependency helper script
[scripts/colab_files.py](./scripts/colab_files.py) instead of passing base64
through `execute_code`:

1. Call `get_runtime(name="runtimes/{runtime_id}")` to get a fresh
   `connectionInfo` (`url`, `token`, `expireTime`).
2. Pass the token via environment variable (not command-line arguments):

```bash
export COLAB_PROXY_TOKEN="<connectionInfo.token>"

# Create a directory on the runtime (/content/data)
python3 scripts/colab_files.py mkdir \
  --url "<connectionInfo.url>" \
  --remote "content/data"

# Upload a file (auto-chunks payloads over 45 MB into <50 MB requests)
python3 scripts/colab_files.py upload \
  --url "<connectionInfo.url>" \
  --local "./dataset.csv" \
  --remote "content/data/dataset.csv"

# Upload a UTF-8 text file
python3 scripts/colab_files.py upload \
  --url "<connectionInfo.url>" \
  --local "./train.py" \
  --remote "content/train.py" \
  --format text

# Download a file (streams raw bytes)
python3 scripts/colab_files.py download \
  --url "<connectionInfo.url>" \
  --remote "content/results.json" \
  --local "./results.json"
```

- Paths are relative to `/` **without** a leading slash (e.g.,
  `content/data.csv` for `/content/data.csv`).
- If a transfer returns HTTP `404`, `connectionInfo.token` may have expired
  (~1 hour lifetime); call `get_runtime` to refresh it.

## 6. Cleanup Policy

- Always close sessions you created via `delete_session`.
- Call `delete_runtime` **only** when the user explicitly requests it or when
  releasing a runtime you created to free capacity after hitting active runtime
  limits.
