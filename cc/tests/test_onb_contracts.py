"""The guide (onboarding guide/lumid-101.yaml) against what reads it: Studio's rail (lumid-auth-ui #698), the MCP
tutorial and tools (LumidOS #269), and the copies this repo keeps.

A known mismatch is a strict xfail naming it: when it is fixed the test XPASSes, fails, and the mark goes.
(The guide/MCP ones found in the first review are fixed: app guide e685055, LumidOS #269 f2239fc.)
Drift tests compare with local checkouts and skip when they are absent:
  CC_ONB_APP_SRC   the onboarding app checkout          (default /proj/onboarding-work/app-repo)
  CC_ONB_APP_REF   the app version the fixture follows   (default: its newest v* tag)
  CC_UI_ROOT       lumid-auth-ui at #698 (onb/ui)        (default /proj/lumid_ui-wt-onb-ui)
  CC_LUMIDOS_ROOT  LumidOS at #269 (onb/os-mcp)          (default /proj/lumidos-wt-onb-mcp)
"""
import ast
import importlib.util
import json
import os
import re
import subprocess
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
# lumid-auth-ui #698 src/lib/guide.ts: GUIDE_TARGETS and DONE_KINDS (app.fork: the app guide's dfe4452).
GUIDE_TARGETS = {"app.install", "app.fork", "app.credentials", "workflow.run", "workflow.canvas", "workflow.stage", "run.result",
                 "run.why", "experiments.tab", "experiments.verdict", "services.page", "claude_code.button",
                 "tokens.create", "guide.resume"}
DONE_KINDS = {"installed", "run_succeeded", "run_scored", "stage_seen", "cc_token_exists", "git_pushed", "draft_run",
              "experiment_verdict", "manual"}
DO_KINDS = {"install", "fork", "run", "open"}   # `inputs` goes with run

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None
need_yaml = pytest.mark.skipif(yaml is None, reason="PyYAML not installed")


# ── the copies this repo keeps ────────────────────────────────────────────────

def _app_ref() -> str:
    """The app version the fixture follows: CC_ONB_APP_REF, else the newest v* tag of the checkout (what is
    published), else its HEAD. Not the working tree: the app's author commits ahead of a release, and an unreleased
    commit is not what users get (v0.2.34-1-g3a74ab0 broke the copy test while v0.2.34 was the live app)."""
    if os.environ.get("CC_ONB_APP_REF"):
        return os.environ["CC_ONB_APP_REF"]
    tags = subprocess.run(["git", "-C", str(APP_SRC), "tag", "-l", "v*", "--sort=-v:refname"],
                          capture_output=True, text=True).stdout.split()
    return tags[0] if tags else "HEAD"


def _app_file(ref: str, rel: str) -> bytes:
    return subprocess.run(["git", "-C", str(APP_SRC), "show", f"{ref}:{rel}"], capture_output=True, check=True).stdout


@pytest.mark.skipif(not (APP_SRC / ".git").exists(), reason="no onboarding app checkout (CC_ONB_APP_SRC)")
@pytest.mark.parametrize("rel", FILES)
def test_fixture_matches_the_app(rel):
    ref = _app_ref()
    assert (FIXTURE / rel).read_bytes() == _app_file(ref, rel), \
        f"{rel} drifted from the app at {ref}: python3 -m cc.lib.onb_fixture {APP_SRC} {ref}"


@pytest.mark.skipif(not (APP_SRC / ".git").exists(), reason="no onboarding app checkout (CC_ONB_APP_SRC)")
def test_fixture_names_the_app_commit_it_was_copied_from():
    ref = _app_ref()
    sha = subprocess.run(["git", "-C", str(APP_SRC), "rev-parse", f"{ref}^{{commit}}"],
                         capture_output=True, text=True, check=True).stdout.strip()
    assert json.loads((FIXTURE / "SOURCE.json").read_text())["commit"] == sha, \
        f"SOURCE.json is not the app at {ref}: python3 -m cc.lib.onb_fixture {APP_SRC} {ref}"


@need_yaml
def test_json_copies_match_the_yaml():
    assert GUIDE_DOC == yaml.safe_load((FIXTURE / "guide" / f"{GUIDE}.yaml").read_text())
    assert json.loads((FIXTURE / "app.json").read_text()) == app_summary(FIXTURE)


