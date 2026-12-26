#!/usr/bin/env python3
"""Transfer files to and from a Google Colab runtime via its Jupyter proxy.

Uses only the Python 3 standard library. Obtain the runtime base URL and
short-lived proxy token from the Colab MCP `get_runtime` tool:
    connectionInfo.url
    connectionInfo.token

Pass the token via the COLAB_PROXY_TOKEN environment variable (recommended) or
--token-stdin so credentials stay out of shell history and process listings.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import posixpath
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_CHUNK_BYTES = 40 * 1024 * 1024  # 40 MiB raw (< 50 MB server limit)
TOKEN_HEADER = "X-Colab-Runtime-Proxy-Token"


def _normalize_remote(remote: str) -> str:
    cleaned = remote.lstrip("/")
    if not cleaned:
        raise ValueError("Remote path must not be empty.")
    parts = [p for p in cleaned.split("/") if p]
    if any(p == ".." for p in parts):
        raise ValueError("Remote path must not contain '..' segments.")
    return "/".join(parts)


def _encode_remote(remote: str) -> str:
    return "/".join(urllib.parse.quote(seg, safe="") for seg in remote.split("/"))


def _read_token(args: argparse.Namespace) -> str:
    if args.token_stdin:
        token = sys.stdin.read().strip()
    else:
        token = os.environ.get(args.token_env, "").strip()
    if not token:
        source = "stdin" if args.token_stdin else f"env var {args.token_env}"
        raise RuntimeError(
            f"Missing proxy token from {source}. "
            "Call get_runtime to obtain connectionInfo.token."
        )
    return token


def _request(
    url: str,
    token: str,
    method: str = "GET",
    payload: dict | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: int = 120,
):
    headers = {TOKEN_HEADER: token}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        hint = ""
        if exc.code == 404:
            hint = (
                " (Hint: HTTP 404 can mean the proxy token is missing/expired "
                "or the path/parent directory does not exist. Refresh via get_runtime.)"
            )
        raise RuntimeError(f"HTTP {exc.code} {exc.reason} for {method} {url}: {body}{hint}") from exc


def _ensure_dir(base_url: str, token: str, remote_dir: str, timeout: int) -> None:
    norm = _normalize_remote(remote_dir)
    current = ""
    for part in norm.split("/"):
        current = f"{current}/{part}" if current else part
        url = f"{base_url}/api/contents/{_encode_remote(current)}"
        with _request(url, token, method="PUT", payload={"type": "directory"}, timeout=timeout):
            pass


def cmd_mkdir(args: argparse.Namespace, token: str) -> None:
    base_url = args.url.rstrip("/")
    norm = _normalize_remote(args.remote)
    _ensure_dir(base_url, token, norm, args.timeout)
    print(f"Created directory: /{norm}")


def cmd_upload(args: argparse.Namespace, token: str) -> None:
    base_url = args.url.rstrip("/")
    norm = _normalize_remote(args.remote)
    if not os.path.isfile(args.local):
        raise FileNotFoundError(f"Local file not found: {args.local}")

    parent = posixpath.dirname(norm)
    if parent and not args.no_mkdir:
        _ensure_dir(base_url, token, parent, args.timeout)

    url = f"{base_url}/api/contents/{_encode_remote(norm)}"
    file_size = os.path.getsize(args.local)

    if args.format == "text":
        if file_size > args.chunk_bytes:
            raise ValueError(
                f"Text file is {file_size} bytes (> chunk size {args.chunk_bytes}). "
                "Use --format base64 for large chunked uploads."
            )
        with open(args.local, "r", encoding="utf-8") as f:
            content = f.read()
        with _request(
            url,
            token,
            method="PUT",
            payload={"type": "file", "format": "text", "content": content},
            timeout=args.timeout,
        ):
            pass
        print(f"Uploaded text file ({file_size} bytes) to /{norm}")
        return

    if file_size <= args.chunk_bytes:
        with open(args.local, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("ascii")
        with _request(
            url,
            token,
            method="PUT",
            payload={"type": "file", "format": "base64", "content": encoded},
            timeout=args.timeout,
        ):
            pass
        print(f"Uploaded ({file_size} bytes) to /{norm}")
        return

    # Chunked upload: chunk=1, 2, ..., -1 on final piece.
    total_chunks = (file_size + args.chunk_bytes - 1) // args.chunk_bytes
    with open(args.local, "rb") as f:
        for idx in range(1, total_chunks + 1):
            raw = f.read(args.chunk_bytes)
            chunk_num = -1 if idx == total_chunks else idx
            encoded = base64.b64encode(raw).decode("ascii")
            payload = {
                "type": "file",
                "format": "base64",
                "content": encoded,
                "chunk": chunk_num,
            }
            with _request(url, token, method="PUT", payload=payload, timeout=args.timeout):
                pass
            print(f"Uploaded chunk {idx}/{total_chunks} (chunk={chunk_num}, {len(raw)} bytes)")
    print(f"Upload complete ({file_size} bytes) -> /{norm}")


def cmd_download(args: argparse.Namespace, token: str) -> None:
    base_url = args.url.rstrip("/")
    norm = _normalize_remote(args.remote)
    url = f"{base_url}/files/{_encode_remote(norm)}"
    extra_headers = {"Range": f"bytes={args.range}"} if args.range else None

    out_dir = os.path.dirname(os.path.abspath(args.local))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    bytes_written = 0
    with _request(url, token, method="GET", extra_headers=extra_headers, timeout=args.timeout) as resp:
        with open(args.local, "wb") as f:
            while True:
                buf = resp.read(1024 * 1024)
                if not buf:
                    break
                f.write(buf)
                bytes_written += len(buf)
    print(f"Downloaded ({bytes_written} bytes) /{norm} -> {args.local}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Upload, download, or create directories on a Google Colab runtime via HTTP proxy."
    )
    parser.add_argument(
        "--token-env",
        default="COLAB_PROXY_TOKEN",
        help="Environment variable holding connectionInfo.token (default: COLAB_PROXY_TOKEN).",
    )
    parser.add_argument(
        "--token-stdin",
        action="store_true",
        help="Read connectionInfo.token from stdin instead of an environment variable.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="HTTP request timeout in seconds (default: 120).",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_mkdir = sub.add_parser("mkdir", help="Create a directory (one level per request).")
    p_mkdir.add_argument("--url", required=True, help="connectionInfo.url from get_runtime.")
    p_mkdir.add_argument("--remote", required=True, help="Remote path (e.g., content/data).")

    p_upload = sub.add_parser("upload", help="Upload a local file to the runtime.")
    p_upload.add_argument("--url", required=True, help="connectionInfo.url from get_runtime.")
    p_upload.add_argument("--local", required=True, help="Path to local file.")
    p_upload.add_argument("--remote", required=True, help="Remote path (e.g., content/data.csv).")
    p_upload.add_argument(
        "--format",
        choices=("base64", "text"),
        default="base64",
        help="Upload encoding format (default: base64).",
    )
    p_upload.add_argument(
        "--chunk-bytes",
        type=int,
        default=DEFAULT_CHUNK_BYTES,
        help=f"Raw byte chunk threshold for large base64 uploads (default: {DEFAULT_CHUNK_BYTES}).",
    )
    p_upload.add_argument(
        "--no-mkdir",
        action="store_true",
        help="Do not automatically create parent directories on the runtime.",
    )

    p_download = sub.add_parser("download", help="Download a file from the runtime.")
    p_download.add_argument("--url", required=True, help="connectionInfo.url from get_runtime.")
    p_download.add_argument("--remote", required=True, help="Remote path (e.g., content/results.json).")
    p_download.add_argument("--local", required=True, help="Local destination file path.")
    p_download.add_argument("--range", help="Optional HTTP byte range (e.g., 0-1048575).")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        token = _read_token(args)
        if args.command == "mkdir":
            cmd_mkdir(args, token)
        elif args.command == "upload":
            cmd_upload(args, token)
        elif args.command == "download":
            cmd_download(args, token)
        else:
            parser.error(f"Unknown command: {args.command}")
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
