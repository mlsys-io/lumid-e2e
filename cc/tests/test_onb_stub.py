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
    def __init__(self, tmp, **env_extra):
        self.state = tmp / "state.json"
        self.log = tmp / "calls.jsonl"
        env = {**os.environ, "STUB_APP_DIR": str(FIXTURE), "STUB_STATE": str(self.state), "STUB_CALL_LOG": str(self.log),
               **env_extra}
        self.p = subprocess.Popen([sys.executable, str(STUB)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.n = 0
        self("initialize", {})

    def __call__(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def tool(self, _tool, **args):
        r = self("tools/call", {"name": _tool, "arguments": args})["result"]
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
    assert tools["app_fork"]["inputSchema"]["required"] == ["ref"]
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
    ("agent_get", {"ref": "app:onboarding", "path": "ui/start.md"}, "unexpected argument"),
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
    calls = [json.loads(ln)["tool"] for ln in rpc.log.read_text().splitlines() if '"tool"' in ln]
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


def _bare(root: Path, owner: str, files: dict) -> str:
    """A bare repo at <root>/<owner>/onboarding.git with one commit on main; returns its https://xp.io/ url."""
    work = root / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    for rel, text in files.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text)
    g = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "seed"], check=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(root / owner / "onboarding.git")], check=True)
    return f"https://xp.io/{owner}/onboarding.git"


def test_newcomer_forks_then_owns_their_copy(tmp_path):
    xp = tmp_path / "xp"
    url = _bare(xp, "publisher", {"workflows/solve_case.yaml": (FIXTURE / "workflows/solve_case.yaml").read_text()})
    r = Rpc(tmp_path, STUB_XP_ROOT=str(xp), STUB_CLONE_URL=url, STUB_IS_OWNER="0", STUB_USER="newcomer")
    try:
        v = json.loads(r.tool("app_get", ref="app:onboarding", view="git")[1])
        assert v["is_owner"] is False and v["clone_url"] == url and v["owner"] == "publisher"
        err, txt = r.tool("app_fork", ref="app:onboarding")
        assert not err and json.loads(txt)["fork"] == "newcomer/onboarding" and "view=git" in json.loads(txt)["next"]
        v = json.loads(r.tool("app_get", ref="app:onboarding", view="git")[1])
        assert v["is_owner"] is True and v["clone_url"] == "https://xp.io/newcomer/onboarding.git"
        assert (xp / "newcomer" / "onboarding.git" / "HEAD").is_file()
        assert not r.tool("app_fork", ref="app:onboarding")[0]          # again: converges, like identity's 409
        assert "lowercase id" in r.tool("app_fork", ref="app:onboarding", name="Bad Name")[1]
    finally:
        r.close()


def test_draft_run_reads_the_branch(tmp_path):
    xp = tmp_path / "xp"
    url = _bare(xp, "newcomer", {"README.md": "x\n"})
    r = Rpc(tmp_path, STUB_XP_ROOT=str(xp), STUB_CLONE_URL=url)
    try:
        err, txt = r.tool("workflow_run", ref="workflow:onboarding/my_case", git_ref="cc/x", wait_sec=60)
        assert err and "no branch cc/x" in txt and "push it first" in txt
        work = tmp_path / "w"
        subprocess.run(["git", "clone", "-q", str(xp / "newcomer" / "onboarding.git"), str(work)], check=True)
        (work / "workflows").mkdir()
        (work / "workflows/my_case.yaml").write_text(
            (FIXTURE / "workflows/solve_case.yaml").read_text().replace("id: solve_case", "id: my_case"))
        g = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(g + ["switch", "-q", "-c", "cc/x"], check=True)
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-qm", "my_case"], check=True)
        subprocess.run(g + ["push", "-q", "origin", "cc/x"], check=True)
        sha = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        err, txt = r.tool("workflow_run", ref="workflow:onboarding/my_case", git_ref="cc/x", wait_sec=60)
        assert not err and "grade_case" in txt and sha in txt
        err, txt = r.tool("workflow_run", ref="workflow:onboarding/check_setup", git_ref="cc/x", wait_sec=60)
        assert err and "no workflows/check_setup.yaml on cc/x" in txt
    finally:
        r.close()


def _identity_reads(log: Path) -> list:
    return [(x["identity"], x["path"]) for x in map(json.loads, log.read_text().splitlines()) if "identity" in x]


def test_guide_is_read_from_the_route_studio_reads(rpc):
    # Finding 9, fixed in #269 e6534a8: guide_get and Studio's rail both read GET /me/apps/:app/files.
    assert not rpc.tool("guide_get", **A)[0]
    assert _identity_reads(rpc.log) == [("GET /me/apps/onboarding/files", "guide/lumid-101.yaml")]


def test_guide_falls_back_to_the_bundle_on_an_older_identity(tmp_path):
    r = Rpc(tmp_path, STUB_FILES_ROUTE="0")
    try:
        assert not r.tool("guide_get", **A)[0]
        assert [route for route, _ in _identity_reads(r.log)] == ["GET /me/apps/onboarding/files",
                                                                  "GET /me/apps/onboarding/bundle"]
    finally:
        r.close()


def test_version_and_graders_follow_the_fixture(rpc):
    """The stub answers the fixture's version and graders (it said 0.2.0 and no grade_tweets until v0.2.17)."""
    want = json.loads((FIXTURE / "app.json").read_text())
    err, txt = rpc.tool("app_get", ref="app:onboarding")
    assert not err and json.loads(txt)["version"] == want["version"]
    err, txt = rpc.tool("measure_instruments")
    assert not err
    for m in want["modules"]:
        assert m["id"] in txt
    assert want["workflows"]["tweet_signal"]["stages"][-1] == {"id": "analyze", "module": "grade_tweets"}


def test_a_run_is_stamped_now_and_finishes_inside_its_wait(rpc):
    """A fixed ts read as yesterday and 171 s beat a 120 s wait: a real claude refused to tick check-setup (12-19)."""
    import re
    from datetime import datetime, timezone
    rpc.tool("guide_get", **A)   # creates the state file
    tss = []
    for _ in range(2):
        err, txt = rpc.tool("workflow_run", ref="workflow:onboarding/check_setup", wait_sec=120)
        assert not err, txt
        ts = re.search(r"check_setup@(\d{8}T\d{6}Z)", txt).group(1)
        age = (datetime.now(timezone.utc) - datetime.strptime(ts, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)).total_seconds()
        assert -5 < age < 60
        secs = int(re.search(r"\| (\d+) s \|", txt).group(1))
        assert secs < 120
        tss.append(ts)
    assert tss[0] < tss[1]                      # two runs in one second still get distinct, increasing ids
    err, txt = rpc.tool("run_get", ref="run:onboarding/check_setup@latest")
    assert not err and tss[1] in txt