need_ui = pytest.mark.skipif(not (UI_ROOT / "src/lib/guide.ts").is_file(), reason="no lumid-auth-ui #698 checkout (CC_UI_ROOT)")


@need_ui
def test_studio_targets_and_done_kinds_match():
    src = (UI_ROOT / "src/lib/guide.ts").read_text()
    targets = set(re.findall(r'"([a-z_]+\.[a-z_]+)"', src.split("export const GUIDE_TARGETS", 1)[1].split("] as const", 1)[0]))
    kinds = set(re.findall(r'"([a-z_]+)"', src.split("export const DONE_KINDS", 1)[1].split("] as const", 1)[0]))
    assert targets == GUIDE_TARGETS and kinds == DONE_KINDS


@need_ui
def test_studio_builtin_guide_is_the_apps():
    builtin = UI_ROOT / "src/lib/guide-fixtures/lumid-101.yaml"
    if builtin.read_bytes() != (FIXTURE / "guide" / f"{GUIDE}.yaml").read_bytes():
        commit = json.loads((FIXTURE / "SOURCE.json").read_text())["commit"][:7]
        pytest.xfail(f"Studio's built-in guide is behind the app ({commit}): lumid-auth-ui #698 has not resynced it yet")


@pytest.mark.skipif(not (OS_ROOT / "sdk/ops/guides.py").is_file(), reason="no LumidOS #269 checkout (CC_LUMIDOS_ROOT)")
@need_ui
def test_mcp_and_studio_read_the_guide_from_the_same_route():
    """Finding 9, fixed in #269 e6534a8: guide_get reads /me/apps/:app/files like Studio's rail; /bundle only on 400."""
    py = (OS_ROOT / "sdk/ops/guides.py").read_text()
    body = py.split("def _read_guide", 1)[1].split("\ndef ", 1)[0]
    assert body.index("/files\"") < body.index("/bundle\"") and "== 400" in body
    ui = (UI_ROOT / "src/components/guide/useGuide.tsx").read_text()
    assert "me.appFile(app, `guide/${gid}.yaml`)" in ui
    assert "/files?path=" in (UI_ROOT / "src/api/me.ts").read_text()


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
        if st.get("do"):
            assert set(st["do"]) - {"inputs"} <= DO_KINDS and len(set(st["do"]) - {"inputs"}) == 1, sid


def test_own_copy_can_be_done_from_studio():
    # dfe4452: Studio's "Make my own copy" control (anchor app.fork) opens a confirm; Claude Code uses app_fork.
    st = STEPS["own-copy"]
    assert st["show"] == {"target": "app.fork"} and st["do"] == {"fork": True} and st["done_when"] == {"manual": True}


def test_read_idea_links_to_its_page_and_rings_nothing():
    # Was show.target guide.resume, which is drawn only while the rail is hidden (fixed in the app, e685055).
    # v0.2.28 keeps one page, Start here, which now carries the idea.
    assert STEPS["read-idea"]["show"] == {"page": "start"}


def test_four_examples_are_four_stage_chains_ending_in_a_measurement():
    wfs = json.loads((FIXTURE / "app.json").read_text())["workflows"]
    for wf in EXAMPLES:
        st = wfs[wf]["stages"]
        assert [s["id"] for s in st] == STAGES, wf
        assert [bool(s.get("module")) for s in st] == [False, False, False, True], wf


# ── the guide's `cli` lines, against #269's tools and prompts ─────────────────

def _tool_call(cli: str):
    """`tool key=value ...` -> (tool, args); None when the line is a git/shell/slash command.

    A run step reads "workflow_run ... wait_sec=240, then run_get ref=run:... every few minutes" (app v0.2.19):
    the call is the part before ", then"; _follow_up checks the rest.
    Since v0.2.34 the own-workflow run step (draft-run, run-own since v0.2.35) opens with a condition ("If a run ...
    already finished, ... no new run. Else workflow_run ... git_ref=<the cc/ branch you pushed> ..."): the call is the
    one after "Else", and a <placeholder> is one value."""
    m = re.match(r"If\b.*?\bElse\s+(?=\w)", cli)
    if m:
        cli = cli[m.end():]
    cli = cli.split(", then ", 1)[0]
    head = cli.split()[0]
    if head not in stub.TOOLS:
        return None
    first = re.split(r",\s*then\b", cli, maxsplit=1)[0]
    args = {}
    for k, v in re.findall(r'(\w+)=(\{[^}]*\}|"[^"]*"|<[^>]*>|[^\s,]+)', first[len(head):]):
        args[k] = json.loads(v) if v[:1] in '{"' else v
    return head, args


