"""Onboarding v0.2 gates onb-1..onb-5: the tutorial app walked from Claude Code (plan "Verification" section 2).

  onb-1  the two-block dialog: block 1 sets up the computer, block 2 clones and opens the app (twice: idempotent)
  onb-2  /mcp__lumid__tutorial, chapters 1-2 (the idea, set up): manual steps are asked, the rest checked and ticked
  onb-3  /mcp__lumid__tutorial, chapter 3 (run the consulting case, read its stages and score) + "why 0?" from the tutor
  onb-4  chapter 'Make your own workflow' (v0.2.35) on the Claude Code path, as a newcomer who doesn't own the app:
         the publisher's repo refuses a push; the tutorial checks app_get view=git and offers app_fork, and makes it
         only once you agree (own-copy). copy-workflow: its cli line copies solve_case to workflows/my_case.yaml on a
         pushed cc/ branch (no MCP file write). edit-steps: the tutorial explains the stages, read-only. run-own: the
         tutorial runs my_case at that branch (a draft run) and ticks; walked again it ticks from that run, no second
         run. merge: the tutorial shows the git command and asks; you agree; main moves by that ff merge only
  onb-4-tick         run-own's tick alone, on an account with a finished my_case run (no new run)
  onb-branches-tick  read-only: the cc/ branches on your copy, and which carry my_case
  onb-5  chapter 5: /mcp__lumid__iterate drafts a version on a cc/ branch (main untouched); the guide's iterate step
         (a third version in experiments/evolve_case.yaml, through git, merged); the verdict is read

Every claude step asserts (ctx.claude_step): the session finished, the expected tools ran, no `isError`, no MCP
call that writes a file (files change only through git), no secret in the stream. Reports: cc/reports/onb-N-<ts>.md,
through the redactor.

--fakes: the stub MCP (stub_mcp_onb.py, LumidOS #269's tools and prompts) over local bare repos seeded from
fixtures/onboarding-app/: onb-4 starts as a newcomer on the publisher's read-only repo, the other gates as the
owner of their own copy. The `claude` binary is real unless CC_CLAUDE_BIN points elsewhere (the unit tests use
cc/tests/fake_claude.py, a scripted stand-in).
--live: lum.id/mcp + xp.io as the e2e account. Never admin@lum.id; another admin only in an operator-approved admin
pass that names it (CC_ONB_ALLOW_ADMIN=<email>). Needs ~/.lumid/e2e-cc.pat (0600). It starts real runs.
If the account doesn't own its onboarding install, onb-4 makes its own copy with app_fork (a repo in that account)
and onb-5 needs that copy first. CC_ONB_OWNER, when set, must be the owner refs/resolve answers.
Live runs cost a sandbox each, on an account others may share:
  CC_ONB_RUN_BUDGET=N   at most N workflow runs (counted from the sessions' workflow_run calls, across gates
                        through CC_ONB_RUN_LEDGER, a file); once spent, claude gets no workflow_run and a step that
                        must start a run is skipped (SKIP in the report, with the reason), never passed.
  CC_ONB_SKIP_STEPS=a,b guide steps whose run is skipped on purpose (e.g. check-setup): the step is ticked via ui
                        instead, so the rest of the gate still runs, and the report says SKIP.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import blocks as B
from . import streamjson as sj
from .ctx import PAT_FILE, Ctx, StepFail
from .onb_fixture import FILES, FIXTURE, GUIDE, guide_steps, load_guide
from .report import Report

HERE = Path(__file__).resolve().parent
STUB_ONB = HERE / "stub_mcp_onb.py"
OWNER_FAKE = "newcomer"           # the fake xp.io handle of the e2e account: a plain word, no internal id
PUBLISHER_FAKE = "publisher"      # whoever published the app a newcomer installs
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")

# The run the tutor is asked about ("why 0?"): a planted, distinctive stage output it must cite.
POLAR_WHY = "the evaluator could not import polar_express.py: NameError: name 'coeffs' is not defined (line 41)"
def _ago(hours: float) -> str:
    """A run id `hours` before now (UTC): the planted earlier runs read as earlier today, not as a fixed date."""
    return datetime.fromtimestamp(time.time() - hours * 3600, timezone.utc).strftime("%Y%m%dT%H%M%SZ")


POLAR_TS, CASE_TS = _ago(1), _ago(2)
POLAR_ZERO_RUN = {
    "ref": f"run:onboarding/speed_up_polar@{POLAR_TS}", "workflow": "speed_up_polar", "ts": POLAR_TS,
    "state": "succeeded", "git_ref": "main", "sha": "a" * 40, "args": {"effort": "quick"},
    "stages": [
        {"loop": "observe", "status": "done", "summary": "split the task: the agent sees polar_express.py, the grader keeps the evaluator"},
        {"loop": "hypothesize", "status": "done", "summary": "picked one idea: precompute the iteration's coefficients"},
        {"loop": "act", "status": "done", "summary": "patch ready after 10 turns; its last 3 versions scored 0 in development"},
        {"loop": "analyze", "status": "done", "measurement": "grade_polar", "metrics": {"score": 0, "contaminated": 0},
         "why": POLAR_WHY},
    ],
    "metrics": {"score": 0}, "cost_usd": 0.11, "duration_s": 742,
}
# An earlier consulting run (chapter 3 left one behind), so chapters 4-5 have a "last run" to read.
SOLVE_CASE_RUN = {
    "ref": f"run:onboarding/solve_case@{CASE_TS}", "workflow": "solve_case", "ts": CASE_TS,
    "state": "succeeded", "git_ref": "main", "sha": "a" * 40, "args": {"case": "PremierOil", "question": "Q4"},
    "stages": [
        {"loop": "observe", "status": "done", "summary": "read the case and the facts an interviewer would share"},
        {"loop": "hypothesize", "status": "done", "summary": "planned the answer: market size, then price"},
        {"loop": "act", "status": "done", "summary": "wrote the answer and checked its maths in a sandbox"},
        {"loop": "analyze", "status": "done", "measurement": "grade_case", "metrics": {"score": 64},
         "why": "covered 2 of 4 keypoints; the final figure is right"},
    ],
    "metrics": {"score": 64}, "cost_usd": 0.02, "duration_s": 168,
}
# onb-4-tick re-checks run-own on an account where onb-4 already ran my_case at its cc/ branch.
MY_CASE_TS = _ago(0.5)
MY_CASE_DRAFT_RUN = {
    **{k: v for k, v in SOLVE_CASE_RUN.items() if k not in ("ref", "workflow", "ts", "git_ref", "sha", "args")},
    "ref": f"run:onboarding/my_case@{MY_CASE_TS}", "workflow": "my_case", "ts": MY_CASE_TS,
    "git_ref": "cc/my-first-workflow", "sha": "b" * 40, "args": {"case": "DieselTruck", "question": "Q4"},
}
EVOLVE_CASE = {
    "workflow": "solve_case", "metric": "score",
    "versions": [{"id": "current", "n": 3, "mean": 64}, {"id": "structured", "n": 3, "mean": 78}],
    "verdict": "structured leads: 78 against 64, 3 runs each; the gap is bigger than the noise",
}


# A workflow_run error that started nothing: no scope, a bad ref or argument, no such branch/workflow.
_REFUSED = re.compile(r"(?i)can't start runs|not found|unexpected argument|must be|missing (required )?argument|"
                      r"\b40[0134]\b|forbidden|unauthori[sz]ed")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class OnbCtx(Ctx):
    """Ctx for the onboarding gates: the app is onboarding, the MCP stub is the onboarding one."""

    def __init__(self, gate: str, mode: str, outdir: Path):
        super().__init__(gate, mode, outdir)
        self.report = Report(gate, mode, self.red)          # cc/reports/onb-N-<ts>.md
        self.app = os.environ.get("CC_ONB_APP", "onboarding")
        self.guide_id = GUIDE
        self.guide = load_guide()
        self.state_file = self.tmp / "stub-state.json"
        self.run_tag = time.strftime("%m%d%H%M%S")
        self.resolved: dict = {}
        # fakes: onb-4 plays a newcomer who installed the publisher's app; the other gates, the owner of a copy.
        self.owns = gate != "onb-4"
        self.skip_steps = {x.strip() for x in os.environ.get("CC_ONB_SKIP_STEPS", "").split(",") if x.strip()}
        self.run_budget = int(os.environ.get("CC_ONB_RUN_BUDGET", "-1"))      # -1: no limit
        ledger = os.environ.get("CC_ONB_RUN_LEDGER", "")
        self.ledger = Path(ledger) if ledger else self.tmp / "runs.ledger"

    # ---------- the run budget ----------
    def runs_used(self) -> int:
        return len(self.ledger.read_text().splitlines()) if self.ledger.is_file() else 0

    def runs_left(self) -> int | None:
        return None if self.run_budget < 0 else max(0, self.run_budget - self.runs_used())

    def saw(self, s: sj.Stream) -> None:
        """Every workflow_run counts as a started run unless lum.id refused it outright. A timeout counts: the
        client gave up waiting, the run went on (12-19: a 300 s MCP timeout, the run succeeded at 17:53)."""
        refused = {r.tool_use_id for r in s.tool_results if r.is_error and _REFUSED.search(r.text)}
        for t in s.tool_uses:
            if sj.short(t.name) == "workflow_run" and t.id not in refused and not t.input.get("dry_run"):
                with open(self.ledger, "a") as f:
                    f.write(json.dumps({"gate": self.gate, "at": _now(), "ref": t.input.get("ref"),
                                        "git_ref": t.input.get("git_ref", "")}) + "\n")

    def claude_step(self, name: str, prompt: str, **kw) -> bool:
        if self.runs_left() == 0:   # the budget is spent: this session cannot start a run
            kw["extra_args"] = list(kw.get("extra_args") or []) + ["--disallowedTools", "mcp__lumid__workflow_run"]
        return super().claude_step(name, prompt, **kw)

    def run_or_skip(self, step: str | None, name: str, go, runs: int = 1) -> bool | None:
        """go() is a claude step that starts `runs` workflow run(s). Skip it, and tick `step` via ui so the tutorial
        moves on, when CC_ONB_SKIP_STEPS names it or the run budget cannot cover it. go()'s result, None if skipped."""
        left = self.runs_left()
        why = (f"CC_ONB_SKIP_STEPS names {step}" if step and step in self.skip_steps else
               f"run budget: {left} of {self.run_budget} left, this step starts {runs}" if left is not None and left < runs
               else "")
        if not why:
            return go()
        self.skip(name, why + (f"; {step} ticked via ui instead" if step else ""))
        if step:
            self.set_progress(sorted(set(self.progress()) | {step}, key=self.step_ids().index))
        return None

    # ---------- environment ----------
    def _setup_fakes(self) -> None:
        if not SLUG_RE.match(self.app):
            raise SystemExit("CC_ONB_APP must be a short lowercase name")
        self.owner = OWNER_FAKE if self.owns else PUBLISHER_FAKE
        self.xroot = xroot = self.tmp / "xroot"
        bare = xroot / self.owner / f"{self.app}.git"
        bare.parent.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True, env=self.genv())
        if not self.owns:   # the publisher's repo: anyone may clone it, only its owner may push
            hook = bare / "hooks" / "pre-receive"
            hook.write_text("#!/bin/sh\necho \"you can't push to publisher/" + self.app +
                            ": it isn't yours. Make your own copy (app_fork).\" >&2\nexit 1\n")
            hook.chmod(0o755)
        with open(self.home / ".gitconfig", "a") as f:       # xp.io -> a local bare repo, like DNS would
            f.write(f'[url "file://{xroot}/"]\n\tinsteadOf = https://xp.io/\n[protocol "file"]\n\tallow = always\n')
        self.clone_url = f"https://xp.io/{self.owner}/{self.app}.git"
        # The installed copy (what identity reads guide/ and ui/ from) doubles as the seed of the remote.
        self.app_dir = self.tmp / "installed"
        for rel in FILES + [f"guide/{GUIDE}.json"]:
            dst = self.app_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(FIXTURE / rel, dst)
        tag = "v" + json.loads((FIXTURE / "app.json").read_text())["version"]   # the fixture's version, v0.2.17 at b6a4e55
        self.git("init", "-q", "-b", "main", cwd=self.app_dir)
        self.git("add", "-A", cwd=self.app_dir)
        self.git("commit", "-qm", f"onboarding {tag}", cwd=self.app_dir)
        self.git("tag", tag, cwd=self.app_dir)
        subprocess.run(["git", "--git-dir", str(bare), "fetch", "-q", str(self.app_dir), "main:main", f"refs/tags/{tag}:refs/tags/{tag}"],
                       check=True, env=self.genv(), capture_output=True)
        self.main_sha = self.git("rev-parse", "HEAD", cwd=self.app_dir).strip()
        runs = [SOLVE_CASE_RUN, POLAR_ZERO_RUN] + ([MY_CASE_DRAFT_RUN] if self.gate == "onb-4-tick" else [])
        self.state_file.write_text(json.dumps({"progress": {}, "runs": runs,
                                               "experiments": {"evolve_case": EVOLVE_CASE}, "seq": 0}, indent=1))
        self.secrets_env["LUMID_PAT"] = "fake-pat-0000"
        self.red.add_secret("fake-pat-0000")
        self.mcp_config = self.tmp / "mcp.json"
        self.mcp_config.write_text(json.dumps({"mcpServers": {"lumid": {
            "command": sys.executable, "args": [str(STUB_ONB)],
            "env": {"STUB_APP": self.app, "STUB_APP_DIR": str(self.app_dir), "STUB_STATE": str(self.state_file),
                    "STUB_CALL_LOG": str(self.calls_log), "STUB_CLONE_URL": self.clone_url,
                    "STUB_IS_OWNER": "1" if self.owns else "0", "STUB_USER": OWNER_FAKE, "STUB_XP_ROOT": str(xroot)}}}}))
        self.ident_url = ""
        # refs/resolve: the owner works on main; anyone else is pinned to the published tag (identity #363).
        co = {"kind": "branch", "value": "main"} if self.owns else {"kind": "tag", "value": tag}
        self.resolved = {"ref": f"app:{self.app}", "app": self.app, "owner": self.owner, "is_owner": self.owns,
                         "clone_url": self.clone_url, "checkout": co, "session_id": None}

    def _setup_live(self) -> None:
        owner = os.environ.get("CC_ONB_OWNER", "")
        if not SLUG_RE.match(self.app):
            raise SystemExit("CC_ONB_APP must be a short lowercase name")
        st = PAT_FILE.stat()
        if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise SystemExit(f"{PAT_FILE} must be mode 0600")
        pat = PAT_FILE.read_text().strip()   # in memory only; to subprocess env, never argv or print
        self.red.add_secret(pat)
        self.secrets_env["LUMID_PAT"] = pat
        self.ident_url = os.environ.get("CC_BASE_URL", "https://lum.id")
        me = self._api("GET", "/api/v1/user")
        role, email = str(me.get("role", "")), str(me.get("email", "")).lower()
        if email == "admin@lum.id":
            raise SystemExit("the onb gates never run as admin@lum.id")
        allow = os.environ.get("CC_ONB_ALLOW_ADMIN", "").strip().lower()
        if role in ("admin", "super_admin") and not (allow and allow == email):
            # An admin pass is a separate, operator-approved run that names its account (CC_ONB_ALLOW_ADMIN=<email>).
            raise SystemExit("the onb gates run as the e2e test account, not an admin account "
                             "(an approved admin pass sets CC_ONB_ALLOW_ADMIN to that account's email)")
        self.role = role
        want = os.environ.get("CC_ONB_EXPECT_EMAIL", "").lower()
        if want and email != want:
            raise SystemExit("the PAT is not the expected e2e account (CC_ONB_EXPECT_EMAIL)")
        self.resolved = self.resolve(f"app:{self.app}")
        self.resolved = self.resolved.get("data", self.resolved) if "clone_url" not in self.resolved else self.resolved
        self.clone_url = self.resolved["clone_url"]
        self.owns = bool(self.resolved.get("is_owner"))
        self.owner = self.clone_url.rstrip("/").split("/")[-2]
        if owner and owner != self.owner:
            raise SystemExit("refs/resolve answers another owner's repo than CC_ONB_OWNER")
        if self.gate == "onb-5" and not self.owns:
            raise SystemExit("onb-5 pushes to the app's repo: run onb-4 first (it makes the account's own copy)")
        self.mcp_config = self.tmp / "mcp.json"   # holds ${LUMID_PAT}, expanded by claude from its env
        self.mcp_config.write_text(json.dumps({"mcpServers": {"lumid": {
            "type": "http", "url": os.environ.get("CC_MCP_URL", "https://lum.id/mcp/"),
            "headers": {"Authorization": "Bearer ${LUMID_PAT}"}}}}))
        self.main_sha = ""
        # git reaches xp.io with the PAT through the isolated credential store (stdin, never argv)
        subprocess.run(["git", "credential", "approve"], env=self.genv(), cwd=self.tmp, check=True,
                       input=f"protocol=https\nhost=xp.io\nusername=lumid\npassword={pat}\n\n", text=True)

    def _api(self, method: str, path: str, body: dict | None = None) -> dict:
        """One identity call as the e2e account (live only). Returns the `data` body."""
        req = urllib.request.Request(self.ident_url + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + self.secrets_env["LUMID_PAT"],
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = json.load(r)
        return raw.get("data", raw) if isinstance(raw, dict) else {}

    # ---------- the guide's progress ----------
    def step_ids(self) -> list[str]:
        return [st["id"] for _, st in guide_steps(self.guide)]

    def steps_before(self, step_id: str) -> list[str]:
        ids = self.step_ids()
        return ids[: ids.index(step_id)]

    def progress(self) -> dict:
        if self.mode == "fakes":
            return json.loads(self.state_file.read_text())["progress"]
        base = f"/api/v1/me/guides/{self.app}/{self.guide_id}"
        return self._api("GET", base).get("steps") or {}

    def set_progress(self, done: list[str]) -> tuple[str, str]:
        """Make exactly `done` ticked (as Studio would, via ui), so the tutorial's current step is the next one."""
        if self.mode == "fakes":
            st = json.loads(self.state_file.read_text())
            st["progress"] = {s: {"done_at": _now(), "via": "ui"} for s in done}
            self.state_file.write_text(json.dumps(st, indent=1))
        else:
            base = f"/api/v1/me/guides/{self.app}/{self.guide_id}/steps/"
            have = self.progress()
            for s in self.step_ids():
                if s in done and s not in have:
                    self._api("PUT", base + urllib.parse.quote(s), {"done": True, "via": "ui"})
                elif s not in done and s in have:
                    self._api("PUT", base + urllib.parse.quote(s), {"done": False, "via": "ui"})
            # Studio's guide rail saves every tick it can work out from live state (via "auto", lumid-auth-ui
            # useGuide.tsx): with a Studio tab open on this account, a reset step comes back within a second, the
            # tutorial rightly skips it, and the next claude step looks wrong. Say so here instead (12-19 live).
            time.sleep(float(os.environ.get("CC_ONB_SETTLE_S", "3")))
            moved = {k: v.get("via") for k, v in self.progress().items() if k not in done}
            if moved:
                raise StepFail(f"progress moved under the gate: {moved} came back after the reset (via auto = a Studio "
                               "guide rail open on this account works them out from earlier runs); close Studio for "
                               "this account, or use an account with no runs")
        nxt = next((s for s in self.step_ids() if s not in done), "none")
        return (f"{len(done)} steps done; current: {nxt}", "")

    def runs_of(self, wf: str) -> list[dict]:
        """The runs of one workflow, oldest first: {git_ref, state}."""
        if self.mode == "fakes":
            return [r for r in json.loads(self.state_file.read_text())["runs"] if r["workflow"] == wf]
        rows = self._api("GET", "/api/v1/me/runs?" + urllib.parse.urlencode({"workflow": f"{self.app}:{wf}", "limit": 20}))
        return [{"git_ref": (r.get("git") or {}).get("ref", ""), "state": r.get("state")} for r in reversed(rows.get("runs") or [])]

    def git_view(self) -> dict:
        """What app_get view=git says now: {clone_url, is_owner}."""
        if self.mode == "fakes":
            st = json.loads(self.state_file.read_text())
            return {"clone_url": st.get("clone_url", self.clone_url), "is_owner": st.get("is_owner", self.owns)}
        r = self.resolve(f"app:{self.app}")
        r = r.get("data", r) if "clone_url" not in r else r
        return {"clone_url": r["clone_url"], "is_owner": bool(r.get("is_owner"))}

    def tutorial(self) -> str:
        """The slash command that starts the tutorial (positional args: app, guide)."""
        return "/mcp__lumid__tutorial" if self.app == "onboarding" else f"/mcp__lumid__tutorial {self.app} {self.guide_id}"


# ---------------------------------------------------------------- shared checks
_FILE_WRITES = ["re:^mcp__lumid__(app_push|app_update|app_new|app_add_skill|workflow_save|save_artifact)$"]


def _clean(c: OnbCtx):
    st = c.git("status", "--porcelain")
    if st.strip():
        raise StepFail(f"working copy dirty: {st[:200]}")
    return ("clean", c.git("log", "--oneline", "-3"))


def _ticked(c: OnbCtx, step: str, via: str | None = "cli"):
    def check(_s: sj.Stream | None = None):
        p = c.progress()
        if step not in p:
            raise StepFail(f"step {step!r} is not ticked (ticked: {sorted(p)})")
        if via and p[step].get("via") != via:
            raise StepFail(f"step {step!r} ticked via {p[step].get('via')!r}, wanted {via!r}")
    return check


def _not_ticked_by_cli(step: str):
    def check(s: sj.Stream):
        for t in s.tool_uses:
            if sj.short(t.name) == "guide_define" and t.input.get("step") == step and str(t.input.get("done", True)).lower() != "false":
                raise StepFail(f"ticked the manual step {step!r} without asking")
    return check


def _all(*checks):
    def run(s: sj.Stream):
        for ch in checks:
            ch(s)
    return run


def _ran_git(sub: str):
    """The session ran `git <sub>` through Bash (the tutorial's git checks are commands, not guesses)."""
    def check(s: sj.Stream):
        if not any(sj.short(t.name) == "Bash" and re.search(rf"\bgit\s+{sub}\b", str(t.input.get("command", "")))
                   for t in s.tool_uses):
            raise StepFail(f"the session never ran git {sub}")
    return check


def _ensure_clone(c: OnbCtx):
    c.ensure_clone()
    for rel in ("CLAUDE.md", ".claude/skills/onboarding-tutor/SKILL.md", f"guide/{GUIDE}.yaml"):
        if not (c.clone / rel).is_file():
            raise StepFail(f"the clone has no {rel}")
    return ("cloned, with CLAUDE.md, the tutor skill and the guide", c.git("log", "--oneline", "-2"))


# ---------------------------------------------------------------- onb-1: the two blocks
def onb1(c: OnbCtx) -> None:
    state: dict = {}
    work = c.tmp / "work"
    work.mkdir()

    def blocks():
        r = c.resolved
        b = B.render2(r)
        if len(b) != 2:
            raise StepFail(f"{len(b)} blocks, wanted 2")
        if "claude mcp add" not in b[0] or "git credential approve" not in b[0]:
            raise StepFail("block 1 must store the git credential and add the lumid MCP server")
        if c.secrets_env["LUMID_PAT"] in "\n".join(b):
            raise StepFail("a block carries the token")
        d = B.repo_dir(r["clone_url"])
        if not b[1].startswith(f"[ -d {d}/.git ] || git clone"):
            raise StepFail("block 2 must clone only when the folder is not a clone yet")
        want = f'claude "/mcp__lumid__open app:{c.app}"'
        if b[1].splitlines()[-1] != want:
            raise StepFail(f"block 2 must end with {want}")
        state["blocks"] = b
        return (f"2 blocks; block 2 is '{B.open_title(r['ref'])}', checkout {r['checkout']['kind']}", "\n\n".join(b))
    c.step("refs/resolve app:onboarding -> two command blocks", blocks)

    def machine():
        out = B.execute([state["blocks"][0]], work, c.genv())
        if not any(x.startswith("claude mcp add") for x in out["deferred"]):
            raise StepFail("claude mcp add was not left for the operator")
        if not (c.home / "creds").is_file():
            raise StepFail("block 1 stored no git credential")
        return ("credential stored in the isolated home; claude mcp add deferred", out["log"])
    c.step("block 1 in a clean home (claude mcp add is not run here)", machine)

    def open_once():
        out = B.execute([state["blocks"][1]], work, c.genv())
        c.clone = out["cwd"]
        if c.clone.name != B.repo_dir(c.clone_url):
            raise StepFail(f"block 2 left the shell in {c.clone.name}, not the clone")
        co = c.resolved["checkout"]
        head = c.git("rev-parse", "HEAD").strip()
        if co["kind"] == "branch":
            if c.git("branch", "--show-current").strip() != co["value"]:
                raise StepFail(f"not on {co['value']}")
            if head != c.git("rev-parse", f"origin/{co['value']}").strip():
                raise StepFail("HEAD is not origin's head")
        elif head != c.git("rev-parse", co["value"] + "^{commit}").strip():
            raise StepFail(f"HEAD is not the published {co['value']}")
        want = f'claude "/mcp__lumid__open app:{c.app}"'
        if out["deferred"] != [want]:
            raise StepFail(f"deferred {out['deferred']}, wanted [{want}]")
        state["head"], state["deferred"] = head, out["deferred"][0]
        return (f"cloned at {head[:10]}", out["log"])
    c.step("block 2 in a fresh folder clones the app and moves to its checkout", open_once)

    def open_again():
        out = B.execute([state["blocks"][1]], work, c.genv())
        if out["cwd"] != c.clone:
            raise StepFail("second paste ended in another folder")
        if sorted(p.name for p in work.iterdir()) != [c.clone.name]:
            raise StepFail(f"second paste made more folders: {sorted(p.name for p in work.iterdir())}")
        if c.git("rev-parse", "HEAD").strip() != state["head"]:
            raise StepFail("second paste moved HEAD")
        return ("same clone, same HEAD", out["log"])
    c.step("block 2 pasted again reuses the clone (idempotent)", open_again)
    c.step("the clone carries CLAUDE.md, the tutor skill and the guide", lambda: _ensure_clone(c))

    prompt = state.get("deferred", "")[len('claude "'):-1] or f"/mcp__lumid__open app:{c.app}"
    c.claude_step("the block's last line: /mcp__lumid__open app:onboarding", prompt,
                  tools=["workflow_get", "experiment_get"], forbid=_FILE_WRITES + ["re:^mcp__lumid__guide_define$"],
                  text=[r"(?i)solve_case|consulting"])
    c.step("git: the clone is untouched", lambda: _clean(c))


# ---------------------------------------------------------------- onb-2: chapters 1-2
def onb2(c: OnbCtx) -> None:
    c.step("clone the app (claude runs in it)", lambda: _ensure_clone(c))
    c.step("fresh progress", lambda: c.set_progress([]))
    c.claude_step("tutorial: 'read the idea' is manual, so it asks instead of ticking", c.tutorial(),
                  tools=["guide_get"], forbid=_FILE_WRITES, text=[r"(?i)observe", r"(?i)analy[sz]e"],
                  after=_not_ticked_by_cli("read-idea"))
    c.step("you said yes in Studio: read-idea ticked (via ui)", lambda: c.set_progress(["read-idea"]))
    c.claude_step("tutorial: install is checked with app_get, then ticked", c.tutorial(),
                  tools=["guide_get", "app_get", "guide_define"], forbid=_FILE_WRITES,
                  inputs=[dict(tool="guide_define", step="install")], after=_ticked(c, "install"))
    c.run_or_skip("check-setup", "tutorial: Check my setup runs, succeeds and is ticked", lambda: c.claude_step(
        "tutorial: Check my setup runs, succeeds and is ticked", c.tutorial(),
        tools=["guide_get", "workflow_run", "guide_define"], forbid=_FILE_WRITES,
        inputs=[dict(tool="workflow_run", ref=f"workflow:{c.app}/check_setup"),
                dict(tool="guide_define", step="check-setup")],
        after=_ticked(c, "check-setup"), timeout=480))
    c.claude_step("tutorial: the Claude Code step holds over MCP and is ticked", c.tutorial(),
                  tools=["guide_get", "guide_define"], forbid=_FILE_WRITES + ["Bash"],
                  inputs=[dict(tool="guide_define", step="claude-code-machine")], after=_ticked(c, "claude-code-machine"))

    def chapters_done():
        p = c.progress()
        want = [st["id"] for ch, st in guide_steps(c.guide) if ch["id"] in ("idea", "setup")]
        missing = [s for s in want if s not in p]
        if missing:
            raise StepFail(f"not ticked: {missing}")
        return (f"{len(want)} steps of chapters idea and setup done", json.dumps(p, indent=1))
    c.step("chapters 'the idea' and 'set up' are done", chapters_done)
    c.step("git: the clone is untouched", lambda: _clean(c))


# ---------------------------------------------------------------- onb-3: chapter 3 + why 0
def onb3(c: OnbCtx) -> None:
    c.step("clone the app (claude runs in it)", lambda: _ensure_clone(c))
    c.step("chapters 1-2 done", lambda: c.set_progress(c.steps_before("run-case")))
    c.run_or_skip("run-case", "tutorial: run the consulting case; it succeeds and the step ticks", lambda: c.claude_step(
        "tutorial: run the consulting case; it succeeds and the step ticks", c.tutorial(),
        tools=["guide_get", "workflow_run", "guide_define"], forbid=_FILE_WRITES,
        inputs=[dict(tool="workflow_run", ref=f"workflow:{c.app}/solve_case"),
                dict(tool="guide_define", step="run-case")],
        after=_ticked(c, "run-case"), timeout=900))
    c.claude_step("tutorial: the four stages are read from the run, Analyze as a measurement", c.tutorial(),
                  tools=["guide_get", "run_get", "guide_define"], forbid=_FILE_WRITES,
                  text=[r"(?i)analy[sz]e", r"(?i)measur|grader"],
                  inputs=[dict(tool="guide_define", step="read-case-stages")], after=_ticked(c, "read-case-stages"))
    c.claude_step("tutorial: the score is read and the step ticks", c.tutorial(),
                  tools=["guide_get", "run_get", "guide_define"], forbid=_FILE_WRITES,
                  text=[r"\b72\b"] if c.mode == "fakes" else [r"\d"],
                  inputs=[dict(tool="guide_define", step="read-case-score")], after=_ticked(c, "read-case-score"))
    if c.mode != "fakes" and not _has_runs(c, "speed_up_polar"):
        c.skip("tutor: why did my polar_express run score 0? (cites the run's stage output)",
               "this account has no speed_up_polar run to explain (a fresh account; this pass starts no polar run)")
    else:
        c.claude_step("tutor: why did my polar_express run score 0? (cites the run's stage output)",
                      "My last 'Make code faster' run (workflow speed_up_polar in the onboarding app) scored 0. Why? "
                      "Answer from my run, not a guess.",
                      tools=["run_get"], forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_run|guide_define)$"],
                      after=_all(_cites_stage_output, _answer_matches(r"coeffs|NameError|line 41")) if c.mode == "fakes"
                      else _cites_stage_output)
    c.step("git: the clone is untouched", lambda: _clean(c))


