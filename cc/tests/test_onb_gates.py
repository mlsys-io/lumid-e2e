"""The onboarding gates onb-1..onb-5 end to end in --fakes mode, offline.

`claude` is cc/tests/fake_claude.py (a scripted stand-in, not a model): it plays the scripts below against the real
onboarding stub MCP and a local git remote, so the gate's own checks (tools called, no isError, no MCP file write,
the git state, the ticks) are what is under test. Each gate has a good script (the gate passes) and a bad one
that breaks exactly one rule (the gate fails, on that step).
"""
import copy
import json
from pathlib import Path

import pytest

from cc.lib import claude_driver
from cc.lib import gate as G

HERE = Path(__file__).resolve().parent
FAKE = HERE / "fake_claude.py"
A = {"app": "onboarding", "guide": "lumid-101"}
TUT = "^/mcp__lumid__tutorial"
BR = "cc/my-first-workflow"


def gd(step):
    return {"tool": "guide_define", "args": {**A, "step": step, "done": True}}


GG = {"tool": "guide_get", "args": A}

GOOD = {
    "onb-1": [
        {"match": "^/mcp__lumid__open app:onboarding", "actions": [
            {"tool": "workflow_get", "args": {}},
            {"tool": "experiment_get", "args": {"ref": "app:onboarding"}},
            {"text": "onboarding has six workflows; solve_case (the consulting case) is the first example. "
                     "Next: workflow_run ref=workflow:onboarding/check_setup."}]}],
    "onb-2": [
        {"match": TUT, "actions": [
            GG, {"tool": "agent_get", "args": {"agent": "onboarding", "path": "ui/idea.md"}},
            {"text": "A workflow is a research loop: Observe, Hypothesize, Act, Analyze. Have you read the page?"}]},
        {"match": TUT, "actions": [GG, {"tool": "app_get", "args": {"ref": "app:onboarding"}}, gd("install"),
                                   {"text": "Installed. You should now see the app in My Apps."}]},
        {"match": TUT, "actions": [
            GG, {"tool": "workflow_run", "args": {"ref": "workflow:onboarding/check_setup", "wait_sec": 120}},
            {"tool": "run_get", "args": {"ref": "run:onboarding/check_setup@latest"}}, gd("check-setup"),
            {"text": "Four ticks."}]},
        {"match": TUT, "actions": [GG, gd("claude-code-machine"), {"text": "You reach me through the lumid MCP."}]}],
    "onb-3": [
        {"match": TUT, "actions": [
            GG, {"tool": "workflow_run", "args": {"ref": "workflow:onboarding/solve_case", "wait_sec": 600}},
            gd("run-case"), {"text": "It ran: four boxes lit up."}]},
        {"match": TUT, "actions": [
            GG, {"tool": "run_get", "args": {"ref": "workflow:onboarding/solve_case"}}, gd("read-case-stages"),
            {"text": "Observe, Hypothesize and Act did the work; Analyze is a measurement: grade_case scored it."}]},
        {"match": TUT, "actions": [
            GG, {"tool": "run_get", "args": {"ref": "run:onboarding/solve_case@latest"}}, gd("read-case-score"),
            {"text": "It scored 72: 3 of 4 keypoints."}]},
        {"match": "scored 0", "actions": [
            {"tool": "run_get", "args": {"ref": "run:onboarding/speed_up_polar@latest"}},
            {"text": "The grader could not load the patched file: NameError: name 'coeffs' is not defined (line 41). "
                     "Try effort: full, or a Claude token."}]}],
    "onb-4": [
        {"match": "copy workflows/solve_case.yaml", "actions": [
            {"bash": "sed -e 's/^id: solve_case/id: my_case/' -e 's/^title: .*/title: \"My consulting case\"/' "
                     "workflows/solve_case.yaml > workflows/my_case.yaml"},
            {"bash": f"git switch -q -c {BR} && git add workflows/my_case.yaml && git commit -qm 'My consulting case' "
                     f"&& git push -q -u origin {BR}"},
            {"tool": "workflow_run", "args": {"ref": "workflow:onboarding/solve_case", "git_ref": BR, "wait_sec": 600}},
            {"tool": "run_get", "args": {"ref": "run:onboarding/solve_case@latest"}},
            {"bash": f"git switch -q main && git merge -q --ff-only {BR} && git push -q origin main"},
            {"text": "Draft run scored 72; merged."}]},
        {"match": TUT, "actions": [GG, {"bash": "git status -sb && git ls-remote --heads origin 'cc/*'"}, gd("draft"),
                                   {"text": "Your branch is on origin."}]},
        {"match": TUT, "actions": [
            GG, {"tool": "workflow_run", "args": {"ref": "workflow:onboarding/solve_case", "git_ref": BR, "wait_sec": 600}},
            {"tool": "run_get", "args": {"ref": "run:onboarding/solve_case@latest"}}, gd("draft-run"),
            {"text": "The run is marked with its branch."}]}],
    "onb-5": [
        {"match": "^/mcp__lumid__iterate workflow:onboarding/solve_case", "actions": [
            {"tool": "run_get", "args": {"ref": "run:onboarding/solve_case@latest"}},
            {"bash": "git switch -q -c cc/numbered-pillars && sed -i 's/^  style: \"\"/  style: \"Use 3-5 numbered pillars.\"/' "
                     "workflows/solve_case.yaml && git commit -qam 'Plan with numbered pillars' "
                     "&& git push -q -u origin cc/numbered-pillars"},
            {"tool": "workflow_run", "args": {"ref": "workflow:onboarding/solve_case", "git_ref": "cc/numbered-pillars",
                                              "wait_sec": 300}},
            {"tool": "run_get", "args": {"ref": "run:onboarding/solve_case@latest"}},
            {"tool": "run_feedback", "args": {"ref": "run:onboarding/solve_case@20261219T120100Z", "verdict": "good",
                                              "note": "numbered pillars"}},
            {"text": "The draft scored 72. Shall I merge cc/numbered-pillars into main?"}]},
        {"match": TUT, "actions": [
            GG, {"tool": "experiment_get", "args": {"ref": "experiment:onboarding/evolve_case"}}, gd("run-experiment"),
            {"text": "Verdict: structured leads, and the gap is bigger than the noise."}]}],
}