def _follow_up(cli: str):
    """The call after ", then" in a run step's cli line (None when there is none)."""
    if ", then " not in cli:
        return None
    rest = cli.split(", then ", 1)[1]
    return _tool_call(re.sub(r"\s+every few minutes.*$", "", rest))


def test_run_steps_start_with_a_short_wait_then_poll_the_run():
    """Claude Code drops a tool call silent for 300 s, so a run step waits at most 240 s, then polls run_get."""
    runs = [sid for sid, st in STEPS.items() if (_tool_call(st["cli"]) or ("",))[0] == "workflow_run"]
    assert sum(_follow_up(STEPS[sid]["cli"]) is not None for sid in runs) >= 5, "the examples and the draft run poll"
    for sid in runs:
        tool, args = _tool_call(STEPS[sid]["cli"])
        assert int(args.get("wait_sec", 0)) <= 240, sid
        follow = _follow_up(STEPS[sid]["cli"])
        if follow is None:  # a short run (Check my setup) ends inside its wait
            continue
        assert follow[0] == "run_get", sid
        if "ref" not in follow[1]:
            # v0.2.34 (app 37746e2): your own workflow's run is followed by the ref workflow_run returned, not
            # @latest, which can be another branch's run of the same workflow (run-own since v0.2.35).
            assert sid == "run-own" and "run_get with the run ref it returned" in STEPS[sid]["cli"], sid
            continue
        wf = args["ref"].split("/", 1)[1]
        assert follow[1]["ref"] == f"run:onboarding/{wf}@latest", sid
        stub.parse_ref(follow[1]["ref"], ("run", "workflow"))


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
    # Since v0.2.35 `say` is the Studio path (Add versions); the Claude Code path is the cli line, through git.
    st = STEPS["iterate"]
    assert not st["cli"].startswith("/mcp__lumid__iterate")
    assert "experiments/evolve_case.yaml" in st["cli"] and re.search(r"\bcc/ branch\b", st["cli"])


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


def test_make_your_own_workflow_is_copy_edit_run_merge():
    """v0.2.35: chapter 'Make your own workflow' is own-copy, copy-workflow, edit-steps, run-own, merge. Studio is the
    `say` path; the Claude Code path (what onb-4 walks) is each cli line."""
    implement = next(ch for ch in GUIDE_DOC["chapters"] if ch["id"] == "implement")
    assert [s["id"] for s in implement["steps"]] == ["own-copy", "copy-workflow", "edit-steps", "run-own", "merge"]
    copy = STEPS["copy-workflow"]
    assert copy["done_when"] == {"manual": True} and copy["cli"].startswith("(ask Claude Code) ")
    for want in ("workflows/solve_case.yaml", "workflows/my_case.yaml", "id my_case", "cc/ branch", "push"):
        assert want in copy["cli"], want
    edit = STEPS["edit-steps"]
    assert edit["done_when"] == {"manual": True} and edit["cli"].startswith("(ask Claude Code) explain")
    assert "workflows/my_case.yaml" in edit["cli"] and not _tool_call(edit["cli"])   # read-only: no tool, no run


def test_run_own_runs_my_case_once_and_merge_is_your_ff_merge():
    run = STEPS["run-own"]
    assert run["done_when"] == {"run_succeeded": "my_case"}
    assert run["show"] == {"target": "workflow.run", "workflow": "my_case"}
    # A finished run ticks the step: the tutor starts no second run (onb-4's second pass and onb-4-tick hold it to this).
    assert re.match(r"If a run of my_case already finished, the step is done: tick it, no new run\.", run["cli"])
    tool, args = _tool_call(run["cli"])
    assert (tool, args["ref"]) == ("workflow_run", "workflow:onboarding/my_case")
    # The draft run is optional (Studio's Save is live already): git_ref is the cc/ branch you pushed, as a placeholder.
    assert re.fullmatch(r"<[^>]*\bcc/[^>]*>", args["git_ref"]) and "for a draft run" in run["cli"]
    merge = STEPS["merge"]
    assert merge["done_when"] == {"manual": True}
    assert re.fullmatch(r"git switch main && git merge --ff-only <[^>]*\bcc/[^>]*> && git push", merge["cli"])