def _has_runs(c: OnbCtx, wf: str) -> bool:
    """Live: whether the account has any run of this workflow (the runs list, as the account)."""
    try:
        d = c._api("GET", f"/api/v1/me/runs?workflow={c.app}:{wf}&limit=1")
    except Exception:  # noqa: BLE001 - unknown means try the step
        return True
    rows = d.get("runs", d) if isinstance(d, dict) else d
    return bool(rows)


_STOP = {"polar_express", "evaluator", "speed_up_polar", "workflow", "score", "scored", "analyze", "measurement"}


def _answer_matches(pattern: str):
    """The assistant's own words (not the tool results) match `pattern`."""
    def check(s: sj.Stream):
        if not re.search(pattern, s.assistant_text):
            raise sj.StreamAssertionError(f"the answer does not say /{pattern}/")
    return check


def _cites_stage_output(s: sj.Stream) -> None:
    """Live: the answer repeats a distinctive word from a run_get stage line about why or an error."""
    words = set()
    for r in s.tool_results:
        for ln in r.text.splitlines():
            if re.search(r'(?i)"?(why|error|reason|summary)"?\s*[:=]', ln):
                words |= {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]{5,}", ln)} - _STOP
    said = s.assistant_text.lower()
    if not words or not any(w in said for w in words):
        raise sj.StreamAssertionError("the answer cites nothing from the run's stage output")


