"""The guide (onboarding guide/lumid-101.yaml) against what reads it: Studio's rail (lumid-auth-ui #698), the MCP
tutorial and tools (LumidOS #269), and the copies this repo keeps.

A known mismatch is a strict xfail naming it: when it is fixed the test XPASSes, fails, and the mark goes.
(The guide/MCP ones found in the first review are fixed: app guide e685055, LumidOS #269 f2239fc.)
Drift tests compare with local checkouts and skip when they are absent:
  CC_ONB_APP_SRC   the onboarding app checkout          (default /proj/onboarding-work/app-repo)
  CC_UI_ROOT       lumid-auth-ui at #698 (onb/ui)        (default /proj/lumid_ui-wt-onb-ui)
  CC_LUMIDOS_ROOT  LumidOS at #269 (onb/os-mcp)          (default /proj/lumidos-wt-onb-mcp)
"""
import ast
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
    """Word for word, including the app_get view=git / app_fork line and git_pushed as a branch on origin."""
    assert stub.prompt_text("tutorial", {}) == (OS_ROOT / "tests/golden/prompts/tutorial_default.txt").read_text()
    custom = (OS_ROOT / "tests/golden/prompts/tutorial_custom.txt").read_text()
    assert stub.prompt_text("tutorial", {"app": "mlsys-research", "guide": "tour-2"}) == custom


@pytest.mark.skipif(not (OS_ROOT / "sdk/ops").is_dir(), reason="no LumidOS #269 checkout (CC_LUMIDOS_ROOT)")
def test_stub_tools_take_269s_parameters():
    """Each stub tool's parameters are a subset of the #269 function's, with the same required ones, so a call the
    stub accepts is one the real server accepts. (`format` is the MCP layer's, not the function's.)"""
    defs = {}
    for f in sorted((OS_ROOT / "sdk/ops").glob("*.py")):
        for n in ast.parse(f.read_text()).body:
            if isinstance(n, ast.FunctionDef) and n.name in stub.TOOLS:
                a = n.args
                req = [x.arg for x in a.args[: len(a.args) - len(a.defaults)]]
                defs[n.name] = ({x.arg for x in a.args + a.kwonlyargs}, set(req))
    assert set(stub.TOOLS) <= set(defs), f"not in #269: {sorted(set(stub.TOOLS) - set(defs))}"
    for name, (_, schema) in stub.TOOLS.items():
        params, req = defs[name]
        assert set(schema["properties"]) - {"format"} <= params, name
        assert set(schema["required"]) == req, name


# ── the guide's own shape, against Studio ─────────────────────────────────────

def test_targets_and_done_kinds_are_studios():
    pages = {p["id"] for p in json.loads((FIXTURE / "app.json").read_text())["pages"]}
    for sid, st in STEPS.items():
        (kind,) = st["done_when"]
        assert kind in DONE_KINDS, sid
        show = st.get("show")
        if show is None:
            continue
        assert show.get("target") or show.get("page"), f"{sid}: show names neither a control nor a page"
        if show.get("target"):
            assert show["target"] in GUIDE_TARGETS, sid
        if show.get("page"):
            assert show["page"] in pages, f"{sid}: no app page {show['page']!r}"


def test_read_idea_links_to_its_page_and_rings_nothing():
    # Was show.target guide.resume, which is drawn only while the rail is hidden (fixed in the app, e685055).
    assert STEPS["read-idea"]["show"] == {"page": "idea"}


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


@pytest.mark.parametrize("sid", [s for s, st in STEPS.items() if _tool_call(st["cli"])])
def test_cli_line_is_a_valid_tool_call(sid):
    # read-idea (agent_get agent=) and run-polar (workflow_run args=) were wrong before e685055.
    tool, args = _tool_call(STEPS[sid]["cli"])
    props = stub.TOOLS[tool][1]["properties"]
    assert set(args) <= set(props), f"{tool} has no {sorted(set(args) - set(props))}"
    assert all(r in args for r in stub.TOOLS[tool][1]["required"])


def test_tool_cli_lines_run_against_the_stub(tmp_path, monkeypatch):
    """Every Lumid tool line of the guide, called as written against the stub: none is an error."""
    from cc.lib.onb import EVOLVE_CASE
    st = {"progress": {}, "runs": [], "experiments": {"evolve_case": EVOLVE_CASE}, "seq": 0}   # as if it ran
    monkeypatch.setattr(stub, "APP_DIR", str(FIXTURE))
    for sid, step in STEPS.items():
        call = _tool_call(step["cli"])
        # in guide order, so each run is there before the steps that read it; a draft run (git_ref) and the fork
        # need the fake xp.io: the onb-4 gate covers those
        if call and call[0] != "app_fork" and "git_ref" not in call[1]:
            stub.call(st, *call)


def test_slash_command_cli_lines_are_accepted():
    for sid, st in STEPS.items():
        if st["cli"].startswith("/mcp__lumid__"):
            m = re.match(r"^/mcp__lumid__(\w+)\s*(\S*)$", st["cli"])
            assert m, sid
            stub.prompt_text(m.group(1), {"ref": m.group(2)} if m.group(2) else {})


def test_iterate_step_is_a_git_change_to_the_experiment_file():
    # Was `/mcp__lumid__iterate experiment:onboarding/evolve_case`, which #269 refuses (workflow refs only).
    st = STEPS["iterate"]
    assert not st["cli"].startswith("/mcp__lumid__iterate")
    assert "experiments/evolve_case.yaml" in st["say"] and "git" in st["say"]


def test_iterate_prompt_still_takes_only_workflow_refs():
    with pytest.raises(ValueError, match="expected a workflow ref"):
        stub.prompt_text("iterate", {"ref": "experiment:onboarding/evolve_case"})


def test_own_copy_opens_the_git_chapter_with_app_fork():
    implement = next(ch for ch in GUIDE_DOC["chapters"] if ch["id"] == "implement")
    first = implement["steps"][0]
    assert first["id"] == "own-copy" and first["done_when"] == {"manual": True}
    assert _tool_call(first["cli"]) == ("app_fork", {"ref": "app:onboarding"})
    text = stub.prompt_text("tutorial", {})
    assert "app_get ref=app:onboarding view=git" in text and "only after I agree" in text


def test_tutorial_reads_git_pushed_as_a_branch_glob():
    # Studio matches git_pushed against pushed BRANCH names (guide.ts globMatch); #269 f2239fc says the same.
    rule = next(ln for ln in stub.prompt_text("tutorial", {}).splitlines() if "git_pushed" in ln)
    assert "branch matching" in rule and "git ls-remote --heads origin" in rule


def test_draft_step_names_a_cc_branch_and_draft_run_runs_my_case_at_it():
    assert STEPS["draft"]["done_when"]["git_pushed"] == "cc/*"
    assert "workflows/my_case.yaml" in STEPS["draft"]["say"] and "id my_case" in STEPS["draft"]["say"]
    branch = re.search(r"git switch -c (\S+)", STEPS["draft"]["cli"]).group(1)
    assert STEPS["draft-run"]["done_when"] == {"draft_run": "my_case"}
    tool, args = _tool_call(STEPS["draft-run"]["cli"])
    assert (tool, args["ref"], args["git_ref"]) == ("workflow_run", "workflow:onboarding/my_case", branch)
