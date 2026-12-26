#!/usr/bin/env python3
"""Verify reachability of the Google Colab MCP endpoint and local ADC metadata.

Uses only the Python 3 standard library. Never prints OAuth tokens or secrets.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request

ENDPOINT = "https://colaboratory.googleapis.com/mcp"
COLAB_SCOPE = "https://www.googleapis.com/auth/colaboratory"
EXPECTED_TOOLS = {
    "create_runtime",
    "create_session",
    "delete_runtime",
    "delete_session",
    "execute_code",
    "get_runtime",
    "get_subscription",
    "list_runtime_specs",
    "list_runtimes",
    "list_sessions",
}


def _parse_mcp_response(raw: bytes, content_type: str) -> dict:
    text = raw.decode("utf-8", errors="replace").strip()
    if "text/event-stream" in content_type.lower() or text.startswith("data:") or text.startswith("event:"):
        last_payload = None
        for line in text.splitlines():
            if line.startswith("data:"):
                data = line[len("data:"):].strip()
                if data:
                    last_payload = json.loads(data)
        if last_payload is None:
            raise ValueError("Received empty SSE stream from MCP endpoint.")
        return last_payload
    return json.loads(text)


def check_endpoint(url: str, timeout: int) -> bool:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        print(f"[FAIL] Endpoint returned HTTP {exc.code}: {exc.reason}", file=sys.stderr)
        return False
    except urllib.error.URLError as exc:
        print(f"[FAIL] Could not reach {url}: {exc.reason}", file=sys.stderr)
        return False

    data = _parse_mcp_response(raw, ctype)
    if "error" in data:
        print(f"[FAIL] MCP error: {data['error']}", file=sys.stderr)
        return False

    tools = data.get("result", {}).get("tools", [])
    names = {t.get("name") for t in tools if isinstance(t, dict)}
    missing = sorted(EXPECTED_TOOLS - names)
    extra = sorted(names - EXPECTED_TOOLS)

    print(f"[OK] Endpoint reachable: {url}")
    print(f"[OK] Discovered {len(names)} tools: {', '.join(sorted(names))}")
    if missing:
        print(f"[WARN] Expected tools not returned: {', '.join(missing)}")
    if extra:
        print(f"[INFO] Additional tools advertised: {', '.join(extra)}")
    return True


def check_auth_metadata() -> bool:
    ok = True
    gcloud_path = shutil.which("gcloud")
    if gcloud_path:
        print(f"[OK] gcloud CLI found: {gcloud_path}")
    else:
        print("[WARN] gcloud CLI not found on PATH.")
        ok = False

    adc_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or os.path.expanduser(
        "~/.config/gcloud/application_default_credentials.json"
    )
    if not os.path.isfile(adc_path):
        print(f"[WARN] ADC file not found at {adc_path}")
        print(
            "       Run:\n"
            "         gcloud auth application-default login \\\n"
            f"           --scopes=openid,https://www.googleapis.com/auth/cloud-platform,"
            f"https://www.googleapis.com/auth/userinfo.email,{COLAB_SCOPE}\n"
            "         gcloud auth application-default set-quota-project YOUR_PROJECT_ID"
        )
        return False

    try:
        with open(adc_path, "r", encoding="utf-8") as f:
            adc = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] Could not parse ADC file {adc_path}: {exc}")
        return False

    # Never print refresh_token, client_secret, or private_key values.
    cred_type = adc.get("type", "unknown")
    quota_project = adc.get("quota_project_id")
    print(f"[OK] ADC file found: {adc_path} (type={cred_type})")
    if quota_project:
        print(f"[OK] ADC quota_project_id is set: {quota_project}")
    else:
        print("[WARN] ADC quota_project_id is not set.")
        print("       Run: gcloud auth application-default set-quota-project YOUR_PROJECT_ID")
        ok = False

    print(
        f"[INFO] Ensure ADC was minted with scope '{COLAB_SCOPE}' "
        "and that 'colaboratory.googleapis.com' is enabled on the quota project."
    )
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify Google Colab MCP endpoint connectivity and local ADC metadata."
    )
    parser.add_argument("--url", default=ENDPOINT, help=f"MCP endpoint URL (default: {ENDPOINT}).")
    parser.add_argument("--timeout", type=int, default=30, help="Request timeout in seconds (default: 30).")
    parser.add_argument(
        "--check-auth",
        action="store_true",
        help="Inspect local gcloud availability and ADC metadata (no secrets printed).",
    )
    args = parser.parse_args()

    endpoint_ok = check_endpoint(args.url, args.timeout)
    auth_ok = True
    if args.check_auth:
        auth_ok = check_auth_metadata()

    return 0 if (endpoint_ok and (auth_ok or not args.check_auth)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
