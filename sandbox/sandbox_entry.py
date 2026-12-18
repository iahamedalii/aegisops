"""In-container entrypoint for isolated AegisOps code & pytest execution.

Unpacks a gzip+base64 JSON payload into ephemeral tmpfs /workspace and executes either
a Python script or pytest with zero host access and zero network connectivity.
"""

import base64
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

WORKSPACE = Path("/workspace")


def _safe_target(rel_path: str) -> Path:
    cleaned = rel_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
        raise ValueError(f"Unsafe file path rejected: {rel_path!r}")
    dest = (WORKSPACE / cleaned).resolve()
    dest.relative_to(WORKSPACE.resolve())
    return dest


def main() -> int:
    raw_b64 = os.environ.get("SANDBOX_PAYLOAD_B64", "")
    if not raw_b64:
        sys.stderr.write("Missing SANDBOX_PAYLOAD_B64 payload.\n")
        return 2

    try:
        payload = json.loads(gzip.decompress(base64.b64decode(raw_b64)).decode("utf-8"))
        files = payload.get("files", {})
        mode = payload.get("mode", "python")
        entrypoint = payload.get("entrypoint", "main.py")

        if not isinstance(files, dict) or not files:
            raise ValueError("Payload must include at least one file.")

        for rel_path, content in files.items():
            target = _safe_target(str(rel_path))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(content), encoding="utf-8", newline="\n")
    except Exception as exc:
        sys.stderr.write(f"Sandbox setup error: {exc}\n")
        return 2

    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "PYTHONPATH": str(WORKSPACE),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "HOME": "/tmp",
    }

    if mode == "pytest":
        cmd = [sys.executable, "-m", "pytest", "-q", "--tb=short"]
        if entrypoint and entrypoint != "all":
            cmd.append(str(_safe_target(str(entrypoint))))
    elif mode == "python":
        cmd = [sys.executable, str(_safe_target(str(entrypoint)))]
    else:
        sys.stderr.write(f"Unsupported execution mode: {mode!r}\n")
        return 2

    completed = subprocess.run(cmd, cwd=str(WORKSPACE), env=env, check=False)
    return int(completed.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
