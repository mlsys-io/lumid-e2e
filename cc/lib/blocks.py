"""The "Claude Code" button's command blocks (contract section 11) and their executor."""
from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

ONCE_PER_MACHINE = """\
export LUMID_PAT=${LUMID_PAT:?}
git config --global credential.helper >/dev/null || git config --global credential.https://xp.io.helper store
printf 'protocol=https\\nhost=xp.io\\nusername=lumid\\npassword=%s\\n\\n' "$LUMID_PAT" | git credential approve
claude mcp add --scope user --transport http lumid https://lum.id/mcp/ --header "Authorization: Bearer $LUMID_PAT\""""


def render(resolved: dict) -> list[str]:
    """resolved = body of GET /me/refs/resolve. Returns the blocks in order: machine, app, object."""
    co = resolved["checkout"]
    app = resolved["app"]
    obj = ("git fetch origin && git switch --detach " + co["value"]) if co["kind"] == "sha" else \
          ("git fetch origin && git switch " + co["value"] + " && git pull --ff-only")
    last = (f"claude --resume {resolved['session_id']}" if resolved.get("session_id")
            else f'claude "/mcp__lumid__open {resolved["ref"]}"')
    return [ONCE_PER_MACHINE, f"git clone {resolved['clone_url']} && cd {app}", obj + "\n" + last]


# ── onboarding v0.2: two blocks (lumid-auth-ui #698, src/lib/claude-code.ts buildBlocks/openBlock) ──────────
# 1 "Set up this computer (once)"  = ONCE_PER_MACHINE (the harness never puts a token literal in it)
# 2 "Open this <object>"            = clone only when <dir>/.git is missing, move the checkout, open in Claude Code.
#    Idempotent: pasting it again in the same folder reuses the clone.

_SAFE = re.compile(r"^[A-Za-z0-9_@%+=:,./#~-]+$")


def sh(arg: str) -> str:
    """Single-quote an argument unless it is plainly safe (claude-code.ts `sh`)."""
    return arg if _SAFE.match(arg) else "'" + arg.replace("'", "'\\''") + "'"


def dq(text: str) -> str:
    """A double-quoted prompt for `claude "…"` (claude-code.ts `dq`)."""
    return '"' + re.sub(r'([\\"$`])', r"\\\1", text) + '"'


def repo_dir(clone_url: str) -> str:
    """The folder `git clone` makes: the repo name without .git."""
    last = clone_url.rstrip("/").split("/")[-1]
    return re.sub(r"\.git$", "", last)


def open_block(resolved: dict) -> str:
    """Block 2, "Open this <object>" (claude-code.ts openBlock at #698 head f3214af4)."""
    d = sh(repo_dir(resolved["clone_url"]) or resolved["app"])
    co = resolved["checkout"]
    v = sh(co["value"])
    move = (f"cd {d} && git fetch -q origin && git switch {v} && git pull -q --ff-only" if co["kind"] == "branch"
            else f"cd {d} && git fetch -q origin && git switch --detach {v}")
    ref = resolved["ref"]
    if ref.startswith("chat:") and resolved.get("session_id"):
        last = f"claude --resume {sh(resolved['session_id'])}"
    else:
        last = f"claude {dq('/mcp__lumid__open ' + ref)}"
    return f"[ -d {d}/.git ] || git clone -q {sh(resolved['clone_url'])} {d}\n{move}\n{last}"


def render2(resolved: dict) -> list[str]:
    """The v0.2 dialog's two blocks, in order: [set up this computer, open this object]."""
    return [ONCE_PER_MACHINE, open_block(resolved)]


def open_title(ref: str) -> str:
    """Block 2's heading (claude-code.ts openTitle)."""
    kind = ref.split(":")[0]
    if kind == "experiment" and "#" in ref:
        return "Open this version"
    noun = {"app": "app", "workflow": "workflow", "run": "run", "experiment": "experiment", "chat": "conversation"}
    return f"Open this {noun.get(kind, 'object')}"


def split_commands(blocks: list[str]) -> list[str]:
    cmds = []
    for b in blocks:
        cmds += [l for l in b.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    return cmds


def is_claude_cmd(c: str) -> bool:
    return c.lstrip().startswith("claude ")


def execute(blocks: list[str], workdir: Path, env: dict, timeout: int = 120) -> dict:
    """Run every git/shell line from the blocks in `workdir` (`cd <app>` is honoured), in the isolated
    env. `claude ...` lines are NOT run here (they would mutate the user's claude config, or need a
    session); they are returned in `deferred` for the driver. Returns {ran, deferred, cwd, log}."""
    cwd, ran, deferred, log = Path(workdir), [], [], []
    for c in split_commands(blocks):
        if is_claude_cmd(c):
            deferred.append(c)
            continue
        # a line may be `a && cd x`; resolve cd by running in a shell and echoing pwd
        p = subprocess.run(["bash", "-c", c + '\n__rc=$?; echo "::PWD::$PWD"; exit $__rc'], cwd=cwd, env=env,
                           capture_output=True, text=True, timeout=timeout)
        m = re.search(r"::PWD::(.*)$", p.stdout, re.M)
        log.append(f"$ {c.splitlines()[0][:120]}  -> rc={p.returncode}")
        if p.returncode != 0:
            log.append((p.stderr or p.stdout)[-600:])
            raise RuntimeError("command block failed: " + c.splitlines()[0][:80] + "\n" + "\n".join(log[-2:]))
        if m:
            cwd = Path(m.group(1))
        ran.append(c)
    return {"ran": ran, "deferred": deferred, "cwd": cwd, "log": "\n".join(log)}