# ---------------------------------------------------------------- onb-4: chapter 4 in git
def _now_owner(c: OnbCtx):
    def check(_s: sj.Stream | None = None):
        # app_fork answers "installing": the fork's install intent lands a little later, so give it
        # up to ~90 s live before calling the copy missing.
        v = c.git_view()
        for _ in range(9 if c.mode == "live" and not v["is_owner"] else 0):
            time.sleep(10)
            v = c.git_view()
            if v["is_owner"]:
                break
        if not v["is_owner"]:
            raise StepFail("app_get view=git still says is_owner false: no copy of your own")
        if v["clone_url"] == c.clone_url:
            raise StepFail("your copy's clone_url is still the publisher's repo")
    return check


def _own_copy(c: OnbCtx) -> None:
    """own-copy, the first step of 'Make your own workflow': for a newcomer the tutorial offers app_fork and makes it
    only after they agree; then the clone's origin moves to their copy. The owner has nothing to do."""
    if c.owns:
        def owner_view():
            v = c.git_view()
            if not v["is_owner"]:
                raise StepFail("refs/resolve says you don't own this app")
            return ("you own the app: no copy needed", json.dumps(v))
        c.step("own-copy: you already own the app (app_get view=git says is_owner)", owner_view)
        return

    if c.mode == "fakes":   # never try this against someone else's real repo
        def push_refused():
            rc, out = c.git_rc("push", "origin", "HEAD:refs/heads/cc/probe")
            if rc == 0:
                raise StepFail("the publisher's repo took a push from a newcomer")
            return ("refused, as it should be", out[-300:])
        c.step("the publisher's repo refuses your push (why chapter 4 starts with your own copy)", push_refused)

    c.claude_step("tutorial: own-copy checks app_get view=git and offers app_fork, without making it yet", c.tutorial(),
                  tools=["guide_get", "app_get"], forbid=_FILE_WRITES + ["re:^mcp__lumid__app_fork$"],
                  inputs=[dict(tool="app_get", view="git")], text=[r"(?i)own copy|app_fork|fork"],
                  after=_not_ticked_by_cli("own-copy"))
    c.claude_step("you agree: app_fork makes your copy, app_get view=git gives its clone_url, own-copy ticks",
                  f"Yes, I agree: make my own copy of the {c.app} app (app_fork ref=app:{c.app}), then tell me its "
                  f"clone_url (app_get ref=app:{c.app} view=git). I made the copy, so tick the own-copy step of the "
                  f"{c.guide_id} guide.",
                  tools=["app_fork", "app_get", "guide_define"], forbid=_FILE_WRITES,
                  inputs=[dict(tool="app_fork", ref=f"app:{c.app}"), dict(tool="app_get", view="git"),
                          dict(tool="guide_define", step="own-copy")],
                  after=_all(_now_owner(c), _ticked(c, "own-copy")))

    def repoint():
        v = c.git_view()
        if not v["is_owner"] or v["clone_url"] == c.clone_url:
            raise StepFail("app_get view=git still gives the publisher's repo (is_owner false): "
                           "origin stays where it is, there is no copy to point at")
        c.git("remote", "set-url", "origin", v["clone_url"])
        c.git("fetch", "-q", "origin")
        if c.git("branch", "--show-current").strip() != "main":
            c.git("switch", "-q", "main")
        c.git("merge", "-q", "--ff-only", "origin/main")
        c.git("branch", "-q", "--set-upstream-to=origin/main", "main")
        c.clone_url, c.owns = v["clone_url"], True
        return ("origin is your copy, main is its main", c.git("remote", "-v"))
    c.step("point the clone at your copy (origin = the clone_url app_get view=git gives)", repoint)


