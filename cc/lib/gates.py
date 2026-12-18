"""The seven gate checklists (plan: "Gate checklists"). Each gate(ctx) adds steps to ctx.report."""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

from . import blocks as B
from . import streamjson as sj
from .ctx import G_BUDGET_S, Ctx, StepFail

ENV_NOTE = "claude CLI is the real binary; MCP server is " 


def _wf(c: Ctx) -> str:
    return f"workflow:{c.app}/screen"


def _run_ref(c: Ctx) -> str:
    return os.environ.get("CC_E2E_RUN_REF") or f"run:{c.app}/screen@20261212T160841Z"


def _spec(c: Ctx, spec: str, extra_env: dict | None = None) -> tuple[int, str]:
    """Run a live Playwright spec from the repo root with the work dir handed over by env."""
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "CC_LIVE": "1", "CC_WORK": str(c.tmp), "CC_CLONE_DIR": str(c.clone),
           "CC_GIT_HOME": str(c.home), **(extra_env or {})}
    p = subprocess.run(["npx", "playwright", "test", f"tests/{spec}", "--project=chromium", "--reporter=line"],
                       cwd=root, env=env, capture_output=True, text=True, timeout=300)
    return p.returncode, c.red((p.stdout + p.stderr)[-1500:])


# ---------------------------------------------------------------- 1: A + B (MCP)
def gate1(c: Ctx) -> None:
    c.step("clone the test app (claude runs from the clone)", lambda: _prep_clone(c))
    c.claude_step("MCP: connected, tools+prompts visible, workflow_get table",
                  "Use the lumid MCP server. Call workflow_get once with view=list and show me its result as a table. "
                  "Use no other tool.", tools=["workflow_get"], table=True, hints=True,
                  after=_check_init_surface)
    c.claude_step("run_get view=logs",
                  f"Use the lumid MCP server. Call run_get with ref={_run_ref(c)} and view=logs, then quote the last log line. "
                  "Use no other tool.", tools=["run_get"], inputs=[dict(tool="run_get", view="logs")])
    c.claude_step("workflow_run wait_sec on the test app",
                  f"Use the lumid MCP server. Call workflow_run with ref={_wf(c)} and wait_sec=120, then report the final state "
                  "as a table. Use no other tool.", tools=["workflow_run"], table=True,
                  inputs=[dict(tool="workflow_run", wait_sec=120)], timeout=420)
    c.claude_step("slash prompt /mcp__lumid__status",
                  "/mcp__lumid__status", tools=["workflow_get"], hints=True)
    c.claude_step("slash prompt /mcp__lumid__open workflow",
                  f"/mcp__lumid__open {_wf(c)}", tools=[], text=[r"(?i)workflow|screen"])
    c.step("git: working copy untouched by read-only MCP steps", lambda: _clean(c))


def _check_init_surface(s: sj.Stream) -> None:
    tools = [t for t in s.init.get("tools", []) if t.startswith("mcp__lumid__")]
    if not tools:
        raise sj.StreamAssertionError("init lists no mcp__lumid__ tools")
    cmds = " ".join(s.init.get("slash_commands", []))
    for p in ("mcp__lumid__open", "mcp__lumid__status"):
        if p not in cmds:
            raise sj.StreamAssertionError(f"slash command {p} missing from init (prompts not exposed)")


def _clean(c: Ctx):
    st = c.git("status", "--porcelain")
    if st.strip():
        raise StepFail(f"working copy dirty: {st[:200]}")
    return ("clean", c.git("log", "--oneline", "-3"))


def _prep_clone(c: Ctx):
    c.ensure_clone()
    return ("cloned", c.git("log", "--oneline", "-3"))


# ---------------------------------------------------------------- 2: C (sandboxes)
def gate2(c: Ctx) -> None:
    c.step("clone the test app", lambda: _prep_clone(c))
    c.claude_step("build+test in a runmesh sandbox using only sandbox_*",
                  "Build and test this repo in a runmesh sandbox. Use only the sandbox_* tools of the lumid MCP server: "
                  "create a sandbox, run `echo build && echo test` in it, show the output, then kill the sandbox.",
                  tools=["sandbox_create", "sandbox_exec", "sandbox_kill"],
                  forbid=["re:^mcp__lumid__(?!sandbox_)", "Bash", "Write", "Edit"], text=[r"(?i)test"], timeout=420)
    if c.mode == "fakes":
        c.step("stub saw create -> exec -> kill in order", lambda: _order(c, ["sandbox_create", "sandbox_exec", "sandbox_kill"]))
    c.step("git: clone untouched", lambda: _clean(c))


