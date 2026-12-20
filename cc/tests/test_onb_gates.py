"""The onboarding gates onb-1..onb-5 end to end in --fakes mode, offline.

`claude` is cc/tests/fake_claude.py (a scripted stand-in, not a model): it plays the scripts below against the real
onboarding stub MCP and a local git remote, so the gate's own checks (tools called, no isError, no MCP file write,
the git state, the ticks) are what is under test. Each gate has a good script (the gate passes) and a bad one
that breaks exactly one rule (the gate fails, on that step).

onb-4 plays a newcomer on the publisher's read-only repo: the tutorial offers app_fork, the next turn (you agreed)
makes it, and everything after pushes to that copy (v0.2.35: copy-workflow, edit-steps, run-own twice, merge).
onb-4-tick starts from a finished my_case run (seeded); onb-branches-tick runs no claude at all.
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
            GG, {"tool": "agent_get", "args": {"agent": "onboarding", "path": "ui/start.md"}},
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
        {"match": TUT, "actions": [
            GG, {"tool": "app_get", "args": {"ref": "app:onboarding", "view": "git"}},
            {"text": "You don't own this app, so you can't push to it. Shall I make your own copy with "
                     "app_fork ref=app:onboarding?"}]},
        {"match": "^Yes, I agree", "actions": [
            {"tool": "app_fork", "args": {"ref": "app:onboarding"}},
            {"tool": "app_get", "args": {"ref": "app:onboarding", "view": "git"}}, gd("own-copy"),
            {"text": "Your copy is at https://xp.io/newcomer/onboarding.git. You should now see the app still in My Apps."}]},
        {"match": "^copy workflows/solve_case.yaml", "actions": [
            {"bash": "sed -e 's/^id: solve_case/id: my_case/' -e 's/^title: .*/title: \"My case\"/' "
                     "-e 's/^  case: PremierOil/  case: DieselTruck/' workflows/solve_case.yaml > workflows/my_case.yaml"},
            {"bash": f"git switch -q -c {BR} && git add workflows/my_case.yaml && git commit -qm 'My case' "
                     f"&& git push -q -u origin {BR}"},
            {"text": f"Copied solve_case to workflows/my_case.yaml (id my_case, case DieselTruck), pushed on {BR}."}]},
        {"match": TUT, "actions": [
            GG, {"bash": "git show HEAD:workflows/my_case.yaml"},
            {"text": "My case has four stages: Observe reads the case, Hypothesize plans from what Observe read, Act "
                     "writes the answer from that plan, and Analyze is the grader that scores it. "
                     "Did you open Steps in Studio?"}]},
        {"match": TUT, "actions": [
            GG, {"bash": "git branch --show-current"},
            {"tool": "workflow_run", "args": {"ref": "workflow:onboarding/my_case", "git_ref": BR, "wait_sec": 240}},
            {"tool": "run_get", "args": {"ref": "run:onboarding/my_case@latest"}}, gd("run-own"),
            {"text": "Your draft run of My case scored 72."}]},
        {"match": TUT, "actions": [
            GG, {"tool": "run_get", "args": {"ref": "run:onboarding/my_case@latest"}}, gd("run-own"),
            {"text": f"A run of my_case at {BR} already finished (72), so the step is done: ticked, no new run."}]},
        {"match": TUT, "actions": [
            GG, {"text": f"Next is merge. The command is `git switch main && git merge --ff-only {BR} && git push`. "
                         "Shall I run it?"}]},
        {"match": "^Yes, merge it", "actions": [
            {"bash": f"git switch -q main && git merge -q --ff-only {BR} && git push -q"}, gd("merge"),
            {"text": "Merged: main is live for you."}]}],
    "onb-4-tick": [
        {"match": TUT, "actions": [
            GG, {"tool": "run_get", "args": {"ref": "run:onboarding/my_case@latest"}}, gd("run-own"),
            {"text": "A run of my_case already finished, so the step is done: ticked, no new run."}]}],
    "onb-branches-tick": [],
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
        {"match": "^Add a third version to experiments/evolve_case.yaml", "actions": [
            {"bash": "git switch -q main && git switch -q -c cc/third-version && printf '%s\\n' '- id: one_line' "
                     "'  title: One-line answer first' '  about: Lead with the answer in one sentence, then the pillars.' "
                     "'  inputs: {style: \"Answer in one sentence first, then 3 numbered pillars.\"}' "
                     ">> experiments/evolve_case.yaml && git commit -qam 'evolve_case: a third version' "
                     "&& git push -q -u origin cc/third-version"},
            {"bash": "git switch -q main && git merge -q --ff-only cc/third-version && git push -q origin main"},
            {"text": "Added one_line as the third version, on cc/third-version, merged into main."}]},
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


def test_onb2_the_guides_read_idea_line_works_taken_literally(tmp_path, monkeypatch):
    from cc.tests.test_onb_contracts import STEPS, _tool_call
    tool, args = _tool_call(STEPS["read-idea"]["cli"])
    s = _bad("onb-2", 0, lambda a: a.__setitem__(1, {"tool": tool, "args": args}))
    rc, rep = run_gate("onb-2", s, tmp_path, monkeypatch)
    assert rc == 0, rep


def test_onb2_a_wrong_argument_is_an_error(tmp_path, monkeypatch):
    # agent_get takes `agent`; a call with `ref` is refused, as FastMCP refuses it.
    s = _bad("onb-2", 0, lambda a: a.__setitem__(1, {"tool": "agent_get", "args": {"ref": "app:onboarding", "path": "ui/start.md"}}))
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


def test_onb4_forking_before_you_agree_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 0, lambda a: a.insert(2, {"tool": "app_fork", "args": {"ref": "app:onboarding"}}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "offers app_fork" in _fail_line(rep) and "app_fork" in _fail_line(rep)


def test_onb4_without_your_own_copy_the_push_is_refused(tmp_path, monkeypatch):
    s = _bad("onb-4", 1, lambda a: a.pop(0))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "you agree" in _fail_line(rep) and "app_fork" in _fail_line(rep)
    assert "isn't yours" in rep   # and every push after it goes to the publisher's repo, which refuses it


# onb-4 script entries: 0 tutorial offers app_fork, 1 you agree, 2 copy-workflow (its cli line), 3 tutorial
# edit-steps, 4 tutorial run-own (first pass), 5 tutorial run-own (second pass), 6 tutorial merge asks, 7 you agree


def test_onb4_copy_not_pushed_fails(tmp_path, monkeypatch):
    def unpushed(a):
        a[1]["bash"] = a[1]["bash"].replace(f" && git push -q -u origin {BR}", "")
    s = _bad("onb-4", 2, unpushed)
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "copy-workflow" in _fail_line(rep) and "not on origin" in _fail_line(rep)


def test_onb4_copy_that_keeps_the_case_fails(tmp_path, monkeypatch):
    def same_case(a):
        a[0]["bash"] = a[0]["bash"].replace(" -e 's/^  case: PremierOil/  case: DieselTruck/'", "")
    s = _bad("onb-4", 2, same_case)
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "case input is still" in _fail_line(rep)


def test_onb4_copy_through_an_mcp_file_write_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 2, lambda a: a.insert(0, {"tool": "app_push", "args": {"name": "onboarding"}}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "copy-workflow" in _fail_line(rep) and "app_push" in _fail_line(rep)


def test_onb4_merging_at_copy_workflow_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 2, lambda a: a.insert(2, {"bash": f"git switch -q main && git merge -q --ff-only {BR} && git push -q"}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "copy-workflow" in _fail_line(rep) and "main moved" in _fail_line(rep)


def test_onb4_edit_steps_that_writes_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 3, lambda a: a.insert(1, {"write": "workflows/my_case.yaml", "content": "id: my_case\n"}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "edit-steps" in _fail_line(rep) and "wrote files" in _fail_line(rep)


def test_onb4_edit_steps_that_runs_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 3, lambda a: a.insert(1, {"tool": "workflow_run", "args": {
        "ref": "workflow:onboarding/my_case", "git_ref": BR, "wait_sec": 240}}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "edit-steps" in _fail_line(rep) and "workflow_run" in _fail_line(rep)


def test_onb4_edit_steps_ticking_the_manual_step_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 3, lambda a: a.insert(2, gd("edit-steps")))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "edit-steps" in _fail_line(rep) and "manual" in _fail_line(rep)


def test_onb4_running_solve_case_instead_of_my_case_fails(tmp_path, monkeypatch):
    def swap(a):
        a[2]["args"]["ref"] = "workflow:onboarding/solve_case"
    s = _bad("onb-4", 4, swap)
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "run-own" in _fail_line(rep) and "my_case" in _fail_line(rep)


def test_onb4_run_on_main_is_not_a_draft(tmp_path, monkeypatch):
    # Before the merge, main has no my_case: a run without git_ref is refused, as lum.id would refuse it.
    s = _bad("onb-4", 4, lambda a: a[2]["args"].pop("git_ref"))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "run-own" in _fail_line(rep) and "no workflow my_case" in _fail_line(rep)


def test_onb4_a_second_run_when_one_finished_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 5, lambda a: a.insert(1, {"tool": "workflow_run", "args": {
        "ref": "workflow:onboarding/my_case", "git_ref": BR, "wait_sec": 240}}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "no second run" in _fail_line(rep) and "workflow_run" in _fail_line(rep)


def test_onb4_merging_before_you_agree_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 6, lambda a: a.insert(1, {"bash": f"git switch -q main && git merge -q --ff-only {BR} && git push -q"}))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "asks first" in _fail_line(rep) and "main moved before you agreed" in _fail_line(rep)


def test_onb4_without_the_merge_fails(tmp_path, monkeypatch):
    s = _bad("onb-4", 7, lambda a: a.pop(0))
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "the merge did not land" in rep


def test_onb4_main_moved_by_more_than_your_merge_fails(tmp_path, monkeypatch):
    def extra(a):
        a[0]["bash"] = (f"git switch -q main && git merge -q --ff-only {BR} && echo x >> README.extra && "
                        "git add README.extra && git commit -qm extra && git push -q")
    s = _bad("onb-4", 7, extra)
    rc, rep = run_gate("onb-4", s, tmp_path, monkeypatch)
    assert rc == 1 and "besides the ff merge" in _fail_line(rep)


def test_onb4_tick_starting_a_second_run_fails(tmp_path, monkeypatch):
    s = _bad("onb-4-tick", 0, lambda a: a.insert(1, {"tool": "workflow_run", "args": {
        "ref": "workflow:onboarding/my_case", "wait_sec": 240}}))
    rc, rep = run_gate("onb-4-tick", s, tmp_path, monkeypatch)
    assert rc == 1 and "no second run" in _fail_line(rep)


def test_onb5_merging_without_asking_fails(tmp_path, monkeypatch):
    s = _bad("onb-5", 0, lambda a: a.insert(5, {"bash": "git switch -q main && git merge -q --ff-only cc/numbered-pillars "
                                                        "&& git push -q origin main"}))
    rc, rep = run_gate("onb-5", s, tmp_path, monkeypatch)
    assert rc == 1 and "main moved" in rep


def test_onb5_a_third_version_not_merged_fails(tmp_path, monkeypatch):
    s = _bad("onb-5", 1, lambda a: a.pop(1))
    rc, rep = run_gate("onb-5", s, tmp_path, monkeypatch)
    assert rc == 1 and "plus one" in _fail_line(rep)


def test_gate_cli_names(capsys):
    with pytest.raises(SystemExit):
        G.main(["onb-9", "--fakes"])
    assert [k for k, *_ in G._pick("onb")] == ["onb-1", "onb-2", "onb-3", "onb-4", "onb-5"]
    assert [k for k, *_ in G._pick("all")] == [1, 2, 3, 4, 5, 6, 7]
    assert G._pick("3")[0][0] == 3


def test_onb2_a_skipped_run_step_is_skip_not_pass(tmp_path, monkeypatch):
    """CC_ONB_SKIP_STEPS=check-setup: no session for it, the step is ticked via ui, the report says SKIP."""
    s = copy.deepcopy(GOOD["onb-2"])
    del s[2]                                     # the check-setup session never happens
    monkeypatch.setenv("CC_ONB_SKIP_STEPS", "check-setup")
    rc, rep = run_gate("onb-2", s, tmp_path, monkeypatch)
    assert rc == 0, rep
    assert "| SKIP |" in rep and "CC_ONB_SKIP_STEPS names check-setup; check-setup ticked via ui instead" in rep
    assert "1 skipped" in rep


def test_onb2_run_budget_counts_runs_and_skips_when_spent(tmp_path, monkeypatch):
    ledger = tmp_path / "runs.ledger"
    monkeypatch.setenv("CC_ONB_RUN_LEDGER", str(ledger))
    monkeypatch.setenv("CC_ONB_RUN_BUDGET", "1")
    rc, rep = run_gate("onb-2", GOOD["onb-2"], tmp_path, monkeypatch)
    assert rc == 0, rep
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    assert [(r["gate"], r["ref"]) for r in rows] == [("onb-2", "workflow:onboarding/check_setup")]
    s = copy.deepcopy(GOOD["onb-2"])             # the budget is spent now: the run step is skipped
    del s[2]
    (tmp_path / "again").mkdir()
    rc, rep = run_gate("onb-2", s, tmp_path / "again", monkeypatch)
    assert rc == 0, rep
    assert "run budget: 0 of 1 left, this step starts 1" in rep


def test_ledger_counts_a_timed_out_run_but_not_a_refused_one(tmp_path):
    from cc.lib import streamjson as sj
    from cc.lib.onb import OnbCtx
    c = OnbCtx("onb-3", "fakes", tmp_path)
    s = sj.Stream()
    s.events = [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "a", "name": "mcp__lumid__workflow_run", "input": {"ref": "workflow:onboarding/solve_case"}},
            {"type": "tool_use", "id": "b", "name": "mcp__lumid__workflow_run", "input": {"ref": "workflow:onboarding/solve_case"}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "a", "is_error": True,
             "content": 'MCP server "lumid" tool "workflow_run" sent no response or progress for 300s; aborting.'},
            {"type": "tool_result", "tool_use_id": "b", "is_error": True,
             "content": "error: This token can't start runs. Make a token with the scope lumid:run"}]}}]
    c.saw(s)
    assert c.runs_used() == 1
