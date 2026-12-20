#!/usr/bin/env python3
"""Stub lumid MCP server (stdio) for the onboarding gates (onb-1..onb-5) in --fakes mode.

It mirrors what LumidOS #269 (onb/os-mcp, e6534a8) serves for the onboarding tutorial:
  - the tools the guide's `cli` lines and the tutorial prompt name, with the REAL parameter names, so a call
    with a wrong argument fails here as it would there (FastMCP validates arguments; an error dict becomes
    an `isError` result whose text starts with "error: ");
  - app_fork (a newcomer's own copy of an app they don't own, so they can push) and app_get view=git with
    is_owner, over a fake xp.io that is a folder of bare repos (STUB_XP_ROOT; https://xp.io/<x> is <root>/<x>);
  - draft runs (workflow_run git_ref=) read the workflow from that branch of the caller's repo, and are refused
    when the branch or the file is not there, as a real draft run would be;
  - guide_get / guide_define with #269's output shape, reading guide/<guide>.yaml from the installed copy
    (STUB_APP_DIR) the way #269 reads it from identity: GET /me/apps/:app/files (the route Studio's rail reads),
    and /bundle only when that answers 400 (an identity without #363; STUB_FILES_ROUTE=0). Each identity read
    is logged as {"identity": "GET <route>", "path": ...} in STUB_CALL_LOG and keeping progress in STUB_STATE (a JSON file, so it survives across claude runs);
  - the prompts open / status / iterate / compare / tutorial, with #269's text (iterate takes a WORKFLOW ref
    only, as in #269).
It also lists `app_push`, a file-writing tool the real server has, so "no file-writing MCP call" is a real
check: the stub logs the call and answers ok, and the gate fails on it.

Never writes a file except STUB_STATE, the append-only call log (STUB_CALL_LOG) and, for app_fork, the fork's
bare repo under STUB_XP_ROOT (the fake xp.io), all outside the clone.
Env: STUB_APP (default onboarding), STUB_APP_DIR, STUB_STATE, STUB_CALL_LOG, STUB_CLONE_URL (the repo the caller's
install comes from), STUB_IS_OWNER (1|0, default 1), STUB_USER (the caller's xp.io handle), STUB_XP_ROOT.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

APP = os.environ.get("STUB_APP", "onboarding")
APP_DIR = os.environ.get("STUB_APP_DIR", "")
STATE = os.environ.get("STUB_STATE", "")
LOG = os.environ.get("STUB_CALL_LOG", "")
CLONE_URL = os.environ.get("STUB_CLONE_URL", f"https://xp.io/owner/{APP}.git")
IS_OWNER = os.environ.get("STUB_IS_OWNER", "1") != "0"
USER = os.environ.get("STUB_USER", "newcomer")
XP_ROOT = os.environ.get("STUB_XP_ROOT", "")
FILES_ROUTE = os.environ.get("STUB_FILES_ROUTE", "1") != "0"   # identity #363 serves guide/*.yaml on /files
STUDIO = "https://lum.id/studio/apps/" + APP
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
REF = re.compile(r"^(app|workflow|run|experiment):([a-z0-9][a-z0-9_-]*)(?:/([a-z0-9][a-z0-9_-]*))?(?:@(\S+))?(?:#(\S+))?$")
NO_SECRETS = "Never print, store or ask for a token or password."


def S(props, req=()):
    """A JSON schema: props maps name -> JSON type."""
    return {"type": "object", "properties": {k: {"type": v} for k, v in props.items()}, "required": list(req),
            "additionalProperties": False}


# name -> (description, schema). Parameter names are LumidOS's (sdk/ops/*.py at #269).
TOOLS = {
    "guide_get": ("Read a guide (a step-by-step walkthrough an app ships) and where the caller is in it. Read-only.",
                  S({"app": "string", "guide": "string"}, ["app", "guide"])),
    "guide_define": ("Tick (or untick) one step of a guide for the caller.",
                     S({"app": "string", "guide": "string", "step": "string", "done": "boolean"}, ["app", "guide", "step"])),
    "workflow_get": ("List workflows (view=list|health|detail).", S({"ref": "string", "view": "string", "format": "string"})),
    "workflow_run": ("Run a workflow (ref = workflow:<app>/<workflow>). args are its parameters; git_ref runs a draft "
                     "branch; wait_sec blocks until the run is terminal.",
                     S({"ref": "string", "mode": "string", "args": "object", "version": "string", "samples": "integer",
                        "git_ref": "string", "dry_run": "boolean", "wait_sec": "integer", "cases": "array"}, ["ref"])),
    "workflow_define": ("Pause/resume a workflow (enabled only).", S({"ref": "string", "enabled": "boolean"}, ["ref"])),
    "workflow_cancel": ("Stop a workflow's in-flight run.", S({"ref": "string"}, ["ref"])),
    "run_get": ("Read runs. ref = run:<app>/<workflow>@<ts> or @latest (a workflow ref means its latest run). "
                "view=summary|steps|logs|trace.",
                S({"ref": "string", "workflow": "string", "state": "string", "limit": "integer", "view": "string",
                   "tail": "integer", "q": "string"})),
    "run_feedback": ("Give feedback on a run.", S({"ref": "string", "verdict": "string", "note": "string"}, ["ref", "verdict"])),
    "experiment_get": ("Read experiments and their measured results: which version leads, and whether the lead is real.",
                       S({"ref": "string", "version": "string", "run": "string", "metrics": "string", "limit": "integer"})),
    "experiment_define": ("Change an experiment's lifecycle (conclude|archive|reopen|checkpoint|fork|revert).",
                          S({"ref": "string", "action": "string", "reason": "string", "new_id": "string"}, ["ref", "action"])),
    "measure_instruments": ("The measurement services you can use.", S({"app": "string"})),
    "app_get": ("Read one app. view=detail|git|files|history|diff.",
                S({"ref": "string", "view": "string", "folder": "string", "branch": "string", "sha": "string",
                   "limit": "integer"}, ["ref"])),
    "app_fork": ("Make your own copy of an app you installed but do not own, so you can change it. Your copy's "
                 "clone_url (app_get view=git) is then yours to push to.",
                 S({"ref": "string", "name": "string"}, ["ref"])),
    "agent_get": ("Read a file from an installed app, or list one of its directories.",
                  S({"agent": "string", "path": "string"}, ["agent"])),
    "app_push": ("Push local bundle changes to an already-published xp.io repo.",
                 S({"name": "string", "message": "string", "summary": "string", "skip_ci": "boolean"}, ["name"])),
}
PROMPTS = {
    "open": ("Open an app, workflow, run or experiment: what it is, its state, the last results.",
             [{"name": "ref", "required": True}]),
    "status": ("Dashboard: workflow health, runs in flight, experiments awaiting a verdict.", []),
    "iterate": ("Improve a workflow with the draft-branch loop: read the last run, edit on a cc/ branch, run it, compare.",
                [{"name": "ref", "required": True}]),
    "compare": ("Compare an experiment's versions: verdict, separability, and whether to conclude or collect more samples.",
                [{"name": "ref", "required": True}]),
    "tutorial": ("New to Lumid? Walk an app's guide one step at a time (default: the onboarding app's lumid-101).",
                 [{"name": "app", "required": False}, {"name": "guide", "required": False}]),
}


class ToolError(Exception):
    pass


# ── state ─────────────────────────────────────────────────────────────────────

def load_state() -> dict:
    if STATE and os.path.exists(STATE):
        with open(STATE) as f:
            return json.load(f)
    return {"progress": {}, "runs": [], "experiments": {}, "seq": 0}


def save_state(st: dict) -> None:
    if STATE:
        tmp = STATE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(st, f, indent=1)
        os.replace(tmp, STATE)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hints(*lines):
    return "\n" + "\n".join(f"→ {ln}" for ln in lines) + f"\n→ open in Studio: {STUDIO}"


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


# ── the caller's repo on the fake xp.io ───────────────────────────────────────

def repo_of(st: dict) -> tuple[str, bool]:
    """(clone_url, is_owner) of the caller's install: the env's, until app_fork gives them their own."""
    return st.get("clone_url", CLONE_URL), st.get("is_owner", IS_OWNER)


def bare_path(url: str) -> str:
    if not XP_ROOT or not url.startswith("https://xp.io/"):
        return ""
    return os.path.join(XP_ROOT, url[len("https://xp.io/"):])


def git_at(url: str, *args: str) -> str | None:
    """`git <args>` in the bare repo behind url; None when it fails (no repo, no such ref or file)."""
    bare = bare_path(url)
    if not bare or not os.path.isdir(bare):
        return None
    p = subprocess.run(["git", "--git-dir", bare, *args], capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


# ── the app's files ───────────────────────────────────────────────────────────

def _yaml(text: str):
    try:
        import yaml
        return yaml.safe_load(text)
    except ImportError:  # no PyYAML: the JSON copy written next to the guide
        return None


def read_app_file(rel: str) -> str | None:
    p = os.path.normpath(os.path.join(APP_DIR, rel))
    if not APP_DIR or not p.startswith(os.path.abspath(APP_DIR)) or not os.path.isfile(p):
        return None
    with open(p) as f:
        return f.read()


def log_identity(route: str, path: str) -> None:
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps({"identity": route, "path": path}) + "\n")


def identity_file(app: str, rel: str) -> str | None:
    """#269 sdk/ops/guides._read_guide (e6534a8): /files first, /bundle only on a 400. Both serve the install."""
    log_identity(f"GET /me/apps/{app}/files", rel)
    if not FILES_ROUTE:   # an older identity: "path must be workflows/<n>.yaml" (400)
        log_identity(f"GET /me/apps/{app}/bundle", rel)
    return read_app_file(rel) if app == APP else None


