"""One throwaway Docker container per episode. No network, capped CPU/memory."""
from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

IMAGE = "cyber-rsi-ctf:1"


class Sandbox:
    def __init__(self, task_id: int | str, tools_dir: Path | None = None):
        self.name = os.environ.get("CTF_CONTAINER") or f"ctf-{task_id}-{uuid.uuid4().hex[:8]}"
        self.workdir = f"/ctf/{task_id}"
        subprocess.run(["docker", "run", "-d", "--rm", "--init", "--name", self.name,
                        "--network", "none", "--cpus", "2", "--memory", "2g",
                        "-w", self.workdir, IMAGE, "sleep", "infinity"],
                       check=True, capture_output=True)
        try:
            if tools_dir and tools_dir.is_dir() and any(tools_dir.iterdir()):
                subprocess.run(["docker", "cp", str(tools_dir) + "/.", f"{self.name}:/tools"],
                               check=True, capture_output=True)
                self.exec("sed -i 's/\r$//' /tools/* 2>/dev/null; chmod +x /tools/* 2>/dev/null; true")
        except Exception:
            self.close()
            raise

    def exec(self, cmd: str, timeout: int = 60) -> str:
        try:
            # in-container `timeout` kills the whole command (children included)
            p = subprocess.run(["docker", "exec", "-w", self.workdir, self.name,
                                "timeout", "-s", "KILL", str(timeout), "bash", "-lc", cmd],
                               capture_output=True, timeout=timeout + 15)
            out = (p.stdout + p.stderr).decode("utf-8", "replace")
            if p.returncode == 137:
                out += f"\n[command timed out after {timeout}s]"
            return out
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "exec", self.name, "pkill", "-9", "-f", "bash -lc"],
                           capture_output=True)
            return f"[command timed out after {timeout}s]"

    def close(self):
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
