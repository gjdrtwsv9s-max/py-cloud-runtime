"""Minimal private runtime bootstrapper."""
from __future__ import annotations

import io
import os
import shutil
import sys
import tarfile
import time
from pathlib import Path

import requests


def _boot() -> None:
    src_url = (os.getenv("APP_SOURCE_URL") or "").strip()
    src_token = (os.getenv("APP_SOURCE_TOKEN") or "").strip()
    if not src_url or not src_token:
        print("[BOOT] Missing runtime source credentials.", flush=True)
        sys.exit(1)

    headers = {
        "Authorization": f"Bearer {src_token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "CloudRuntime/1.0",
    }

    raw_bytes = b""
    last_err: Exception | None = None
    for attempt in range(1, 6):
        try:
            resp = requests.get(src_url, headers=headers, timeout=45, allow_redirects=True)
            if resp.status_code == 200 and len(resp.content) > 1024:
                raw_bytes = resp.content
                break
            last_err = RuntimeError(f"HTTP {resp.status_code}")
        except Exception as exc:
            last_err = exc
        print(f"[BOOT] Fetch retry {attempt}/5: {last_err}", flush=True)
        time.sleep(3 * attempt)

    if not raw_bytes:
        print(f"[BOOT] Unable to fetch runtime package: {last_err}", flush=True)
        sys.exit(1)

    runtime_dir = Path("/app/runtime")
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    root_resolved = runtime_dir.resolve()
    with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts
            if len(parts) < 2:
                continue
            rel = Path(*parts[1:])
            dest = (runtime_dir / rel).resolve()
            if not str(dest).startswith(str(root_resolved) + os.sep):
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            src_f = tf.extractfile(member)
            if src_f is not None:
                dest.write_bytes(src_f.read())

    (runtime_dir / "temp").mkdir(exist_ok=True)
    (runtime_dir / "secrets").mkdir(exist_ok=True)
    os.chdir(runtime_dir)

    entry = runtime_dir / "cloud_entry.py"
    if not entry.exists():
        print("[BOOT] Entrypoint missing in package.", flush=True)
        sys.exit(1)

    print("[BOOT] Private runtime loaded. Starting service...", flush=True)
    os.execv(sys.executable, [sys.executable, "-u", str(entry)])


if __name__ == "__main__":
    _boot()