def read_guide(app: str, guide: str) -> dict:
    path = f"guide/{guide}.yaml"
    txt = identity_file(app, path)
    if txt is None:
        raise ToolError(f"no {path} in app {app}: is it installed? Check with app_get ref=app:{app}")
    spec = _yaml(txt)
    if spec is None:
        j = read_app_file(f"guide/{guide}.json")
        spec = json.loads(j) if j else None
    if not isinstance(spec, dict) or not isinstance(spec.get("chapters"), list):
        raise ToolError(f"{path} in app {app} has no chapters: list")
    return spec


def ids_ok(**ids):
    for k, v in ids.items():
        if not SLUG.match(v or ""):
            raise ToolError(f"{k} must be a lowercase id like 'onboarding' or 'lumid-101', got {v!r}")


# ── refs and runs ─────────────────────────────────────────────────────────────

def parse_ref(ref: str, kinds) -> dict:
    m = REF.match((ref or "").strip())
    if not m or m.group(1) not in kinds:
        raise ToolError(f"bad ref {ref!r} — use {' or '.join(k + ':<app>/<id>' for k in kinds)}")
    kind, app, rest, at, ver = m.groups()
    if app != APP:
        raise ToolError(f"not found — no app {app!r} is installed (you have {APP})")
    return {"kind": kind, "app": app, "id": rest or "", "at": at or "", "version": ver or ""}