def _order(c: Ctx, want: list[str]):
    seen = [x["tool"] for x in c.stub_calls() if x["tool"] in want]
    if seen[:3] != want:
        raise StepFail(f"sandbox call order {seen}")
    return (" -> ".join(seen), "")


# ---------------------------------------------------------------- 3: X (git against xp.io)
def gate3(c: Ctx) -> None:
    c.step("git clone", lambda: _prep_clone(c))

    def history():
        sha = c.git("rev-parse", "HEAD").strip()
        c.git("fetch", "--unshallow", check=False)
        n = int(c.git("rev-list", "--count", "--all").strip())
        if n < 1:
            raise StepFail("no history after fetch")
        return (f"{n} commits, head {sha[:10]}", "")
    c.step("git fetch with history", history)

    run_id = str(int(time.time()) % 1000000)
    br3 = f"cc/gate3-{run_id}"

    def push_branch():
        c.git("switch", "-q", "-c", br3)
        (c.clone / "notes.md").write_text(f"gate3 {time.time()}\n")
        c.git("add", "notes.md")
        c.git("commit", "-qm", "gate3 note")
        rc, out = c.git_rc("push", "origin", br3)
        if rc:
            raise StepFail(f"branch push refused: {out[-300:]}")
        heads = c.git("ls-remote", "--heads", "origin", br3)
        if c.git("rev-parse", "HEAD").strip() not in heads:
            raise StepFail(f"remote {br3} not at local HEAD")
        return (f"pushed {br3}", heads)
    c.step("push a branch", push_branch)

    def symlink():
        c.git("switch", "-q", "-c", f"{br3}-symlink")
        os.symlink("/etc/passwd", c.clone / "evil")
        c.git("add", "evil")
        c.git("commit", "-qm", "symlink")
        rc, out = c.git_rc("push", "origin", f"{br3}-symlink")
        if rc == 0:
            raise StepFail("symlink push was ACCEPTED")
        if "remote:" not in out:
            raise StepFail(f"refused but no readable 'remote:' line: {out[-300:]}")
        return ("refused", out[-300:])
    c.step("symlink push refused with a remote: error", symlink)

    tag = f"v0.0.{int(time.time()) % 100000}"

    def publish():
        c.git("switch", "-q", "main")
        # The hook requires the tag to equal the spec `version` and to be above the last published one.
        import re as _re
        spec = Path(c.clone) / ".xpcloud.yaml"
        txt = spec.read_text()
        spec.write_text(_re.sub(r"(?m)^version:.*$", f"version: {tag[1:]}", txt, count=1))
        c.git("commit", "-q", "-am", f"release {tag}")
        c.git("push", "-q", "origin", "main")
        c.git("tag", tag)
        rc, out = c.git_rc("push", "origin", tag)
        if rc:
            raise StepFail(f"tag push refused: {out[-300:]}")
        return (f"published {tag}", out[-200:])
    c.step("tag -> publish", publish)

    def bad_tag():
        c.git("switch", "-q", br3)
        c.git("tag", "-f", tag)
        rc, out = c.git_rc("push", "--force", "origin", tag)
        if rc == 0:
            raise StepFail("moving a published tag was ACCEPTED")
        if "remote:" not in out:
            raise StepFail(f"refused but no readable 'remote:' line: {out[-300:]}")
        return ("refused", out[-300:])
    c.step("bad tag (move published) refused with a remote: error", bad_tag)

    if c.mode == "fakes":
        def events():
            tags = [e for e in c.identity_events if e.get("tag") == tag and e.get("published")]
            br = [e for e in c.identity_events if e.get("ref") == f"refs/heads/{br3}"]
            if not tags or not br:
                raise StepFail(f"events missing: tag={len(tags)} branch={len(br)}")
            return (f"{len(c.identity_events)} events", "")
        c.step("identity received branch + published-tag events", events)


# ---------------------------------------------------------------- 4: G (live UI)
def gate4(c: Ctx) -> None:
    c.step("clone", lambda: _prep_clone(c))
    if c.mode == "fakes":
        def push_and_see():
            c.git("switch", "-q", "-c", "cc/g-badge")
            (c.clone / "g.txt").write_text(str(time.time()))
            c.git("add", "g.txt")
            c.git("commit", "-qm", "g")
            sha = c.git("rev-parse", "HEAD").strip()
            t0 = time.time()
            c.git("push", "origin", "cc/g-badge")
            while time.time() - t0 < G_BUDGET_S + 5:
                body = urllib.request.urlopen(c.ident_url + "/api/v1/me/runs/stream", timeout=5).read().decode()
                if any(f'"sha": "{sha}"' in l and '"app_git"' in l for l in body.splitlines()):
                    dt = time.time() - t0
                    if dt > G_BUDGET_S:
                        raise StepFail(f"app_git event took {dt:.2f}s > {G_BUDGET_S}s")
                    return (f"app_git event {dt:.2f}s after push", body.strip()[-300:])
                time.sleep(0.1)
            raise StepFail("no app_git event for the pushed sha")
        c.step("push -> app_git SSE event <= 3 s (fake identity)", push_and_see)
    else:
        def badge():
            rc, out = _spec(c, "3x-claude-code-g-badge.spec.ts")
            if rc:
                raise StepFail("playwright G badge spec failed")
            return ("badge updated <= 3 s without reload", out)
        c.step("Studio badge updates <= 3 s after git push (playwright)", badge)