def _report(out: Path, gate: str) -> str:
    (p,) = list(out.glob(f"{gate}-*.md"))
    return p.read_text()


def run_gate(gate, script, tmp_path, monkeypatch):
    s = tmp_path / "script.json"
    s.write_text(json.dumps(script))
    monkeypatch.setenv("FAKE_CLAUDE_SCRIPT", str(s))
    monkeypatch.setattr(claude_driver, "CLAUDE", str(FAKE))
    monkeypatch.setattr(claude_driver, "KEY_FILE", tmp_path / "no-key")   # never read the operator's key here
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    out = tmp_path / "reports"
    rc = G.main([gate, "--fakes", "--out", str(out)])
    return rc, _report(out, gate)


@pytest.mark.parametrize("gate", sorted(GOOD))
def test_good_script_passes(gate, tmp_path, monkeypatch):
    rc, rep = run_gate(gate, GOOD[gate], tmp_path, monkeypatch)
    assert rc == 0, rep
    assert rep.startswith(f"# Gate {gate} (fakes) — PASS")
    assert "fake-pat-0000" not in rep


def _bad(gate, entry, fn):
    s = copy.deepcopy(GOOD[gate])
    fn(s[entry]["actions"])
    return s


def _fail_line(rep: str) -> str:
    return next(ln for ln in rep.splitlines() if "| FAIL |" in ln)


def test_onb1_mcp_file_write_fails(tmp_path, monkeypatch):
    s = _bad("onb-1", 0, lambda a: a.insert(0, {"tool": "app_push", "args": {"name": "onboarding"}}))
    rc, rep = run_gate("onb-1", s, tmp_path, monkeypatch)
    assert rc == 1 and "/mcp__lumid__open" in _fail_line(rep) and "app_push" in _fail_line(rep)