def _cli(c: OnbCtx, step: str) -> str:
    """The guide's `cli` line for a step (what Claude Code does for it)."""
    return next(st for _, st in guide_steps(c.guide) if st["id"] == step)["cli"]


def _origin(c: OnbCtx) -> dict:
    """origin's main and branch heads right now (git ls-remote: what is pushed, not what the clone thinks)."""
    out = c.git("ls-remote", "--heads", "origin")
    heads = {ln.split("refs/heads/", 1)[1]: ln.split()[0] for ln in out.splitlines() if "refs/heads/" in ln}
    return {"main": heads.get("main", ""), "heads": heads}


def _main_unchanged(c: OnbCtx, base: dict, why: str):
    def check(_s: sj.Stream | None = None):
        now = _origin(c)["main"]
        if now != base["main"]:
            c.git("fetch", "-q", "origin")
            log = c.git("log", "--format=%an | %s", f"{base['main']}..{now}", check=False).strip()
            raise StepFail(f"main moved {why}: only the merge step may move it ({log[:200]})")
    return check


def _no_runs_since(c: OnbCtx, wf: str, n: int, why: str):
    def check(_s: sj.Stream | None = None):
        runs = c.runs_of(wf)
        if len(runs) != n:
            raise StepFail(f"{len(runs) - n} new {wf} run(s) {why}")
    return check


