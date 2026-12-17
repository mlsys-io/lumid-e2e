"""Run the real `claude` CLI headless and parse its stream-json."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from . import streamjson as sj

CLAUDE = os.environ.get("CC_CLAUDE_BIN", "claude")


KEY_FILE = Path(os.environ.get("CC_ANTHROPIC_KEY_FILE", "/proj/claude.key"))


def anthropic_key() -> str:
    """API key for the claude subprocess: env first, else the operator's key file (read into memory only)."""
    k = os.environ.get("ANTHROPIC_API_KEY", "")
    if not k and KEY_FILE.is_file():
        k = KEY_FILE.read_text().strip()
    return k


def claude_version() -> str:
    return subprocess.run([CLAUDE, "--version"], capture_output=True, text=True).stdout.strip()


def build_cmd(prompt: str, mcp_config: Path, native_tools: str = "", extra_args: list[str] = ()) -> list[str]:
    cmd = [CLAUDE, "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--strict-mcp-config", "--mcp-config", str(mcp_config), "--no-session-persistence",
           "--setting-sources", "project", "--max-budget-usd", os.environ.get("CC_STEP_BUDGET_USD", "0.75")]
    if os.environ.get("CC_MODEL"):
        cmd += ["--model", os.environ["CC_MODEL"]]
    # MCP tools of server `lumid` are always allowed (headless: nothing can prompt). Native tools only as asked.
    allowed = ["mcp__lumid"] + (native_tools.split() if native_tools else [])
    cmd += ["--allowedTools", *allowed]
    if not native_tools:
        cmd += ["--disallowedTools", "Bash", "Edit", "Write", "NotebookEdit"]
    return cmd + list(extra_args)


def run_claude(prompt: str, mcp_config: Path, cwd: Path, env: dict, native_tools: str = "",
               timeout: int = 240, extra_args: list[str] = ()) -> tuple[sj.Stream, str, float]:
    """env must already hold the secrets the MCP config references (LUMID_PAT); claude also needs the real
    HOME for its login, so only git is isolated (GIT_CONFIG_GLOBAL), HOME is restored here."""
    if not shutil.which(CLAUDE):
        raise RuntimeError(f"{CLAUDE} not on PATH")
    e = dict(env)
    e["HOME"] = os.environ["HOME"]
    e.setdefault("LUMID_CLIENT", "claude-code-mcp")
    for k, v in os.environ.items():      # proxy/base-url/auth the operator's shell already uses for claude
        if k.startswith("ANTHROPIC_"):
            e[k] = v
    key = anthropic_key()
    if key:                       # direct API; the subscription login is bypassed
        e["ANTHROPIC_API_KEY"] = key
    elif "CLAUDE_CODE_OAUTH_TOKEN" in os.environ:
        e["CLAUDE_CODE_OAUTH_TOKEN"] = os.environ["CLAUDE_CODE_OAUTH_TOKEN"]
    if "XDG_CONFIG_HOME" in os.environ:
        e["XDG_CONFIG_HOME"] = os.environ["XDG_CONFIG_HOME"]
    t0 = time.time()
    p = subprocess.run(build_cmd(prompt, mcp_config, native_tools, extra_args), cwd=cwd, env=e,
                       capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return sj.parse(p.stdout), (p.stdout + "\n" + p.stderr), time.time() - t0