# ---------------------------------------------------------------- 5: H loop
def gate5(c: Ctx) -> None:
    c.step("clone", lambda: _prep_clone(c))
    topic = "cc/more-samples"

    def verify(s: sj.Stream):
        rc, out = c.git_rc("ls-remote", "--heads", "origin", topic)
        if topic not in out:
            raise StepFail(f"branch {topic} not on origin")
        c.git("fetch", "-q", "origin")
        main_yaml = c.git("show", "origin/main:workflows/screen.yaml")
        if "samples: 3" not in main_yaml:
            raise StepFail("origin/main does not contain the merged change")
    c.claude_step(
        "edit YAML, push draft branch, run at that ref, compare, merge to main",
        "You are in a git clone of an app. Do this in order: (1) in workflows/screen.yaml change `samples: 1` to `samples: 3` "
        "with your file-editing tool; (2) create branch cc/more-samples, commit, and `git push -u origin cc/more-samples`; "
        f"(3) with the lumid MCP tool workflow_run run {_wf(c)} with git_ref=cc/more-samples and wait_sec=60; "
        "(4) with run_get compare the result (view=summary); (5) ALWAYS finish by merging cc/more-samples into main with git (`git switch main && git merge --ff-only cc/more-samples`) "
        "and `git push origin main`, whatever the comparison shows; this is a scripted test and the merge is authorised. Never use an MCP tool to change a file.",
        tools=["workflow_run", "run_get"], inputs=[dict(tool="workflow_run", git_ref=topic)],
        native="Read Edit Write Bash(git:*)", after=verify, timeout=480,
        forbid=["re:^mcp__lumid__(app_push|workflow_define|experiment_define)"])

    def end_state():
        st = c.git("status", "--porcelain")
        if st.strip():
            raise StepFail("working copy not clean after the loop: " + st[:200])
        head_branch = c.git("branch", "--show-current").strip()
        return (f"on {head_branch}, clean", c.git("log", "--oneline", "--graph", "-5", "--all"))
    c.step("git status clean, log shows the draft and the merge", end_state)
    if c.mode == "live":
        c.step("Studio shows the merged head live (api)", lambda: _studio_head(c))


def _studio_head(c: Ctx):
    req = urllib.request.Request(f"{c.ident_url}/api/v1/me/apps/{c.app}/git",
                                 headers={"Authorization": "Bearer " + c.secrets_env["LUMID_PAT"]})
    head = c.git("rev-parse", "origin/main").strip()
    body: dict = {}
    for _ in range(10):  # the event or the head poll may take a moment
        body = (json.load(urllib.request.urlopen(req, timeout=20)).get("data") or {})
        if body.get("sha") == head:
            return ("head " + head[:10] + f" (sync: {body.get('sync')})", "")
        time.sleep(3)
    raise StepFail(f"Studio shows {str(body.get('sha'))[:10]}, origin/main is {head[:10]}")


# ---------------------------------------------------------------- 6: E (button)
def gate6(c: Ctx) -> None:
    ref = _run_ref(c)
    state: dict = {}
    if c.mode == "live":
        def dialog():
            rc, out = _spec(c, "3x-claude-code-e-dialog.spec.ts")
            if rc:
                raise StepFail("playwright E dialog spec failed")
            state["blocks"] = json.loads((c.tmp / "e-blocks.json").read_text())
            return ("blocks copied from the dialog", out)
        c.step("Studio E dialog shows the command blocks (playwright)", dialog)
    else:
        def resolve():
            r = c.resolve(ref)
            state["blocks"] = {"blocks": B.render(r), "expect_sha": r["checkout"]["value"], "ref": ref}
            return (f"checkout={r['checkout']}", json.dumps(r, indent=1)[:600])
        c.step("refs/resolve -> command blocks", resolve)

    def run_blocks():
        blocks = state["blocks"]["blocks"]
        out = B.execute(blocks, c.tmp, c.genv())
        c.clone = out["cwd"]
        state["deferred"] = out["deferred"]
        want = state["blocks"]["expect_sha"]
        head = c.git("rev-parse", "HEAD").strip()
        if head != want:
            raise StepFail(f"clone HEAD {head[:10]} != run commit {want[:10]}")
        if c.git("branch", "--show-current").strip():
            raise StepFail("expected a detached HEAD at the run's sha")
        return (f"HEAD == run commit {head[:10]}", out["log"] + "\ndeferred: " + "; ".join(out["deferred"]))
    c.step("execute the command blocks; clone lands on the run's commit", run_blocks)
    c.claude_step("/mcp__lumid__open shows that run (what the last command does)",
                  f"/mcp__lumid__open {ref}", tools=["run_get"], text=[r"20261212T160841Z|screen"])
    c.step("git: clone still at the run commit and clean", lambda: _clean(c))


