"""The guide (onboarding guide/lumid-101.yaml) against what reads it: Studio's rail (lumid-auth-ui #698), the MCP
tutorial and tools (LumidOS #269), and the copies this repo keeps.

A known mismatch is a strict xfail naming it: when it is fixed the test XPASSes, fails, and the mark goes.
Drift tests compare with local checkouts and skip when they are absent:
  CC_ONB_APP_SRC   the onboarding app checkout          (default /proj/onboarding-work/app-repo)
  CC_UI_ROOT       lumid-auth-ui at #698 (onb/ui)        (default /proj/lumid_ui-wt-onb-ui)
  CC_LUMIDOS_ROOT  LumidOS at #269 (onb/os-mcp)          (default /proj/lumidos-wt-onb-mcp)
"""
import importlib.util
import json
import os
import re
from pathlib import Path

import pytest

from cc.lib.onb_fixture import EXAMPLES, FILES, FIXTURE, GUIDE, STAGES, app_summary, guide_steps, load_guide

STUB_PATH = Path(__file__).resolve().parents[1] / "lib" / "stub_mcp_onb.py"
_spec = importlib.util.spec_from_file_location("stub_mcp_onb", STUB_PATH)
stub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stub)

APP_SRC = Path(os.environ.get("CC_ONB_APP_SRC", "/proj/onboarding-work/app-repo"))
UI_ROOT = Path(os.environ.get("CC_UI_ROOT", "/proj/lumid_ui-wt-onb-ui"))
OS_ROOT = Path(os.environ.get("CC_LUMIDOS_ROOT", "/proj/lumidos-wt-onb-mcp"))

GUIDE_DOC = load_guide()
STEPS = {st["id"]: st for _, st in guide_steps(GUIDE_DOC)}
# lumid-auth-ui #698 src/lib/guide.ts (head f3214af4): GUIDE_TARGETS and DONE_KINDS.
GUIDE_TARGETS = {"app.install", "app.credentials", "workflow.run", "workflow.canvas", "workflow.stage", "run.result",
                 "run.why", "experiments.tab", "experiments.verdict", "services.page", "claude_code.button",
                 "tokens.create", "guide.resume"}
DONE_KINDS = {"installed", "run_succeeded", "run_scored", "stage_seen", "cc_token_exists", "git_pushed", "draft_run",
              "experiment_verdict", "manual"}

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None
need_yaml = pytest.mark.skipif(yaml is None, reason="PyYAML not installed")


# ── the copies this repo keeps ────────────────────────────────────────────────

@pytest.mark.skipif(not (APP_SRC / "guide").is_dir(), reason="no onboarding app checkout (CC_ONB_APP_SRC)")
@pytest.mark.parametrize("rel", FILES)
def test_fixture_matches_the_app(rel):
    assert (FIXTURE / rel).read_bytes() == (APP_SRC / rel).read_bytes(), \
        f"{rel} drifted: python3 -m cc.lib.onb_fixture {APP_SRC}"


@need_yaml
def test_json_copies_match_the_yaml():
    assert GUIDE_DOC == yaml.safe_load((FIXTURE / "guide" / f"{GUIDE}.yaml").read_text())
    assert json.loads((FIXTURE / "app.json").read_text()) == app_summary(FIXTURE)


@pytest.mark.skipif(not (UI_ROOT / "src/lib/guide.ts").is_file(), reason="no lumid-auth-ui #698 checkout (CC_UI_ROOT)")
def test_studio_builtin_guide_and_targets_match():
    builtin = UI_ROOT / "src/lib/guide-fixtures/lumid-101.yaml"
    assert builtin.read_bytes() == (FIXTURE / "guide" / f"{GUIDE}.yaml").read_bytes(), "Studio's built-in guide drifted"
    src = (UI_ROOT / "src/lib/guide.ts").read_text()
    targets = set(re.findall(r'"([a-z_]+\.[a-z_]+)"', src.split("export const GUIDE_TARGETS", 1)[1].split("] as const", 1)[0]))
    kinds = set(re.findall(r'"([a-z_]+)"', src.split("export const DONE_KINDS", 1)[1].split("] as const", 1)[0]))
    assert targets == GUIDE_TARGETS and kinds == DONE_KINDS


