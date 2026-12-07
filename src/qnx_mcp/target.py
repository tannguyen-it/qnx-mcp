"""Thin transport to a QNX 8.0 target over SSH/SCP, plus host-side SDP helpers.

Uses the system `ssh`/`scp` binaries so there are no native deps.
Configuration comes from environment variables:
  QNX_TARGET_HOST  (default 127.0.0.1)   QNX_TARGET_PORT (default 2222 for QEMU port-forward)
  QNX_TARGET_USER  (default root)        QNX_TARGET_KEY  (optional private key path)
  QNX_SDP_ENV      path to qnxsdp-env.sh on the host (for qcc builds)
  QNX_ARCH         qcc variant, default gcc_ntox86_64 (QEMU x86_64); aarch64le for Raspberry Pi 5
"""
from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass, field


@dataclass
class Result:
    code: int
    stdout: str
    stderr: str

    def text(self, limit: int = 20000) -> str:
        out = self.stdout
        if self.stderr.strip():
            out += ("\n[stderr]\n" + self.stderr)
        out = out.strip() or "(no output)"
        if len(out) > limit:
            out = out[:limit] + f"\n... [truncated {len(out) - limit} chars]"
        return f"exit={self.code}\n{out}"


@dataclass
class Target:
    host: str = field(default_factory=lambda: os.environ.get("QNX_TARGET_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("QNX_TARGET_PORT", "2222")))
    user: str = field(default_factory=lambda: os.environ.get("QNX_TARGET_USER", "root"))
    key: str | None = field(default_factory=lambda: os.environ.get("QNX_TARGET_KEY"))
    sdp_env: str | None = field(default_factory=lambda: os.environ.get("QNX_SDP_ENV"))
    arch: str = field(default_factory=lambda: os.environ.get("QNX_ARCH", "gcc_ntox86_64"))

    def _ssh_opts(self) -> list[str]:
        opts = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", "ConnectTimeout=8"]
        if self.key:
            opts += ["-i", self.key]
        return opts

    def run(self, command: str, timeout: int = 60) -> Result:
        argv = ["ssh", *self._ssh_opts(), "-p", str(self.port), f"{self.user}@{self.host}", command]
        return _exec(argv, timeout)

    def push(self, local: str, remote: str, timeout: int = 120) -> Result:
        argv = ["scp", *self._ssh_opts(), "-P", str(self.port), local, f"{self.user}@{self.host}:{remote}"]
        return _exec(argv, timeout)

    def pull(self, remote: str, local: str, timeout: int = 120) -> Result:
        argv = ["scp", *self._ssh_opts(), "-P", str(self.port), f"{self.user}@{self.host}:{remote}", local]
        return _exec(argv, timeout)

    def host_build(self, sources: list[str], output: str, flags: str = "", timeout: int = 300) -> Result:
        """Cross-compile with qcc from QNX SDP 8.0 on the host."""
        cmd = f"qcc -V{self.arch} {flags} -o {shlex.quote(output)} " + " ".join(shlex.quote(s) for s in sources)
        if self.sdp_env:
            cmd = f"source {shlex.quote(self.sdp_env)} >/dev/null && {cmd}"
        return _exec(["bash", "-lc", cmd], timeout)


def _exec(argv: list[str], timeout: int) -> Result:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return Result(p.returncode, p.stdout, p.stderr)
    except subprocess.TimeoutExpired as e:
        return Result(124, e.stdout or "", f"timeout after {timeout}s")
    except FileNotFoundError as e:
        return Result(127, "", str(e))


def make_target():
    """Real SSH target, or a canned one when QNX_MCP_MOCK=1 (try the tools without QNX installed)."""
    if os.environ.get("QNX_MCP_MOCK") == "1":
        from .mock import MockTarget
        return MockTarget()
    return Target()