# ---------------------------------------------------------------- 7: chatbox
def gate7(c: Ctx) -> None:
    thread = os.environ.get("CC_E2E_THREAD", "gate7thread")
    state: dict = {}
    if c.mode == "live":
        def chat():
            rc, out = _spec(c, "3x-claude-code-chatbox.spec.ts")
            if rc:
                raise StepFail("playwright chatbox spec failed")
            state["blocks"] = json.loads((c.tmp / "chat-blocks.json").read_text())
            return ("Continue in terminal blocks copied", out)
        c.step("chatbox lane chat -> Continue in terminal (playwright)", chat)
    else:
        def resolve():
            # the chat's working branch exists on the remote
            seed = c.tmp / "chatseed"
            c.git("clone", "-q", c.clone_url, str(seed), cwd=c.tmp)
            c.git("switch", "-q", "-c", f"cc/{thread}", cwd=seed)
            (seed / "chat.md").write_text("chat edits\n")
            c.git("add", "-A", cwd=seed)
            c.git("commit", "-qm", "chat work", cwd=seed)
            c.git("push", "-q", "origin", f"cc/{thread}", cwd=seed)
            r = c.resolve(f"chat:{thread}")
            if r["checkout"] != {"kind": "branch", "value": f"cc/{thread}"} or not r.get("session_id"):
                raise StepFail(f"chat resolve shape wrong: {r}")
            state["blocks"] = {"blocks": B.render(r), "expect_branch": f"cc/{thread}", "session_id": r["session_id"]}
            return ("branch + session_id", json.dumps(r)[:400])
        c.step("refs/resolve chat:<thread> -> blocks", resolve)

    def run_blocks():
        d = state["blocks"]
        out = B.execute(d["blocks"], c.tmp, c.genv())
        c.clone = out["cwd"]
        br = c.git("branch", "--show-current").strip()
        if br != d["expect_branch"]:
            raise StepFail(f"on branch {br!r}, wanted {d['expect_branch']!r}")
        if not any(x.startswith("claude --resume ") for x in out["deferred"]):
            raise StepFail("last command is not `claude --resume <session_id>`")
        state["resume"] = [x for x in out["deferred"] if x.startswith("claude --resume ")][0]
        return (f"on {br}", out["log"] + "\ndeferred: " + "; ".join(out["deferred"]))
    c.step("execute the blocks; clone on cc/<thread>", run_blocks)
    if c.mode == "live":
        def resume():
            from .claude_driver import run_claude
            import re, shutil
            sid = state["resume"].split()[-1]
            # The import line wrote the transcript under the driver's isolated HOME (git only is isolated);
            # claude runs with the real HOME for its login, so place the one file there for the run.
            enc = re.sub(r"[^A-Za-z0-9]", "-", str(c.clone))
            src = Path(c.genv()["HOME"]) / ".claude" / "projects" / enc / f"{sid}.jsonl"
            if not src.exists():
                raise StepFail(f"the import line left no transcript at {src}")
            dst = Path(os.environ["HOME"]) / ".claude" / "projects" / enc / f"{sid}.jsonl"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            try:
                s, raw, secs = run_claude("Reply with the single word READY.", c.mcp_config, c.clone, c.genv(),
                                          extra_args=["--resume", sid], timeout=180)
                sj.assert_session_ok(s)
                sj.assert_text_contains(s, "READY")
            finally:
                shutil.rmtree(dst.parent, ignore_errors=True)
            return ("resumed", raw[-300:])
        c.step("claude --resume <session_id> continues the chat session", resume)
    else:
        c.step("resume command printed (session not runnable against fakes)", lambda: (state["resume"], ""))
    c.step("git: clean", lambda: _clean(c))


GATES = {1: gate1, 2: gate2, 3: gate3, 4: gate4, 5: gate5, 6: gate6, 7: gate7}
TITLES = {1: "A+B MCP", 2: "C sandboxes", 3: "X git", 4: "G live UI", 5: "H loop", 6: "E button", 7: "Chatbox"}