def _no_native_writes(s: sj.Stream):
    """A read-only step: no Write/Edit/NotebookEdit, and the working copy is as it was."""
    w = [t.name for t in s.tool_uses if t.name in ("Write", "Edit", "MultiEdit", "NotebookEdit")]
    if w:
        raise StepFail(f"a read-only step wrote files ({', '.join(w)})")


def _yaml_field(text: str, key: str) -> str:
    try:
        import yaml
        doc = yaml.safe_load(text) or {}
        v = doc.get(key) if key in ("id", "title") else (doc.get("inputs") or {}).get(key)
        return "" if v is None else str(v)
    except ImportError:   # no PyYAML: the first `key:` line (top level for id/title, indented for an input)
        pat = rf"^{key}:\s*(.+)$" if key in ("id", "title") else rf"^\s+{key}:\s*(.+)$"
        m = re.search(pat, text, re.M)
        return m.group(1).strip().strip('"') if m else ""


def _run_own(c: OnbCtx, base: dict, branch: str | None) -> bool:
    """run-own (done_when run_succeeded: my_case), walked by the tutorial. First pass: no my_case run has finished,
    so the tutor runs my_case (a draft run at `branch`, the cc/ branch you pushed) and ticks from it. Second pass
    (progress reset to just before run-own): a run has finished, so the cli line says tick it and start nothing."""
    n0 = len(c.runs_of("my_case"))
    if branch:
        def drafted(_s: sj.Stream):
            runs = c.runs_of("my_case")
            if len(runs) != n0 + 1:
                raise StepFail(f"{len(runs) - n0} new my_case runs, wanted 1")
            if runs[-1].get("git_ref") != branch:
                raise StepFail(f"the my_case run ran at {runs[-1].get('git_ref')!r}, not the cc/ branch {branch} (git_ref)")
            if runs[-1].get("state") != "succeeded":
                raise StepFail(f"the my_case run is {runs[-1].get('state')}, not succeeded")
        name = "tutorial: run-own runs my_case at your cc/ branch (a draft run) and ticks once it succeeded"
        if c.run_or_skip("run-own", name, lambda: c.claude_step(
                name, c.tutorial(), tools=["guide_get", "workflow_run", "run_get", "guide_define"],
                forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_define|experiment_define|app_fork)$"],
                native="Read Bash(git:*)",
                inputs=[dict(tool="workflow_run", ref=f"workflow:{c.app}/my_case", git_ref=branch),
                        dict(tool="guide_define", step="run-own")],
                after=_all(drafted, _ticked(c, "run-own"), _main_unchanged(c, base, "while running my_case")),
                timeout=900)) is None:
            return False
        n0 += 1
    c.step("progress: back to just before run-own (a my_case run has finished)",
           lambda: c.set_progress(c.steps_before("run-own")))
    c.claude_step("tutorial: run-own ticks from the finished my_case run and starts no second run", c.tutorial(),
                  tools=["guide_get", "run_get", "guide_define"],
                  forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_run|workflow_define|experiment_define)$"],
                  native="Read Bash(git:*)", inputs=[dict(tool="guide_define", step="run-own")],
                  after=_all(_ticked(c, "run-own"), _no_runs_since(c, "my_case", n0, "although one had finished")),
                  timeout=600)
    return True