@pytest.mark.skipif(not (OS_ROOT / "tests/golden/prompts/tutorial_default.txt").is_file(),
                    reason="no LumidOS #269 checkout (CC_LUMIDOS_ROOT)")
def test_stub_tutorial_prompt_is_269s():
    assert stub.prompt_text("tutorial", {}) == (OS_ROOT / "tests/golden/prompts/tutorial_default.txt").read_text()
    custom = (OS_ROOT / "tests/golden/prompts/tutorial_custom.txt").read_text()
    assert stub.prompt_text("tutorial", {"app": "mlsys-research", "guide": "tour-2"}) == custom


# ── the guide's own shape, against Studio ─────────────────────────────────────

def test_targets_and_done_kinds_are_studios():
    for sid, st in STEPS.items():
        (kind,) = st["done_when"]
        assert kind in DONE_KINDS, sid
        assert (st.get("show") or {}).get("target", "workflow.run") in GUIDE_TARGETS, sid


def test_four_examples_are_four_stage_chains_ending_in_a_measurement():
    wfs = json.loads((FIXTURE / "app.json").read_text())["workflows"]
    for wf in EXAMPLES:
        st = wfs[wf]["stages"]
        assert [s["id"] for s in st] == STAGES, wf
        assert [bool(s.get("module")) for s in st] == [False, False, False, True], wf


# ── the guide's `cli` lines, against #269's tools and prompts ─────────────────

def _tool_call(cli: str):
    """`tool key=value ...` -> (tool, args); None when the line is a git/shell/slash command."""
    head = cli.split()[0]
    if head not in stub.TOOLS:
        return None
    args = {}
    for k, v in re.findall(r'(\w+)=(\{[^}]*\}|"[^"]*"|\S+)', cli[len(head):]):
        args[k] = json.loads(v) if v[:1] in '{"' else v
    return head, args


KNOWN_BAD_CLI = {
    "read-idea": "agent_get takes `agent` (an app name), not `ref`: the guide says `agent_get ref=app:onboarding ...`",
    "run-polar": "workflow_run takes `args`, not `inputs`: the guide says `inputs={\"effort\":\"quick\"}`",
}


@pytest.mark.parametrize("sid", [s for s, st in STEPS.items() if _tool_call(st["cli"])])
def test_cli_line_is_a_valid_tool_call(sid, request):
    if sid in KNOWN_BAD_CLI:
        request.applymarker(pytest.mark.xfail(strict=True, reason=KNOWN_BAD_CLI[sid]))
    tool, args = _tool_call(STEPS[sid]["cli"])
    props = stub.TOOLS[tool][1]["properties"]
    assert set(args) <= set(props), f"{tool} has no {sorted(set(args) - set(props))}"
    assert all(r in args for r in stub.TOOLS[tool][1]["required"])


@pytest.mark.xfail(strict=True, reason="#269's iterate prompt takes a workflow ref; the guide's iterate step passes "
                                       "experiment:onboarding/evolve_case (and says it edits experiments/evolve_case.yaml)")
def test_iterate_step_slash_command_is_accepted():
    m = re.match(r"^/mcp__lumid__(\w+)\s+(\S+)$", STEPS["iterate"]["cli"])
    stub.prompt_text(m.group(1), {"ref": m.group(2)})


@pytest.mark.xfail(strict=True, reason="Studio reads git_pushed as a BRANCH glob (guide.ts globMatch on pushed branch "
                                       "names); #269's tutorial checks 'a commit touching <glob>' (a path)")
def test_tutorial_reads_git_pushed_as_a_branch_glob():
    rule = next(ln for ln in stub.prompt_text("tutorial", {}).splitlines() if "git_pushed" in ln)
    assert "branch" in rule


def test_draft_step_names_a_cc_branch_and_draft_run_runs_at_it():
    br = STEPS["draft"]["done_when"]["git_pushed"]
    assert br == "cc/*"
    assert "git_ref=cc/my-first-workflow" in STEPS["draft-run"]["cli"]
    assert STEPS["draft-run"]["done_when"] == {"draft_run": "solve_case"}
