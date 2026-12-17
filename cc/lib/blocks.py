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