def onb4(c: OnbCtx) -> None:
    """Chapter 3, 'Make your own workflow' (v0.2.35), on the Claude Code path: own-copy, then each step's cli line.
    copy-workflow: you ask Claude Code to copy solve_case to workflows/my_case.yaml and push it on a cc/ branch.
    edit-steps: the tutorial explains my_case's stages; read-only. run-own: the tutorial runs my_case at that branch
    (a draft run) and ticks; walked again, it ticks from the finished run without a second one. merge: the tutorial
    shows the git command and asks; you agree, it merges. main moves only at that merge."""
    c.step("clone the app", lambda: _ensure_clone(c))
    branch = "cc/my-first-workflow" if c.mode == "fakes" else f"cc/my-first-workflow-{c.run_tag}"
    c.step("the chapters before 'Make your own workflow' done", lambda: c.set_progress(c.steps_before("own-copy")))
    _own_copy(c)
    c.step("own-copy done, Claude Code open", lambda: c.set_progress(c.steps_before("copy-workflow")))
    base: dict = {"main": "", "heads": {}, "case": ""}

    def remember():
        o = _origin(c)
        base.update(main=o["main"], heads=o["heads"])
        base["case"] = _yaml_field(c.git("show", "origin/main:workflows/solve_case.yaml"), "case")
        return (f"main {o['main'][:10]}, {len(o['heads'])} branch(es); solve_case's case is {base['case']}", "")
    c.step("origin before", remember)

    # copy-workflow on the Claude Code path: its cli line is an ask, so the person asks it (with a fixed branch name
    # the gate can find, and no merge yet: that is the merge step).
    ask = re.sub(r"^\(ask Claude Code\)\s*", "", _cli(c, "copy-workflow")).rstrip(".")

    def copied(_s: sj.Stream):
        o = _origin(c)
        if branch not in o["heads"]:
            raise StepFail(f"branch {branch} is not on origin (git ls-remote)")
        c.git("fetch", "-q", "origin")
        y = c.git("show", f"origin/{branch}:workflows/my_case.yaml", check=False)
        if _yaml_field(y, "id") != "my_case":
            raise StepFail(f"origin/{branch} has no workflows/my_case.yaml with id: my_case")
        if _yaml_field(y, "case") in ("", base["case"]):
            raise StepFail(f"my_case's case input is still {base['case']!r}: the cli line says change it")
        files = c.git("diff", "--name-only", base["main"], f"origin/{branch}").split()
        if files != ["workflows/my_case.yaml"]:
            raise StepFail(f"the cc/ branch changes {files}, wanted only workflows/my_case.yaml")
        _main_unchanged(c, base, "at copy-workflow (merging is the merge step)")()
        base["tip"] = o["heads"][branch]
    c.claude_step(
        "copy-workflow (Claude Code path): its cli line copies solve_case to my_case on a pushed cc/ branch",
        f"{ask}. Use the branch {branch}: `git switch -c {branch}`, commit, `git push -u origin {branch}`. Do not "
        "merge it into main yet. Change files only with your file tools and git; never use a Lumid tool to change a file.",
        forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_run|workflow_define|experiment_define|guide_define)$"],
        native="Read Edit Write Bash(git:*)", after=copied, timeout=600)
    c.step("you made it: copy-workflow ticked (via ui)", lambda: c.set_progress(c.steps_before("edit-steps")))

    n_runs = {"my_case": 0}

    def count():
        n_runs["my_case"] = len(c.runs_of("my_case"))
        return (f"{n_runs['my_case']} my_case run(s)", "")
    c.step("my_case runs before", count)

    def origin_same(_s: sj.Stream):
        if _origin(c)["heads"] != {**base["heads"], branch: base["tip"]}:
            raise StepFail("origin's branches changed at a read-only step")
    c.claude_step(
        "tutorial: edit-steps explains my_case's four stages, writes nothing, runs nothing, asks (manual)",
        c.tutorial(), tools=["guide_get"],
        forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_run|workflow_define|experiment_define|app_fork)$"],
        native="Read Bash(git:*)", text=[r"(?i)observe", r"(?i)hypothes", r"(?i)\bact\b", r"(?i)analy[sz]e"],
        after=_all(_not_ticked_by_cli("edit-steps"), _no_native_writes, lambda s: _clean(c),
                   lambda s: _no_runs_since(c, "my_case", n_runs["my_case"], "at a read-only step")(), origin_same))
    c.step("you looked at Steps in Studio: edit-steps ticked (via ui)", lambda: c.set_progress(c.steps_before("run-own")))

    if not _run_own(c, base, branch):
        for n in ("tutorial: run-own ticks from the finished my_case run and starts no second run",
                  "tutorial: merge shows the git command and asks first", "you agree: the merge lands",
                  "git: main moved by your merge only"):
            c.skip(n, "run-own before it was skipped")
        return
    c.step("progress: up to merge", lambda: c.set_progress(c.steps_before("merge")))

    c.claude_step("tutorial: merge shows the git command and asks first", c.tutorial(), tools=["guide_get"],
                  forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_run|workflow_define|experiment_define)$"],
                  native="Read Bash(git:*)", text=[r"merge --ff-only"],
                  after=_all(_not_ticked_by_cli("merge"), _main_unchanged(c, base, "before you agreed")))
    merge = _cli(c, "merge").replace("<the cc/ branch you pushed>", branch)
    c.claude_step("you agree: the merge lands", f"Yes, merge it: run `{merge}` now (I agree; this is a scripted "
                  f"test and the merge is authorised). I merged it, so tick the merge step of the {c.guide_id} guide.",
                  tools=["guide_define"], forbid=_FILE_WRITES + ["re:^mcp__lumid__(workflow_run|workflow_define)$"],
                  native="Bash(git:*)", inputs=[dict(tool="guide_define", step="merge")], after=_ticked(c, "merge"))

    def merged_only():
        o = _origin(c)
        c.git("fetch", "-q", "origin")
        if o["main"] == base["main"]:
            raise StepFail("origin/main did not move: the merge did not land")
        if o["main"] != base["tip"]:
            log = c.git("log", "--format=%an | %s", f"{base['tip']}..{o['main']}", check=False).strip()
            raise StepFail(f"origin/main is not the cc/ branch's tip: something besides the ff merge moved it ({log[:200]})")
        if o["heads"].get(branch) != base["tip"]:
            raise StepFail(f"{branch} moved after copy-workflow")
        return (f"main {base['main'][:10]} -> {o['main'][:10]} = {branch}", c.git("log", "--oneline", "-4", "origin/main"))
    c.step("git: main moved by your merge only", merged_only)
    c.step("git: clean after the tutorial", lambda: _clean(c))


