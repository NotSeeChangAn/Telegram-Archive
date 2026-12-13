"""用 DPAPI 解密的 GitHub 令牌推送 git 仓库，避免交互式登录。"""
from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_release import read_token, proxy

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    token = read_token()
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    args = ["git"]
    p = proxy()
    if p:
        args += ["-c", f"http.proxy={p}"]
    args += ["-c", f"http.extraheader=Authorization: Basic {auth}",
             "push", "-u", "origin", "main"]
    proc = subprocess.run(args, cwd=ROOT, text=True, capture_output=True)
    print(proc.stdout)
    print(proc.stderr)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