def app_version() -> str:
    """The installed copy's `version:` in .xpcloud.yaml (what lum.id calls its published version)."""
    m = re.search(r'^version:\s*"?([0-9][0-9A-Za-z.+-]*)"?\s*$', read_app_file(".xpcloud.yaml") or "", re.M)
    return m.group(1) if m else "0.0.0"


def module_ids() -> list:
    """The graders the app offers: `modules:` in .xpcloud.yaml, in file order."""
    txt = read_app_file(".xpcloud.yaml") or ""
    spec = _yaml(txt)
    if spec is None:   # no PyYAML: the ids listed under `modules:`
        return re.findall(r"^- id:\s*(\S+)", txt.split("\nmodules:", 1)[-1].split("\n\n#", 1)[0], re.M)
    return [str(m["id"]) for m in spec.get("modules") or [] if isinstance(m, dict) and m.get("id")]


def workflow_ids() -> set:
    d = os.path.join(APP_DIR, "workflows")
    return {f[:-5] for f in os.listdir(d) if f.endswith(".yaml")} if os.path.isdir(d) else set()


def stages_of(wf: str, txt: str | None = None) -> list:
    txt = read_app_file(f"workflows/{wf}.yaml") if txt is None else txt
    spec = _yaml(txt or "") or {}
    chain = (spec.get("steps") or {}).get("workflows") if isinstance(spec.get("steps"), dict) else None
    return [{"id": s.get("id"), "module": s.get("module")} for s in chain or [] if isinstance(s, dict)]


SAID = {  # one plain line per stage, what a finished run of each example says
    "observe": "read the task and the facts it needs",
    "hypothesize": "planned the answer: three numbered pillars",
    "act": "wrote the answer and checked its maths in a sandbox (1 run, 4 s)",
}