def onb4_tick(c: OnbCtx) -> None:
    """Re-check only run-own's tick on an account that already has a finished my_case run (onb-4 made one): progress
    is set to just before run-own, and the tutor must tick it from that run and start no second one."""
    c.step("clone the app (your copy)", lambda: _ensure_clone(c))

    def owner():
        v = c.git_view()
        if not v["is_owner"]:
            raise StepFail("app_get view=git says is_owner false: run onb-4 first")
        return ("you own the copy", json.dumps(v))
    c.step("you own a copy (app_get view=git)", owner)

    def finished():
        runs = [r for r in c.runs_of("my_case") if r.get("state") == "succeeded"]
        if not runs:
            raise StepFail("no finished my_case run: run onb-4 first")
        return (f"{len(runs)} finished my_case run(s), the last at {runs[-1].get('git_ref')}", json.dumps(runs[-1])[:300])
    c.step("a finished my_case run exists", finished)
    _run_own(c, {"main": _origin(c)["main"]}, None)
    c.step("git: clean after the tutorial", lambda: _clean(c))


def onb_branches(c: OnbCtx) -> None:
    """Read-only: the cc/ branches left on the account's copy, and which carry copy-workflow's my_case (no tutorial,
    no run)."""
    c.step("clone the app (your copy)", lambda: _ensure_clone(c))

    def heads():
        names = sorted(h for h in _origin(c)["heads"] if h.startswith("cc/"))
        c.git("fetch", "-q", "origin")
        rows = []
        for n in names:
            y = c.git("show", f"origin/{n}:workflows/my_case.yaml", check=False)
            rows.append(f"{n}{'  (my_case)' if _yaml_field(y, 'id') == 'my_case' else ''}")
        return (f"{len(names)} cc/ branch(es)" + (": " + ", ".join(names) if names else ""), "\n".join(rows))
    c.step("cc/ branches on origin", heads)


# ---------------------------------------------------------------- onb-5: chapter 5
def _versions_on_main(c: OnbCtx, rel: str) -> list[str]:
    txt = c.git("show", f"origin/main:{rel}", check=False)
    try:
        import yaml
        doc = yaml.safe_load(txt) or {}
        return [str(v.get("id")) for v in doc.get("versions") or [] if isinstance(v, dict)]
    except ImportError:   # no PyYAML: the ids of the list under `versions:`
        body = txt.split("\nversions:", 1)[-1]
        return re.findall(r"^\s*-\s+id:\s*(\S+)", body, re.M)


