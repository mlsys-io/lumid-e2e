"""The onboarding stub MCP over JSON-RPC: #269's guide tools, the real parameter names, the prompts."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc.lib.onb_fixture import FIXTURE, guide_steps, load_guide

STUB = Path(__file__).resolve().parents[1] / "lib" / "stub_mcp_onb.py"
A = {"app": "onboarding", "guide": "lumid-101"}


class Rpc:
    def __init__(self, tmp):
        self.state = tmp / "state.json"
        self.log = tmp / "calls.jsonl"
        env = {**os.environ, "STUB_APP_DIR": str(FIXTURE), "STUB_STATE": str(self.state), "STUB_CALL_LOG": str(self.log)}
        self.p = subprocess.Popen([sys.executable, str(STUB)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.n = 0
        self("initialize", {})

    def __call__(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def tool(self, name, **args):
        r = self("tools/call", {"name": name, "arguments": args})["result"]
        return r["isError"], r["content"][0]["text"]

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=5)


@pytest.fixture
def rpc(tmp_path):
    r = Rpc(tmp_path)
    yield r
    r.close()


def test_lists_guide_tools_and_tutorial_prompt(rpc):
    tools = {t["name"]: t for t in rpc("tools/list")["result"]["tools"]}
    assert {"guide_get", "guide_define", "workflow_run", "run_get", "experiment_get", "app_get", "agent_get"} <= set(tools)
    assert tools["agent_get"]["inputSchema"]["required"] == ["agent"]
    assert "args" in tools["workflow_run"]["inputSchema"]["properties"]
    prompts = {p["name"]: p for p in rpc("prompts/list")["result"]["prompts"]}
    assert [a["required"] for a in prompts["tutorial"]["arguments"]] == [False, False]


def test_guide_get_shape_and_ticks(rpc):
    err, txt = rpc.tool("guide_get", **A)
    g = json.loads(txt)
    assert not err and g["done"] == 0 and g["total"] == len(guide_steps(load_guide()))
    assert g["current"]["id"] == "read-idea" and g["current"]["chapter"] == "idea"
    assert set(g["current"]) == {"chapter", "chapter_title", "id", "say", "cli", "then", "show", "do", "done_when"}
    err, txt = rpc.tool("guide_define", **A, step="read-idea", done=True)
    assert not err and json.loads(txt)["steps"]["read-idea"]["via"] == "cli"
    g = json.loads(rpc.tool("guide_get", **A)[1])
    assert g["done"] == 1 and g["current"]["id"] == "install"
    assert json.loads(rpc.state.read_text())["progress"]["read-idea"]["via"] == "cli"
    rpc.tool("guide_define", **A, step="read-idea", done=False)
    assert json.loads(rpc.tool("guide_get", **A)[1])["done"] == 0


@pytest.mark.parametrize("name,args,words", [
    ("guide_define", {**A, "step": "no-such-step"}, "no step 'no-such-step'"),
    ("guide_get", {"app": "Onboarding", "guide": "lumid-101"}, "lowercase id"),
    ("guide_get", {"app": "other", "guide": "lumid-101"}, "is it installed"),
    ("agent_get", {"ref": "app:onboarding", "path": "ui/idea.md"}, "unexpected argument"),
    ("workflow_run", {"ref": "workflow:onboarding/solve_case", "inputs": {"effort": "quick"}}, "unexpected argument"),
    ("workflow_run", {"ref": "workflow:onboarding/nope"}, "not found"),
])
def test_errors_are_iserror_results(rpc, name, args, words):
    err, txt = rpc.tool(name, **args)
    assert err and txt.startswith("error: ") and words in txt


def test_runs_and_drafts(rpc):
    err, txt = rpc.tool("workflow_run", ref="workflow:onboarding/solve_case", git_ref="cc/x", wait_sec=60)
    assert not err and "| cc/x |" in txt and '"module"' not in txt and "grade_case" in txt
    err, txt = rpc.tool("run_get", ref="run:onboarding/solve_case@latest")
    assert not err and '"ref": "cc/x"' in txt and '"measurement": "grade_case"' in txt
    calls = [json.loads(ln)["tool"] for ln in rpc.log.read_text().splitlines()]
    assert calls == ["workflow_run", "run_get"]


def test_prompts(rpc):
    t = rpc("prompts/get", {"name": "tutorial", "arguments": {}})["result"]["messages"][0]["content"]["text"]
    assert t.startswith("Walk me through the lumid-101 guide of the onboarding app")
    bad = rpc("prompts/get", {"name": "iterate", "arguments": {"ref": "experiment:onboarding/evolve_case"}})
    assert "expected a workflow ref" in bad["error"]["message"]
    ok = rpc("prompts/get", {"name": "iterate", "arguments": {"ref": "workflow:onboarding/solve_case"}})
    assert "git switch -c cc/<topic>" in ok["result"]["messages"][0]["content"]["text"]
    o = rpc("prompts/get", {"name": "open", "arguments": {"ref": "app:onboarding"}})["result"]["messages"][0]["content"]["text"]
    assert "workflow_get (list) and experiment_get ref=app:onboarding" in o
