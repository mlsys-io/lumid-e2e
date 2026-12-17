#!/usr/bin/env python3
"""Stub lumid MCP server (stdio) for --fakes mode: the contract's Studio tools + sandbox_* tools.

Speaks newline-delimited JSON-RPC. Shapes follow docs/architecture/CLAUDE-CODE.md section 4 (text views end
with `-> next` hints and an `open in Studio` line). It never writes a file except an append-only call log
(STUB_CALL_LOG) outside the repo. Env: STUB_IDENTITY_URL (fake identity), STUB_CALL_LOG.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

APP = "demo-app"
IDENT = os.environ.get("STUB_IDENTITY_URL", "")
LOG = os.environ.get("STUB_CALL_LOG", "")
STUDIO = "https://lum.id/studio/apps/" + APP
RUNREF = f"run:{APP}/screen@20261212T160841Z"
REF_OK = re.compile(r"^(app|workflow|run|experiment|chat):.+|^[a-z0-9][a-z0-9_-]*([:/].*)?$")


def S(props, req=()):
    return {"type": "object", "properties": {k: {"type": v} for k, v in props.items()}, "required": list(req)}


TOOLS = {
    "workflow_get": ("List workflows (view=list|health|detail).", S({"ref": "string", "view": "string", "format": "string"})),
    "workflow_run": ("Run a workflow. git_ref runs a draft; wait_sec blocks until terminal.",
                     S({"ref": "string", "mode": "string", "git_ref": "string", "dry_run": "boolean", "wait_sec": "integer", "samples": "integer", "version": "string"}, ["ref"])),
    "workflow_define": ("Pause/resume a workflow (enabled only).", S({"ref": "string", "enabled": "boolean"}, ["ref", "enabled"])),
    "workflow_cancel": ("Cancel a run.", S({"ref": "string"}, ["ref"])),
    "run_get": ("Get a run (view=summary|steps|logs|trace).", S({"ref": "string", "view": "string", "tail": "integer", "limit": "integer"})),
    "run_feedback": ("Give feedback on a run.", S({"ref": "string", "verdict": "string", "note": "string"}, ["ref", "verdict"])),
    "experiment_get": ("Get experiments.", S({"ref": "string"})),
    "experiment_define": ("Experiment lifecycle action.", S({"ref": "string", "action": "string"}, ["ref", "action"])),
    "sandbox_create": ("Create a runmesh sandbox.", S({"image": "string", "name": "string"})),
    "sandbox_exec": ("Run a command in a sandbox.", S({"sandbox_id": "string", "command": "string"}, ["sandbox_id", "command"])),
    "sandbox_kill": ("Delete a sandbox.", S({"sandbox_id": "string"}, ["sandbox_id"])),
}
PROMPTS = {
    "open": ("Open a ref in this session.", [{"name": "ref", "required": True}]),
    "status": ("Status of my apps.", []),
    "iterate": ("Iterate on a workflow.", [{"name": "ref", "required": True}]),
    "compare": ("Compare an experiment's versions.", [{"name": "ref", "required": True}]),
}
STATE = {"sandboxes": {}}


def hints(*lines):
    return "\n" + "\n".join(f"→ {l}" for l in lines) + f"\n→ open in Studio: {STUDIO}"


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def ident(path):
    with urllib.request.urlopen(IDENT + path, timeout=5) as r:
        return json.load(r)


def call(name, a):
    if name == "workflow_get":
        v = a.get("view", "list")
        rows = [[f"workflow:{APP}/screen", "enabled", "succeeded", "20261212T160841Z"],
                [f"workflow:{APP}/digest", "paused", "-", "-"]]
        t = table(["ref", "state", "last run", "ts"], rows)
        if v == "detail":
            t += "\n\ngit: clone_url=https://xp.io/demo/demo-app.git default_branch=main"
        return t + hints(f"run_get(ref=\"{RUNREF}\", view=\"logs\")", f"workflow_run(ref=\"workflow:{APP}/screen\")")
    if name == "workflow_run":
        if not REF_OK.match(a.get("ref", "")):
            raise ValueError("bad ref — use workflow:<app>/<workflow>")
        git = a.get("git_ref") or "main"
        if a.get("dry_run"):
            return f"dry run ok ({git})" + hints("workflow_run(ref=...)")
        state = "succeeded" if a.get("wait_sec") else "queued"
        return table(["run", "state", "git ref", "sha"], [[RUNREF, state, git, "a" * 12]]) + hints(f"run_get(ref=\"{RUNREF}\")")
    if name == "run_get":
        v = a.get("view", "summary")
        if v == "logs":
            return "\n".join(f"2026-12-12T16:08:{i:02d}Z screen step {i} ok" for i in range(1, 6)) + hints(f"run_get(ref=\"{RUNREF}\", view=\"trace\")")
        return table(["run", "state", "client", "version"], [[RUNREF, "succeeded", "studio", "v1"]]) + hints(f"run_get(ref=\"{RUNREF}\", view=\"steps\")")
    if name in ("workflow_define", "workflow_cancel", "run_feedback", "experiment_define"):
        return f"ok {name}" + hints("workflow_get()")
    if name == "experiment_get":
        return table(["ref", "versions"], [[f"experiment:{APP}/tune", "2"]]) + hints("experiment_get(ref=...)")
    if name == "sandbox_create":
        sid = f"sbx-{len(STATE['sandboxes']) + 1}"
        STATE["sandboxes"][sid] = True
        return f"sandbox {sid} running"
    if name == "sandbox_exec":
        if a.get("sandbox_id") not in STATE["sandboxes"]:
            raise ValueError("no such sandbox")
        return f"$ {a.get('command')}\nexit 0\nall tests passed"
    if name == "sandbox_kill":
        STATE["sandboxes"].pop(a.get("sandbox_id"), None)
        return "killed"
    raise KeyError(name)


def prompt_text(name, args):
    ref = args.get("ref", "")
    if name == "open":
        return f"Call the lumid run_get tool with ref={ref} view=summary, then say where this ref lives."
    if name == "status":
        return "Call the lumid workflow_get tool with view=health and show the table."
    return f"Call the lumid workflow_get tool with ref={ref} view=detail."


def reply(i, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": i}
    m.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(m) + "\n")
    sys.stdout.flush()


def handle(m):
    i, meth, p = m.get("id"), m.get("method", ""), m.get("params") or {}
    if i is None:
        return
    if meth == "initialize":
        reply(i, {"protocolVersion": p.get("protocolVersion", "2025-03-26"),
                  "capabilities": {"tools": {}, "prompts": {}, "resources": {}},
                  "serverInfo": {"name": "lumid-stub", "version": "0.0.0"}})
    elif meth == "ping":
        reply(i, {})
    elif meth == "tools/list":
        reply(i, {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (d, s) in TOOLS.items()]})
    elif meth == "tools/call":
        n, a = p.get("name"), p.get("arguments") or {}
        if LOG:
            with open(LOG, "a") as f:
                f.write(json.dumps({"tool": n, "args": a}) + "\n")
        try:
            t = call(n, a)
            reply(i, {"content": [{"type": "text", "text": t}], "isError": False})
        except Exception as e:  # tool errors are isError results, not protocol errors
            reply(i, {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True})
    elif meth == "prompts/list":
        reply(i, {"prompts": [{"name": n, "description": d, "arguments": a} for n, (d, a) in PROMPTS.items()]})
    elif meth == "prompts/get":
        reply(i, {"messages": [{"role": "user", "content": {"type": "text", "text": prompt_text(p.get("name"), p.get("arguments") or {})}}]})
    elif meth == "resources/list":
        reply(i, {"resources": [{"uri": "lumid://status", "name": "status", "mimeType": "text/plain"}]})
    elif meth == "resources/templates/list":
        reply(i, {"resourceTemplates": [{"uriTemplate": "lumid://run/{app}/{workflow}/{ts}", "name": "run", "mimeType": "text/plain"}]})
    elif meth == "resources/read":
        reply(i, {"contents": [{"uri": p.get("uri"), "mimeType": "text/plain", "text": "status: 2 workflows, 1 succeeded run"}]})
    else:
        reply(i, error={"code": -32601, "message": "method not found"})


if __name__ == "__main__":
    for line in sys.stdin:
        line = line.strip()
        if line:
            try:
                handle(json.loads(line))
            except Exception as e:
                sys.stderr.write(f"stub error: {e}\n")
