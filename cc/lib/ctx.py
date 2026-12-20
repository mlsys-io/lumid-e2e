"""Gate context: fakes or live environment, an isolated git env, and step helpers."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import streamjson as sj
from .redact import Redactor
from .report import Report

HERE = Path(__file__).resolve().parent
STUB = HERE / "stub_mcp.py"
FAKES_ROOT = Path(os.environ.get("CC_FAKES_ROOT", "/proj/LumidOS-wt-cc-contracts"))
PAT_FILE = Path(os.environ.get("CC_PAT_FILE", str(Path.home() / ".lumid" / "e2e-cc.pat")))
G_BUDGET_S = 3.0


def _load(name: str, path: Path):
    """Import a fake by file path (the fakes' package name `tests` collides with this repo's tests/)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m          # dataclasses/annotations resolve through sys.modules
    spec.loader.exec_module(m)
    return m


class StepFail(Exception):
    pass


def git_env(home: Path, extra: dict | None = None) -> dict:
    """Environment for plain `git`: no access to the operator's gitconfig, credentials or HOME."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "LUMID_", "ANTHROPIC_"))}
    env.update(HOME=str(home), GIT_CONFIG_GLOBAL=str(home / ".gitconfig"), GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0", GIT_AUTHOR_NAME="cc-gate", GIT_AUTHOR_EMAIL="cc-gate@example.invalid",
               GIT_COMMITTER_NAME="cc-gate", GIT_COMMITTER_EMAIL="cc-gate@example.invalid")
    env.update(extra or {})
    return env


class Ctx:
    def __init__(self, gate: str, mode: str, outdir: Path):
        self.gate, self.mode, self.outdir = gate, mode, outdir
        self.red = Redactor()
        self.report = Report(f"gate{gate}", mode, self.red)
        self.tmp = Path(tempfile.mkdtemp(prefix=f"cc-gate{gate}-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.clone = self.tmp / "clone"
        self.calls_log = self.tmp / "stub-calls.jsonl"
        self.secrets_env: dict[str, str] = {}   # secret env passed to subprocesses (never argv)
        self._cleanups: list = []
        self.app = "demo-app"
        self.fail_fast = False
        from .claude_driver import anthropic_key
        self.red.add_secret(anthropic_key())
        for k, v in os.environ.items():
            if k.startswith("ANTHROPIC_") and ("KEY" in k or "TOKEN" in k):
                self.red.add_secret(v)

    # ---------- environment ----------
    def setup(self) -> None:
        (self.home / ".gitconfig").write_text("")
        (self.home / ".gitconfig").write_text(f"[init]\n\tdefaultBranch = main\n[credential]\n\thelper = store --file {self.home}/creds\n")
        if self.mode == "fakes":
            self._setup_fakes()
        else:
            self._setup_live()

    def _setup_fakes(self) -> None:
        identity_cc = _load("cc_fake_identity", FAKES_ROOT / "tests/fakes/identity_cc.py")
        FakeXpcloud = _load("cc_fake_xpcloud", FAKES_ROOT / "tests/fakes/xpcloud_git.py").FakeXpcloud
        self.identity_cc = identity_cc
        identity_cc.Handler.events.clear()
        self.ident = identity_cc.serve(0)
        self.ident_url = f"http://127.0.0.1:{self.ident.server_address[1]}"
        self.x = FakeXpcloud(self.tmp / "xroot", events_url=self.ident_url + "/api/v1/internal/xpio/events")
        self.x.create("demo", self.app)
        self.x.__enter__()
        self._cleanups += [lambda: self.x.__exit__(None, None, None), self.ident.shutdown]
        self.owner = "demo"
        base = f"http://x:fake-pat@127.0.0.1:{self.x.port}/"
        self.secrets_env["LUMID_PAT"] = "fake-pat-0000"
        self.red.add_secret("fake-pat-0000")
        with open(self.home / ".gitconfig", "a") as f:       # xp.io -> the fake, like DNS would
            f.write(f'[url "http://127.0.0.1:{self.x.port}/"]\n\tinsteadOf = https://xp.io/\n')
        self.clone_url = "https://xp.io/demo/demo-app.git"
        # seed: commit1 (the run's sha), commit2 (main head)
        seed = self.tmp / "seed"
        seed.mkdir()
        self.git("init", "-q", "-b", "main", cwd=seed)
        (seed / "workflows").mkdir()
        (seed / ".xpcloud.yaml").write_text("name: demo-app\nversion: 0.0.1\nkind: agent\n")
        (seed / "workflows" / "screen.yaml").write_text("# yaml-language-server: $schema=https://xp.io/schemas/app.v2.json\nsamples: 1\n")
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-qm", "v2 layout", cwd=seed)
        self.run_sha = self.git("rev-parse", "HEAD", cwd=seed).strip()
        (seed / "CLAUDE.md").write_text("How to work on demo-app: YAML via git, actions via MCP.\n")
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-qm", "add CLAUDE.md", cwd=seed)
        self.main_sha = self.git("rev-parse", "HEAD", cwd=seed).strip()
        self.git("push", "-q", "http://x:fake-pat@127.0.0.1:%d/demo/demo-app.git" % self.x.port, "main", cwd=seed)
        identity_cc.SHA = self.run_sha
        identity_cc.RUN["git"]["sha"] = self.run_sha
        self.identity_events = identity_cc.Handler.events
        self.mcp_config = self.tmp / "mcp.json"
        self.mcp_config.write_text(json.dumps({"mcpServers": {"lumid": {
            "command": sys.executable, "args": [str(STUB)],
            "env": {"STUB_IDENTITY_URL": self.ident_url, "STUB_CALL_LOG": str(self.calls_log)}}}}))
        self.pat = None

    def _setup_live(self) -> None:
        for v in ("CC_E2E_OWNER", "CC_E2E_APP"):
            if not os.environ.get(v):
                raise SystemExit(f"--live needs {v} (the e2e account's handle / its test app slug)")
        st = PAT_FILE.stat()
        if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise SystemExit(f"{PAT_FILE} must be mode 0600")
        pat = PAT_FILE.read_text().strip()      # held in memory only; goes to subprocess env, never argv/print
        self.red.add_secret(pat)
        self.secrets_env["LUMID_PAT"] = pat
        self.owner, self.app = os.environ["CC_E2E_OWNER"], os.environ["CC_E2E_APP"]
        self.clone_url = f"https://xp.io/{self.owner}/{self.app}.git"
        self.ident_url = os.environ.get("CC_BASE_URL", "https://lum.id")
        self.mcp_config = self.tmp / "mcp.json"   # holds ${LUMID_PAT}, expanded by claude from its env
        self.mcp_config.write_text(json.dumps({"mcpServers": {"lumid": {
            "type": "http", "url": os.environ.get("CC_MCP_URL", "https://lum.id/mcp/"),
            "headers": {"Authorization": "Bearer ${LUMID_PAT}"}}}}))
        self.git("config", "--global", "credential.https://xp.io.helper", f"store --file {self.home}/creds", cwd=self.tmp)
        subprocess.run(["git", "credential", "approve"], env=self.genv(), cwd=self.tmp, check=True,
                       input=f"protocol=https\nhost=xp.io\nusername=lumid\npassword={pat}\n\n", text=True)

    def teardown(self, keep: bool = False) -> None:
        for c in self._cleanups:
            try:
                c()
            except Exception:
                pass
        if not keep:
            shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- helpers ----------
    def genv(self, extra: dict | None = None) -> dict:
        return git_env(self.home, {**self.secrets_env, **(extra or {})})

    def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> str:
        p = subprocess.run(["git", *args], cwd=cwd or self.clone, env=self.genv(), capture_output=True, text=True)
        if check and p.returncode:
            raise StepFail(self.red(f"git {' '.join(args[:3])} failed rc={p.returncode}: {(p.stderr or p.stdout)[-400:]}"))
        return p.stdout if check else (p.stdout + p.stderr)

    def git_rc(self, *args: str, cwd: Path | None = None) -> tuple[int, str]:
        p = subprocess.run(["git", *args], cwd=cwd or self.clone, env=self.genv(), capture_output=True, text=True)
        return p.returncode, self.red(p.stdout + p.stderr)

    def ensure_clone(self) -> None:
        if not (self.clone / ".git").exists():
            self.git("clone", "-q", self.clone_url, str(self.clone), cwd=self.tmp)

    def resolve(self, ref: str) -> dict:
        """GET /api/v1/me/refs/resolve (contract section 7)."""
        h = {"Authorization": "Bearer " + self.secrets_env["LUMID_PAT"]} if self.mode == "live" else {}
        req = urllib.request.Request(f"{self.ident_url}/api/v1/me/refs/resolve?ref={urllib.parse.quote(ref)}", headers=h)
        return json.load(urllib.request.urlopen(req, timeout=15))

    def stub_calls(self) -> list[dict]:
        if self.mode != "fakes" or not self.calls_log.exists():
            return []
        return [json.loads(l) for l in self.calls_log.read_text().splitlines() if l.strip()]

    # ---------- steps ----------
    def step(self, name: str, fn) -> bool:
        """Run fn() -> (detail, excerpt) | None; any exception is a FAIL. Never raises."""
        t0 = time.time()
        try:
            r = fn() or ("", "")
            self.report.add(name, True, time.time() - t0, *r)
            ok = True
        except (sj.StreamAssertionError, StepFail, RuntimeError, AssertionError, OSError, subprocess.TimeoutExpired) as e:
            self.report.add(name, False, time.time() - t0, f"{type(e).__name__}: {e}"[:400], getattr(e, "excerpt", ""))
            ok = False
        last = self.report.steps[-1]
        print(self.red(f"  [{'PASS' if ok else 'FAIL'}] {name} ({last.secs:.1f}s){'' if ok else ' — ' + last.detail}"), flush=True)
        return ok

    def claude_step(self, name: str, prompt: str, *, tools: list[str] = (), forbid: list[str] = (),
                    inputs: list[dict] = (), text: list[str] = (), table: bool = False, hints: bool = False,
                    native: str = "", cwd: Path | None = None, after=None, timeout: int = 240,
                    extra_args: list[str] = ()) -> bool:
        from .claude_driver import run_claude

        def go():
            s, raw, secs = run_claude(prompt, self.mcp_config, cwd or self.clone, self.genv(), native_tools=native,
                                      timeout=timeout, extra_args=list(extra_args))
            self.saw(s)
            ex = "\n".join(self._excerpt(s)) or raw[-800:]
            try:
                sj.assert_session_ok(s)
                if tools:
                    sj.assert_tools_called(s, tools)
                sj.assert_tools_not_called(s, forbid)
                sj.assert_no_is_error(s)
                for i in inputs:
                    sj.assert_tool_input(s, **i)
                if text:
                    sj.assert_text_contains(s, *text)
                if table:
                    sj.assert_text_table(s)
                if hints:
                    sj.assert_next_step_hints(s)
                sj.assert_no_file_writing_mcp(s)
                sj.assert_no_secret_in_stream(s, list(self.secrets_env.values()))
                if after:
                    after(s)
            except (sj.StreamAssertionError, StepFail, AssertionError) as e:
                e.excerpt = ex
                raise
            cost = s.result.get("total_cost_usd")
            return (f"tools={sorted({sj.short(t.name) for t in s.tool_uses})} cost=${cost}" if cost is not None else "", ex)
        return self.step(name, go)

    def saw(self, s: sj.Stream) -> None:
        """Called with every claude session's stream before its checks (a subclass may count what it did)."""

    def skip(self, name: str, why: str) -> None:
        self.report.skip(name, why)
        print(self.red(f"  [SKIP] {name} — {why}"), flush=True)

    @staticmethod
    def _excerpt(s: sj.Stream) -> list[str]:
        out = []
        for t in s.tool_uses:
            out.append(f"> tool_use {t.name} {json.dumps(t.input)[:200]}")
        for r in s.tool_results:   # an error is kept whole: it is usually the reason the step failed
            out.append(f"< tool_result{' [isError]' if r.is_error else ''}: {r.text if r.is_error else r.text[:300]}")
        if s.assistant_text:
            out.append("assistant: " + s.assistant_text[:4000])
        return out