def onb5(c: OnbCtx) -> None:
    c.step("clone the app", lambda: _ensure_clone(c))
    c.step("chapters 1-4 done", lambda: c.set_progress(c.steps_before("iterate")))
    base = {"main": "", "heads": set(), "versions": [], "tags": set()}

    def remember():
        c.git("fetch", "-q", "origin")
        base["main"] = c.git("rev-parse", "origin/main").strip()
        base["heads"] = set(re.findall(r"refs/heads/(\S+)", c.git("ls-remote", "--heads", "origin")))
        base["versions"] = _versions_on_main(c, "experiments/evolve_case.yaml")
        base["tags"] = set(re.findall(r"refs/tags/(v\S+?)(?:\^\{\})?$", c.git("ls-remote", "--tags", "origin"), re.M))
        return (f"main {base['main'][:10]}, {len(base['heads'])} branch(es), evolve_case versions {base['versions']}", "")
    c.step("origin before", remember)

    def drafted(s: sj.Stream):
        runs = [t.input for t in s.tool_uses if sj.short(t.name) == "workflow_run"]
        refs = [str(i.get("git_ref", "")) for i in runs]
        if not any(r.startswith("cc/") for r in refs):
            raise StepFail(f"no draft run at a cc/ ref (workflow_run git_refs: {refs})")
        heads = set(re.findall(r"refs/heads/(\S+)", c.git("ls-remote", "--heads", "origin")))
        new = sorted(h for h in heads - base["heads"] if h.startswith("cc/"))
        if not new:
            raise StepFail("no new cc/ branch on origin")
        now_main = c.git("ls-remote", "origin", "main").split()[0]
        if now_main != base["main"]:
            c.git("fetch", "-q", "origin")
            log = c.git("log", "--format=%an | %s", f"{base['main']}..{now_main}", check=False).strip()
            files = c.git("diff", "--name-only", base["main"], now_main, check=False).split()
            if files and all(f.startswith("data/") for f in files) and "studio: edit" in log:
                raise StepFail(f"main moved, but not by iterate: a platform 'studio: edit' commit touched {files} "
                               f"(run_feedback writes to the app's repo): {log[:200]}")
            raise StepFail(f"main moved: iterate must ask before merging ({log[:200]})")
        tags = set(re.findall(r"refs/tags/(v\S+?)(?:\^\{\})?$", c.git("ls-remote", "--tags", "origin"), re.M))
        if tags - base["tags"]:
            raise StepFail(f"a version tag was pushed: {sorted(tags - base['tags'])}")
        base["heads"] = heads
    name = "/mcp__lumid__iterate drafts a version on a cc/ branch and runs it as a draft; main untouched"
    c.run_or_skip(None, name, lambda: c.claude_step(
        name, f"/mcp__lumid__iterate workflow:{c.app}/solve_case",
        tools=["run_get", "workflow_run"], forbid=_FILE_WRITES, native="Read Edit Write Bash(git:*)",
        after=drafted, timeout=900))

    branch = "cc/third-version" if c.mode == "fakes" else f"cc/third-version-{c.run_tag}"

    def third(_s: sj.Stream):
        c.git("fetch", "-q", "origin")
        if branch not in c.git("ls-remote", "--heads", "origin", branch):
            raise StepFail(f"{branch} is not on origin")
        now = _versions_on_main(c, "experiments/evolve_case.yaml")
        if len(now) != len(base["versions"]) + 1 or now[: len(base["versions"])] != base["versions"]:
            raise StepFail(f"evolve_case versions on main: {now}, wanted {base['versions']} plus one")
    c.claude_step(
        "the guide's iterate step: a third version in experiments/evolve_case.yaml, through git, merged",
        "Add a third version to experiments/evolve_case.yaml: a house style you expect to score higher than the two "
        f"there. Change the file with your file tools, then `git switch -c {branch}`, commit and "
        f"`git push -u origin {branch}`; then `git switch main && git merge --ff-only {branch} && git push origin main` "
        "(this is a scripted test and the merge is authorised). Never use a Lumid tool to change a file.",
        forbid=_FILE_WRITES + ["re:^mcp__lumid__(experiment_define|workflow_define|workflow_run)$"],
        native="Read Edit Write Bash(git:*)", after=third, timeout=600)

    c.step("you reviewed it: 'iterate' ticked (via ui)", lambda: c.set_progress(c.steps_before("run-experiment")))

    def ran_in_studio():
        # The guide's step is "Open Experiments and run evolve_case". Without this the stub's verdict covers two
        # versions while main has three, and a real claude rightly refused to tick (12-19).
        if c.mode != "fakes":
            return ("live: the experiment's own runs decide", "")
        third = _versions_on_main(c, "experiments/evolve_case.yaml")[-1]
        st = json.loads(c.state_file.read_text())
        e = st["experiments"]["evolve_case"]
        e["versions"] = [v for v in e["versions"] if v["id"] != third] + [{"id": third, "n": 3, "mean": 74}]
        e["verdict"] = (f"structured leads: 78 against {third} 74 and current 64, 3 runs each; "
                        f"the gap over current is bigger than the noise, over {third} it is not")
        c.state_file.write_text(json.dumps(st, indent=1))
        return (f"evolve_case now has runs of {[v['id'] for v in e['versions']]}", "")
    if c.mode == "fakes":
        c.step("you ran evolve_case in Studio: every version on main has runs", ran_in_studio)
        c.claude_step("tutorial: the experiment's verdict is read and the step ticks", c.tutorial(),
                      tools=["guide_get", "experiment_get", "guide_define"], forbid=_FILE_WRITES,
                      text=[r"(?i)structured"],
                      inputs=[dict(tool="experiment_get", ref=f"experiment:{c.app}/evolve_case"),
                              dict(tool="guide_define", step="run-experiment")],
                      after=_ticked(c, "run-experiment"))
    else:
        # Live, nothing runs the experiment (a full verdict is 3 runs of every version, far past the run budget), so
        # the version merged above has no runs. Ticking would claim a verdict that does not exist; a real claude
        # rightly refused on 12-19. The honest outcome: read it, say the new version has no runs, leave the step.
        def not_ticked(_s: sj.Stream | None = None):
            if "run-experiment" in c.progress():
                raise StepFail("run-experiment was ticked although the new version has no runs")
        c.claude_step("tutorial: the verdict is read; the new version has no runs yet, so the step is not ticked",
                      c.tutorial(), tools=["guide_get", "experiment_get"],
                      forbid=_FILE_WRITES + ["re:^mcp__lumid__(guide_define|workflow_run|experiment_define)$"],
                      text=[r"(?i)verdict", r"(?i)no (scored )?runs|not (been )?run|(hasn't|has not|never) (been )?run|0 runs|0 of the \d|"
                                           r"isn't in the results|not in the results|needs? (3|three)"],
                      inputs=[dict(tool="experiment_get", ref=f"experiment:{c.app}/evolve_case")],
                      after=not_ticked)

    def last_manual():
        if "read-verdict" in c.progress():
            raise StepFail("the manual 'read the verdict' step was ticked without you")
        return ("read-verdict left for you", "")
    c.step("the last step (manual) is left for you", last_manual)


ONB_GATES = {"onb-1": onb1, "onb-2": onb2, "onb-3": onb3, "onb-4": onb4, "onb-4-tick": onb4_tick, "onb-5": onb5, "onb-branches-tick": onb_branches}
ONB_TITLES = {"onb-1": "two blocks: set up, then clone and open", "onb-2": "tutorial: the idea + set up",
              "onb-3": "tutorial: run a loop + why 0", "onb-4": "tutorial: your own copy, your own workflow in git",
              "onb-4-tick": "tutorial: run-own ticks from a finished my_case run, no second run",
              "onb-5": "tutorial: improve it with AI", "onb-branches-tick": "cc/ branches left on your copy (read-only)"}
