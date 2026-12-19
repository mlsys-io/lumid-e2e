#!/usr/bin/env python3
"""A scripted stand-in for the `claude` CLI, for offline tests of the gate harness (CC_CLAUDE_BIN / claude_driver.CLAUDE).

It is not a model. It plays a script against the REAL MCP server named in --mcp-config (the onboarding stub) and
prints `--output-format stream-json` events like `claude -p` does, so a gate's assertions, the stub and the git
checks run end to end without a network.

FAKE_CLAUDE_SCRIPT is a JSON file: [{"match": <regex on the prompt>, "actions": [...]}, ...]. Each run takes the
first entry whose regex matches and that is not used yet (uses are kept in <script>.used). Actions:
  {"tool": "guide_get", "args": {...}}   an MCP tools/call; a tool_use + its tool_result
  {"bash": "git ..."}                    run in the cwd; shown as a Bash tool_use
  {"write": "path", "content": "..."}    write a file in the cwd; shown as a Write tool_use
  {"text": "..."}                        assistant text
A prompt starting with /mcp__lumid__<name> first fetches that MCP prompt (positional args, like the CLI); an error
there ends the run with is_error, as the CLI does. No entry matching is an error result too.
"""
import json
import os
import re
import subprocess
import sys


def arg(name, argv):
    return argv[argv.index(name) + 1] if name in argv else None


class Mcp:
    def __init__(self, cfg: dict):
        srv = cfg["mcpServers"]["lumid"]
        env = {**os.environ, **(srv.get("env") or {})}
        self.p = subprocess.Popen([srv["command"], *srv.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, env=env)
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "fake-claude"}})

    def rpc(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=10)


def out(ev):
    sys.stdout.write(json.dumps(ev) + "\n")


def main(argv):
    if "--version" in argv:
        print("0.0.0 (fake claude)")
        return 0
    prompt = arg("-p", argv) or ""
    cfg = json.load(open(arg("--mcp-config", argv)))
    script_path = os.environ["FAKE_CLAUDE_SCRIPT"]
    script = json.load(open(script_path))
    used_path = script_path + ".used"
    used = set(json.load(open(used_path))) if os.path.exists(used_path) else set()
    mcp = Mcp(cfg)
    tools = [t["name"] for t in mcp.rpc("tools/list", {})["result"]["tools"]]
    prompts = mcp.rpc("prompts/list", {})["result"]["prompts"]
    out({"type": "system", "subtype": "init", "mcp_servers": [{"name": "lumid", "status": "connected"}],
         "tools": ["Read", "Edit", "Write", "Bash"] + [f"mcp__lumid__{t}" for t in tools],
         "slash_commands": [f"mcp__lumid__{p['name']}" for p in prompts]})
    last_text = ""

    def finish(ok, text):
        out({"type": "result", "subtype": "success" if ok else "error_during_execution", "is_error": not ok,
             "result": text, "total_cost_usd": 0.0})
        mcp.close()
        return 0

    m = re.match(r"^/mcp__lumid__(\w+)\s*(.*)$", prompt.strip(), re.S)
    if m:
        name, rest = m.group(1), m.group(2).split()
        spec = next((p for p in prompts if p["name"] == name), None)
        if not spec:
            return finish(False, f"Unknown slash command: mcp__lumid__{name}")
        got = mcp.rpc("prompts/get", {"name": name, "arguments": {a["name"]: v for a, v in zip(spec["arguments"], rest)}})
        if "error" in got:
            return finish(False, f"Error: {got['error']['message']}")

    pick = next((i for i, e in enumerate(script) if i not in used and re.search(e["match"], prompt)), None)
    if pick is None:
        return finish(False, "fake claude: no script entry matches this prompt")
    used.add(pick)
    json.dump(sorted(used), open(used_path, "w"))
    cwd = os.getcwd()
    for k, act in enumerate(script[pick]["actions"]):
        tid = f"toolu_{pick}_{k}"
        if "tool" in act:
            name = act["tool"]
            out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": f"mcp__lumid__{name}",
                                                                "input": act.get("args", {})}]}})
            r = mcp.rpc("tools/call", {"name": name, "arguments": act.get("args", {})})["result"]
            text = "\n".join(c.get("text", "") for c in r.get("content", []))
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text,
                                                          "is_error": bool(r.get("isError"))}]}})
        elif "bash" in act:
            out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": "Bash",
                                                                "input": {"command": act["bash"]}}]}})
            p = subprocess.run(["bash", "-c", act["bash"]], cwd=cwd, capture_output=True, text=True)
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
                                                          "content": (p.stdout + p.stderr)[-2000:], "is_error": p.returncode != 0}]}})
        elif "write" in act:
            path = os.path.join(cwd, act["write"])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(act["content"])
            out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": "Write",
                                                                "input": {"file_path": path, "content": act["content"]}}]}})
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}})
        elif "text" in act:
            last_text = act["text"]
            out({"type": "assistant", "message": {"content": [{"type": "text", "text": last_text}]}})
    return finish(True, last_text)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