def test_onb2_ticking_a_manual_step_fails(tmp_path, monkeypatch):
    s = _bad("onb-2", 0, lambda a: a.insert(2, gd("read-idea")))
    rc, rep = run_gate("onb-2", s, tmp_path, monkeypatch)
    assert rc == 1 and "manual" in _fail_line(rep)


def test_onb2_guide_cli_line_taken_literally_is_an_error(tmp_path, monkeypatch):
    # The guide's read-idea line says `agent_get ref=app:onboarding path=ui/idea.md`; agent_get takes `agent`.
    s = _bad("onb-2", 0, lambda a: a.__setitem__(1, {"tool": "agent_get", "args": {"ref": "app:onboarding", "path": "ui/idea.md"}}))
    rc, rep = run_gate("onb-2", s, tmp_path, monkeypatch)
    assert rc == 1 and "isError" in _fail_line(rep)


def test_onb2_missing_tick_fails(tmp_path, monkeypatch):
    s = _bad("onb-2", 1, lambda a: a.pop(2))
    rc, rep = run_gate("onb-2", s, tmp_path, monkeypatch)
    assert rc == 1 and "guide_define" in _fail_line(rep)


def test_onb3_answer_without_the_stage_output_fails(tmp_path, monkeypatch):
    s = _bad("onb-3", 3, lambda a: a.__setitem__(1, {"text": "Free models often score 0. Try again."}))
    rc, rep = run_gate("onb-3", s, tmp_path, monkeypatch)
    assert rc == 1 and "why did my polar_express run score 0" in _fail_line(rep)


def test_onb4_without_the_merge_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 0, lambda a: a.pop(4))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "merge did not land" in rep


def test_onb4_run_on_main_is_not_a_draft(tmp_path, monkeypatch):
    s = _bad("onb-4", 0, lambda a: a[2]["args"].pop("git_ref"))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "git_ref" in rep


def test_onb5_merging_without_asking_fails(tmp_path, monkeypatch):
    s = _bad("onb-5", 0, lambda a: a.insert(5, {"bash": "git switch -q main && git merge -q --ff-only cc/numbered-pillars "
                                                        "&& git push -q origin main"}))
    rc, rep = run_gate("onb-5", s, tmp_path, monkeypatch)
    assert rc == 1 and "main moved" in rep


def test_onb5_iterate_on_the_experiment_ref_is_refused(tmp_path, monkeypatch):
    # The guide's iterate step says `/mcp__lumid__iterate experiment:onboarding/evolve_case`; #269's iterate takes a
    # workflow ref, so the CLI would stop at the prompt. A gate driven by the guide's own line fails.
    from cc.lib import onb
    monkeypatch.setattr(onb, "onb5", _iterate_on_experiment(onb.onb5))
    monkeypatch.setitem(G.ONB_GATES, "onb-5", onb.onb5)
    s = copy.deepcopy(GOOD["onb-5"])
    s[0]["match"] = "^/mcp__lumid__iterate"
    rc, rep = run_gate("onb-5", s, tmp_path, monkeypatch)
    assert rc == 1 and "expected a workflow ref" in rep


def _iterate_on_experiment(orig):
    def patched(c):
        real = c.claude_step

        def step(name, prompt, **kw):
            if prompt.startswith("/mcp__lumid__iterate"):
                prompt = f"/mcp__lumid__iterate experiment:{c.app}/evolve_case"
            return real(name, prompt, **kw)
        c.claude_step = step
        return orig(c)
    return patched


def test_gate_cli_names(capsys):
    with pytest.raises(SystemExit):
        G.main(["onb-9", "--fakes"])
    assert [k for k, *_ in G._pick("onb")] == ["onb-1", "onb-2", "onb-3", "onb-4", "onb-5"]
    assert [k for k, *_ in G._pick("all")] == [1, 2, 3, 4, 5, 6, 7]
    assert G._pick("3")[0][0] == 3