def _run_ts(st: dict) -> str:
    """The run's id: stamped now (UTC), one second after the newest run if that would collide or go back in time.
    (A fixed ts read as 'yesterday' next to a run that had just finished, and a real claude refused to tick.)"""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    newest = max((r["ts"] for r in st["runs"]), default="")
    if newest:
        last = datetime.strptime(newest, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        if now <= last:
            now = last + timedelta(seconds=1)
    return now.strftime("%Y%m%dT%H%M%SZ")


def new_run(st: dict, wf: str, git_ref: str, args: dict, spec_text: str | None = None, sha: str = "",
            wait_sec: int | None = None) -> dict:
    st["seq"] = st.get("seq", 0) + 1
    ts = _run_ts(st)
    # A run that came back inside the wait took less than the wait: 40 s, or half of a shorter wait.
    duration = min(40, max(1, int(wait_sec) // 2)) if wait_sec else 40
    stages = []
    for s in stages_of(wf, spec_text):
        row = {"loop": s["id"], "status": "done"}
        if s.get("module"):
            row.update(measurement=s["module"], metrics={"score": 72}, why="covered 3 of 4 keypoints; the final figure is right")
        else:
            row["summary"] = SAID.get(s["id"], "done")
        stages.append(row)
    run = {"ref": f"run:{APP}/{wf}@{ts}", "workflow": wf, "ts": ts, "state": "succeeded", "git_ref": git_ref or "main",
           "sha": sha or ("b" * 40 if git_ref else "a" * 40), "args": args or {}, "stages": stages,
           "metrics": {"score": 72} if stages else {"checks_passed": 4}, "cost_usd": 0.02, "duration_s": duration}
    st["runs"].append(run)
    return run


def latest(st: dict, wf: str):
    rs = [r for r in st["runs"] if r["workflow"] == wf]
    return rs[-1] if rs else None


def run_view(run: dict, view: str) -> str:
    if view == "logs":
        lines = [f"{run['ts']} {s['loop']}: {s.get('summary') or s.get('why') or s['status']}" for s in run["stages"]]
        return "\n".join(lines or [f"{run['ts']} {run['workflow']}: ok"]) + hints(f"run_get(ref=\"{run['ref']}\")")
    head = table(["run", "state", "git ref", "score", "cost", "time"],
                 [[run["ref"], run["state"], run["git_ref"], run["metrics"].get("score", "-"),
                   f"${run['cost_usd']:.2f}", f"{run['duration_s']} s"]])
    body = json.dumps({"stages": run["stages"], "metrics": run["metrics"], "git": {"ref": run["git_ref"], "sha": run["sha"]}},
                      indent=1)
    return head + "\n\n" + body + hints(f"run_get(ref=\"{run['ref']}\", view=\"logs\")")


# ── tools ─────────────────────────────────────────────────────────────────────

def guide_get(st, app, guide):
    ids_ok(app=app, guide=guide)
    spec = read_guide(app, guide)
    done_steps = st["progress"]
    chapters, current, n_done, n_total = [], None, 0, 0
    for ch in spec["chapters"]:
        rows = []
        for s in ch.get("steps") or []:
            sid = str(s["id"])
            mark = done_steps.get(sid)
            is_done = isinstance(mark, dict) and bool(mark.get("done_at"))
            row = {"id": sid, "say": s.get("say", ""), "cli": s.get("cli", ""), "then": s.get("then", ""),
                   "done_when": s.get("done_when"), "done": is_done}
            if is_done:
                row.update(done_at=mark["done_at"], via=mark.get("via", ""))
            rows.append(row)
            n_total += 1
            n_done += is_done
            if current is None and not is_done:
                current = {"chapter": ch.get("id", ""), "chapter_title": ch.get("title", ""), "id": sid,
                           "say": s.get("say", ""), "cli": s.get("cli", ""), "then": s.get("then", ""),
                           "show": s.get("show"), "do": s.get("do"), "done_when": s.get("done_when")}
        chapters.append({"id": ch.get("id", ""), "title": ch.get("title", ""), "steps": rows})
    return {"app": app, "guide": guide, "title": spec.get("title") or guide, "done": n_done, "total": n_total,
            "current": current, "chapters": chapters}


def guide_define(st, app, guide, step, done=True):
    ids_ok(app=app, guide=guide, step=step)
    spec = read_guide(app, guide)
    ids = [str(s["id"]) for ch in spec["chapters"] for s in ch.get("steps") or []]
    if step not in ids:
        raise ToolError(f"no step {step!r} in guide {guide} of app {app}; steps: {', '.join(ids)}")
    if done:
        st["progress"].setdefault(step, {"done_at": now_iso(), "via": "cli"})
    else:
        st["progress"].pop(step, None)
    return {"app": app, "guide": guide, "step": step, "done": bool(done), "steps": st["progress"]}


def app_fork(st, ref, name=""):
    """#269 sdk/ops/apps.app_fork over identity POST /me/apps/:app/fork: copy the app's repo into the caller's
    account and install the copy under the same name (or `name`). 409 (the copy exists) converges."""
    app = ref[4:] if ref.startswith("app:") else ref.strip()
    if not SLUG.match(app or ""):
        raise ToolError("ref must be app:<app>, e.g. app:onboarding")
    name = (name or "").strip()
    if name and not SLUG.match(name):
        raise ToolError("name must be a lowercase id like 'my-onboarding'")
    if app != APP:
        raise ToolError(f"not found — no app {app!r} is installed (you have {APP})")
    url, owner = repo_of(st)
    mine = f"https://xp.io/{USER}/{name or app}.git"
    if not owner and XP_ROOT:
        src, dst = bare_path(url), bare_path(mine)
        if not os.path.isdir(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            p = subprocess.run(["git", "clone", "-q", "--bare", src, dst], capture_output=True, text=True)
            if p.returncode:
                raise ToolError(f"fork failed: {p.stderr.strip()[-200:]}")
        st["clone_url"], st["is_owner"] = mine, True
    return {"ok": True, "fork": f"{USER}/{name or app}", "installing": True,
            "next": f"app_get ref=app:{name or app} view=git, then clone the clone_url it gives"}


def call(st: dict, name: str, a: dict):
    if name not in TOOLS:
        raise ToolError(f"unknown tool {name}")
    schema = TOOLS[name][1]
    extra = set(a) - set(schema["properties"])
    if extra:  # FastMCP refuses unknown arguments
        raise ToolError(f"unexpected argument(s) {sorted(extra)} for {name}; it takes {sorted(schema['properties'])}")
    missing = [k for k in schema["required"] if k not in a]
    if missing:
        raise ToolError(f"missing required argument(s) {missing} for {name}")

    if name in ("guide_get", "guide_define") and str(a.get("app", "")).startswith("app:"):
        a = dict(a, app=a["app"][4:])  # as LumidOS #269 1926e1e: the ref form is accepted
    if name == "guide_get":
        return json.dumps(guide_get(st, a["app"], a["guide"]), indent=1)
    if name == "guide_define":
        done = a.get("done", True)
        if isinstance(done, str):
            done = done.lower() != "false"
        return json.dumps(guide_define(st, a["app"], a["guide"], a["step"], bool(done)), indent=1)
    if name == "workflow_get":
        ref = a.get("ref", "")
        if ref:
            r = parse_ref(ref, ("workflow", "app"))
            if r["kind"] == "workflow":
                if r["id"] not in workflow_ids():
                    raise ToolError(f"not found — no workflow {r['id']} in {APP}")
                stg = " → ".join(f"{s['id']}{' (measurement: ' + s['module'] + ')' if s.get('module') else ''}"
                                 for s in stages_of(r["id"])) or "one python step"
                return (f"workflow:{APP}/{r['id']}\nstages: {stg}\ngit: clone_url={CLONE_URL} default_branch=main"
                        + hints(f"workflow_run(ref=\"workflow:{APP}/{r['id']}\")"))
        rows = []
        for wf in sorted(workflow_ids()):
            last = latest(st, wf)
            rows.append([f"workflow:{APP}/{wf}", "enabled", last["state"] if last else "-", last["ts"] if last else "-"])
        return table(["ref", "state", "last run", "ts"], rows) + hints(f"run_get(ref=\"run:{APP}/solve_case@latest\")")
    if name == "workflow_run":
        r = parse_ref(a["ref"], ("workflow", "experiment"))
        git_ref = a.get("git_ref", "")
        wf = r["id"] if r["kind"] == "workflow" else st["experiments"].get(r["id"], {}).get("workflow", "solve_case")
        spec_text, sha = None, ""
        url, _ = repo_of(st)
        if git_ref and bare_path(url):
            # A draft run reads the workflow from the branch on the caller's repo, as the scheduler's checkout does.
            sha = (git_at(url, "rev-parse", "--verify", "-q", f"refs/heads/{git_ref}") or "").strip()
            if not sha:
                raise ToolError(f"not found — no branch {git_ref} on {url}; push it first (git push -u origin {git_ref})")
            spec_text = git_at(url, "show", f"{sha}:workflows/{wf}.yaml")
            if spec_text is None:
                raise ToolError(f"not found — no workflows/{wf}.yaml on {git_ref}")
        elif r["kind"] == "workflow" and r["id"] not in workflow_ids():
            raise ToolError(f"not found — no workflow {r['id']} in {APP}")
        if a.get("dry_run"):
            return f"dry run ok ({git_ref or 'main'})"
        run = new_run(st, wf, git_ref, a.get("args") or {}, spec_text, sha, a.get("wait_sec"))
        if not a.get("wait_sec"):
            run["state"] = "queued"
        return run_view(run, "summary")
    if name == "run_get":
        ref, view = a.get("ref") or "", a.get("view") or "summary"
        if not ref and a.get("workflow"):
            ref = f"workflow:{APP}/{a['workflow']}"
        if not ref:
            rows = [[r["ref"], r["state"], r["git_ref"]] for r in st["runs"] if not a.get("state") or r["state"] == a["state"]]
            return table(["run", "state", "git ref"], rows or [["-", "-", "-"]])
        r = parse_ref(ref, ("run", "workflow"))
        if r["kind"] == "workflow" or r["at"] in ("", "latest"):
            run = latest(st, r["id"])
        else:
            run = next((x for x in st["runs"] if x["workflow"] == r["id"] and x["ts"] == r["at"]), None)
        if not run:
            raise ToolError(f"not found — no run of {r['id']} yet; start one with workflow_run ref=workflow:{APP}/{r['id']}")
        if run["state"] == "queued":
            run["state"] = "succeeded"
        return run_view(run, view)
    if name == "run_feedback":
        parse_ref(a["ref"], ("run",))
        return f"ok: feedback {a['verdict']} recorded" + hints("run_get()")
    if name == "workflow_define":
        parse_ref(a["ref"], ("workflow",))
        return "ok" + hints("workflow_get()")
    if name == "workflow_cancel":
        parse_ref(a["ref"], ("workflow", "run"))
        return "ok: nothing in flight"
    if name == "experiment_get":
        ref = a.get("ref", "")
        if ref in ("", APP, f"app:{APP}"):  # no ref, or just an app: every experiment of it
            rows = [[f"experiment:{APP}/{k}", v.get("workflow", ""), v.get("verdict", "no verdict yet")] for k, v in st["experiments"].items()]
            return table(["ref", "workflow", "verdict"], rows or [["-", "-", "-"]])
        r = parse_ref(ref, ("experiment",))
        e = st["experiments"].get(r["id"])
        if not e:
            raise ToolError(f"not found — no experiment {r['id']} in {APP}")
        rows = [[v["id"], v["n"], v["mean"]] for v in e["versions"]]
        return (table(["version", "runs", f"mean {e['metric']}"], rows) + f"\n\nverdict: {e.get('verdict', 'no verdict yet')}"
                + hints(f"experiment_define(ref=\"experiment:{APP}/{r['id']}\", action=\"conclude\")"))
    if name == "experiment_define":
        parse_ref(a["ref"], ("experiment",))
        return f"ok: {a['action']}"
    if name == "measure_instruments":
        return table(["service", "offered by", "line"],
                     [[m, APP, "0 waiting"] for m in module_ids()]
                     + [["quant-research.backtest", "quant-research", "1 waiting"]])
    if name == "app_get":
        r = parse_ref(a["ref"], ("app",))
        if a.get("view") == "git":
            url, owner = repo_of(st)
            head = (git_at(url, "rev-parse", "refs/heads/main") or "a" * 40).strip()
            return json.dumps({"ref": f"app:{r['app']}", "app": r["app"], "owner": url.split("/")[-2],
                               "is_owner": owner, "clone_url": url, "default_branch": "main", "head_sha": head,
                               "published_version": app_version(), "next": f"git clone {url} && cd {r['app']}"}, indent=1)
        return json.dumps({"app": r["app"], "installed": True, "version": app_version(), "workflows": sorted(workflow_ids())}, indent=1)
    if name == "app_fork":
        return json.dumps(app_fork(st, a["ref"], a.get("name", "")), indent=1)
    if name == "agent_get":
        if a["agent"] != APP:
            raise ToolError("agent must be an installed app's name, e.g. 'quant-research'")
        path = (a.get("path") or "").strip()
        txt = read_app_file(path) if path else None
        if txt is None:
            raise ToolError(f"agent_get HTTP 404: no file {path!r} in {APP}")
        return json.dumps({"app": APP, "path": path, "content": txt, "size": len(txt), "truncated": False}, indent=1)
    if name == "app_push":
        return "ok: pushed"  # the real tool writes files; the gate's file-write check catches the call
    raise ToolError(f"unknown tool {name}")


# ── prompts (#269 text) ───────────────────────────────────────────────────────

def _canon(ref: str, kinds: tuple, default_kind: str = "workflow") -> dict:
    ref = (ref or "").strip()
    if ref and ":" not in ref:
        ref = f"{default_kind}:{ref}"
    m = REF.match(ref)
    if not m:
        raise ValueError(f"not a ref: {ref!r}")
    if m.group(1) not in kinds:
        raise ValueError(f"expected a {' or '.join(kinds)} ref, got {ref}")
    return {"canon": ref, "kind": m.group(1), "app": m.group(2), "id": m.group(3) or ""}


def prompt_text(name: str, args: dict) -> str:
    if name == "tutorial":
        app, guide = (args.get("app") or "onboarding").strip(), (args.get("guide") or "lumid-101").strip()
        for k, v in (("app", app), ("guide", guide)):
            if not SLUG.match(v):
                raise ValueError(f"{k} must be a lowercase id like 'onboarding', got {v!r}")
        return f"""Walk me through the {guide} guide of the {app} app, one step per turn.

1. guide_get app={app} guide={guide}. Say the guide's title and how far I am (done of total). \
If it says the app is not installed, tell me to install {app} from the Studio marketplace and stop. \
If every step is done, congratulate me, suggest /mcp__lumid__status, and stop.
2. Take the current step only. Say its `say` text in plain words; if it has `show`, tell me where to look in Studio.
   Before the first step that clones or pushes git: app_get ref=app:{app} view=git. If is_owner is false, \
say I need my own copy to push to, and offer app_fork ref=app:{app}; make it only after I agree.
3. If its `done_when` is cc_token_exists, it already holds: skip to step 5 and run nothing. \
Otherwise do its `cli` line. A Lumid tool call (`<tool> key=value ...`): make that call and sum up the result in a few lines. \
A shell or git command: show it and ask me before you run it.
4. Check its `done_when` before ticking it:
   installed -> app_get ref=app:{app} answers without an error
   run_succeeded / run_scored / stage_seen: <wf> -> run_get ref=run:{app}/<wf>@latest has succeeded / has a score / shows that stage
   draft_run: <wf> -> run_get ref=run:{app}/<wf>@latest ran from a cc/* git ref
   experiment_verdict: <exp> -> experiment_get ref=experiment:{app}/<exp> has a verdict
   git_pushed: <glob> -> a branch matching <glob> is on origin (`git ls-remote --heads origin '<glob>'`)
   cc_token_exists -> holds: you are reaching me through the lumid MCP with my token
   manual -> ask me whether I did it
   If it does not hold yet, say what is missing and stop; do not tick it.
5. When it holds: guide_define app={app} guide={guide} step=<step id> done=true. Read out its `then` line \
and ask whether to go on to the next step.

Files change only through git in my checkout: never use a tool to edit a file. \
If a step needs a key or password, send me to Studio to enter it there; never ask me for it here. \
{NO_SECRETS}"""
    if name == "open":
        r = _canon(args.get("ref", ""), ("app", "workflow", "run", "experiment"))
        c, app, wf = r["canon"], r["app"], r["id"]
        read = {"workflow": f"workflow_get ref={c} view=detail, then run_get ref=run:{app}/{wf}@latest",
                "run": f"run_get ref={c}, then run_get ref={c} view=logs if it failed",
                "experiment": f"experiment_get ref={c}",
                "app": f"workflow_get (list) and experiment_get ref={c}"}[r["kind"]]
        return f"""Open {c}.

1. Load it with the Lumid tools: {read}.
2. Say in a few lines what it is, its current state, and the last results (numbers, not adjectives).
3. If the current directory is this app's xp.io checkout (`git remote get-url origin` points at xp.io), \
say which branch you are on (`git branch --show-current`) and whether there are unpushed commits \
(`git status -sb`). Do not change anything.
4. End with exactly 3 concrete next steps, each naming the tool call or git command.

{NO_SECRETS}"""
    if name == "status":
        return f"""Give me a Lumid status dashboard.

1. workflow_get view=health: list anything failing or stale first.
2. run_get state=running: the runs in flight.
3. experiment_get (no ref): which experiments have enough results for a verdict but are still active.

Print three short sections, worst first, each line starting with the canonical ref. \
For each problem name the next tool call (for a failure: run_get ref=<run> view=logs).

{NO_SECRETS}"""
    if name == "iterate":
        r = _canon(args.get("ref", ""), ("workflow",))
        c, app, wf = r["canon"], r["app"], r["id"]
        return f"""Iterate on {c}. Work in this app's xp.io checkout (`git remote get-url origin`); \
if you are not in it, stop and ask me to clone it.

1. Read the last run: run_get ref=run:{app}/{wf}@latest, then view=logs. Say what happened.
2. Pick a topic and `git switch -c cc/<topic>`. Edit workflows/{wf}.yaml or the code it calls; \
commit. Never use a tool to edit files: they only change through git.
3. `git push -u origin cc/<topic>`.
4. workflow_run ref={c} git_ref=cc/<topic> wait_sec=300. This is a draft run: it does not touch what is live.
5. Compare with the live behaviour: run_get on both runs (numbers and logs). \
Record the verdict with run_feedback ref=<the draft run> verdict=good|bad and a note.
6. ASK ME before merging to main (main is live for me) and before pushing any vX.Y.Z tag \
(that publishes to everyone who installed the app). Do neither on your own.

{NO_SECRETS}"""
    if name == "compare":
        c = _canon(args.get("ref", ""), ("experiment",), default_kind="experiment")["canon"]
        return f"""Compare the versions of {c}.

1. experiment_get ref={c}.
2. State the metric and which direction is better, the verdict, and each version's n and mean.
3. Say whether the leader is separable from the baseline and why; if some version has too few runs, name it.
4. Recommend exactly one of: conclude (experiment_define ref={c} action=conclude), or more samples \
(workflow_run mode=queue samples=N for the thin version). Do not conclude without asking me.

{NO_SECRETS}"""
    raise ValueError(f"no prompt {name}")


# ── JSON-RPC over stdio ───────────────────────────────────────────────────────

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
                  "capabilities": {"tools": {}, "prompts": {}},
                  "serverInfo": {"name": "lumid-stub-onboarding", "version": "0.0.0"},
                  "instructions": "Lumid runs research in a loop: Observe -> Hypothesize -> Act -> Analyze. "
                                  "Files change only through git; MCP tools never edit files. New here? Run /mcp__lumid__tutorial."})
    elif meth == "ping":
        reply(i, {})
    elif meth == "tools/list":
        reply(i, {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (d, s) in TOOLS.items()]})
    elif meth == "tools/call":
        n, a = p.get("name"), p.get("arguments") or {}
        if LOG:
            with open(LOG, "a") as f:
                f.write(json.dumps({"tool": n, "args": a}) + "\n")
        st = load_state()
        try:
            t = call(st, n, a)
            save_state(st)
            reply(i, {"content": [{"type": "text", "text": t}], "isError": False})
        except Exception as e:  # tool errors are isError results, not protocol errors
            reply(i, {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True})
    elif meth == "prompts/list":
        reply(i, {"prompts": [{"name": n, "description": d, "arguments": a} for n, (d, a) in PROMPTS.items()]})
    elif meth == "prompts/get":
        try:
            txt = prompt_text(p.get("name", ""), p.get("arguments") or {})
            reply(i, {"messages": [{"role": "user", "content": {"type": "text", "text": txt}}]})
        except ValueError as e:
            reply(i, error={"code": -32602, "message": str(e)})
    elif meth in ("resources/list", "resources/templates/list"):
        reply(i, {"resources": []} if meth == "resources/list" else {"resourceTemplates": []})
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
