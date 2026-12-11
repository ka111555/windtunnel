"""A throwaway working directory for one trial, and a bash runner for the
commands an agent chooses.

Safety: the agent runs model-chosen shell commands, so the runner scrubs the
environment down to an allowlist (no provider API keys ever reach a subprocess),
pins the working directory to the trial dir, puts the tool under test on PATH,
and enforces a wall-clock timeout per command. Output is capped so one command
cannot blow up a transcript.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

# Only these environment names are passed through to agent commands.
_ENV_ALLOW = {"LANG", "LC_ALL", "TERM", "TZ"}
MAX_OUTPUT = 8000  # characters of combined stdout+stderr returned to the model


@dataclass
class CmdResult:
    command: str
    exit_code: int
    stdout: str
    stderr: str
    truncated: bool
    timed_out: bool
    duration_ms: int


class Sandbox:
    def __init__(self, *, tool_bin_dir: str, fixture: str | None = None,
                 timeout: float = 30.0):
        self.id = uuid.uuid4().hex[:10]
        self.dir = Path(tempfile.mkdtemp(prefix=f"wt_{self.id}_"))
        self.timeout = timeout
        self._bin = tool_bin_dir
        if fixture and Path(fixture).exists():
            for item in Path(fixture).iterdir():
                dest = self.dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest)
                else:
                    shutil.copy2(item, dest)

    def _env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k in _ENV_ALLOW}
        env["HOME"] = str(self.dir)
        env["PWD"] = str(self.dir)
        # tool under test first, then the base system paths (no venv, no cargo)
        env["PATH"] = f"{self._bin}:/usr/local/bin:/usr/bin:/bin"
        env["RELATE_TELEMETRY"] = "off"
        return env

    def run(self, command: str) -> CmdResult:
        import time
        t0 = time.time()
        timed_out = False
        try:
            proc = subprocess.run(
                command, shell=True, cwd=self.dir, env=self._env(),
                capture_output=True, text=True, errors="replace", timeout=self.timeout,
            )
            code, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as e:
            timed_out = True
            code = 124
            out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
            err = (e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")) + \
                  f"\n[windtunnel] command exceeded {self.timeout}s and was killed"
        dur = int((time.time() - t0) * 1000)
        combined_len = len(out) + len(err)
        truncated = combined_len > MAX_OUTPUT
        if truncated:
            keep = MAX_OUTPUT // 2
            out = out[:keep]
            err = err[-keep:]
        return CmdResult(command, code, out, err, truncated, timed_out, dur)

    def cleanup(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self) -> Sandbox:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()
