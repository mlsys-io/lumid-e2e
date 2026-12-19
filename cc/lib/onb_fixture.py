"""The onboarding app's files the onb gates and spec 36 read: a byte-for-byte copy in fixtures/onboarding-app/.

The app (xp.io onboarding, layout v2) is the source of truth. Refresh the copy with

    python3 -m cc.lib.onb_fixture /proj/onboarding-work/app-repo [<commit>]

(with a commit: from `git archive <commit>` of that checkout, not its working tree), which copies FILES and writes guide/lumid-101.json (the guide as JSON, for the Playwright spec and for a
Python without PyYAML). cc/tests/test_onb_fixture.py fails when the copy drifts from the app checkout.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "fixtures" / "onboarding-app"
DEFAULT_SRC = Path("/proj/onboarding-work/app-repo")
GUIDE = "lumid-101"

FILES = [
    ".xpcloud.yaml",
    "CLAUDE.md",
    ".claude/skills/onboarding-tutor/SKILL.md",
    f"guide/{GUIDE}.yaml",
    "workflows/check_setup.yaml",
    "workflows/solve_case.yaml",
    "workflows/speed_up_polar.yaml",
    "workflows/tweet_signal.yaml",
    "workflows/reaction_mechanism.yaml",
    "workflows/bring_your_task.yaml",
    "experiments/evolve_case.yaml",
    "experiments/evolve_signal.yaml",
    "ui/start.md",
    "ui/idea.md",
    "ui/platform.md",
    "ui/storage.md",
    "ui/glossary.md",
    "ui/troubleshooting.md",
]
# The four examples, easiest first: each is a chain observe -> hypothesize -> act -> analyze (a measurement).
EXAMPLES = ["solve_case", "speed_up_polar", "tweet_signal", "reaction_mechanism"]
STAGES = ["observe", "hypothesize", "act", "analyze"]


def _yaml_load(text: str):
    import yaml  # noqa: PLC0415 (only the sync and the drift test need it)
    return yaml.safe_load(text)


def load_guide(root: Path = FIXTURE) -> dict:
    """The guide as a dict: from the JSON copy (no PyYAML needed), else the YAML."""
    j = root / "guide" / f"{GUIDE}.json"
    if j.is_file():
        return json.loads(j.read_text())
    return _yaml_load((root / "guide" / f"{GUIDE}.yaml").read_text())


def guide_steps(guide: dict) -> list[tuple[dict, dict]]:
    """Every (chapter, step) pair in file order."""
    return [(ch, st) for ch in guide.get("chapters") or [] for st in ch.get("steps") or []]


def sync(src: Path, commit: str = "") -> list[str]:
    """Copy FILES from an app checkout (or one commit of it) into the fixture and rewrite the JSON guide.
    Returns what changed."""
    if commit:
        import tarfile
        import tempfile
        with tempfile.TemporaryDirectory(prefix="onb-fixture-") as tmp:
            tar = subprocess.run(["git", "-C", str(src), "archive", commit, "--", *FILES],
                                 capture_output=True, check=True).stdout
            out = Path(tmp) / "src"
            out.mkdir()
            tar_path = Path(tmp) / "app.tar"
            tar_path.write_bytes(tar)
            with tarfile.open(tar_path) as t:
                t.extractall(out, filter="data")
            sha = subprocess.run(["git", "-C", str(src), "rev-parse", commit + "^{commit}"],
                                 capture_output=True, text=True, check=True).stdout.strip()
            return _sync(out, sha)
    sha = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return _sync(src, sha)


def _sync(src: Path, sha: str) -> list[str]:
    changed = []
    for rel in FILES:
        a, b = src / rel, FIXTURE / rel
        if not b.exists() or a.read_bytes() != b.read_bytes():
            b.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(a, b)
            changed.append(rel)
    g = _yaml_load((FIXTURE / "guide" / f"{GUIDE}.yaml").read_text())
    (FIXTURE / "guide" / f"{GUIDE}.json").write_text(json.dumps(g, indent=1, ensure_ascii=False) + "\n")
    (FIXTURE / "app.json").write_text(json.dumps(app_summary(FIXTURE), indent=1, ensure_ascii=False) + "\n")
    (FIXTURE / "SOURCE.json").write_text(json.dumps(
        {"app": "onboarding", "repo": "xp.io onboarding (layout v2)", "commit": sha, "files": FILES}, indent=1) + "\n")
    return changed


def app_summary(root: Path = FIXTURE) -> dict:
    """What spec 36 needs from the app, as JSON: its pages, each workflow's title and stages, the experiments."""
    spec = _yaml_load((root / ".xpcloud.yaml").read_text())
    pages = []
    for p in spec.get("pages") or []:
        md = (root / p["file"]).read_text()
        h1 = next((ln[2:].strip() for ln in md.splitlines() if ln.startswith("# ")), p.get("title", ""))
        pages.append({"id": p["id"], "title": p.get("title", ""), "heading": h1, "hidden": bool(p.get("hidden"))})
    workflows = {}
    for f in sorted((root / "workflows").glob("*.yaml")):
        w = _yaml_load(f.read_text())
        chain = (w.get("steps") or {}).get("workflows") if isinstance(w.get("steps"), dict) else None
        stages = [{"id": s.get("id"), **({"module": s["module"]} if s.get("module") else {})} for s in chain or []]
        workflows[w["id"]] = {"title": w.get("title", ""), "stages": stages}
    experiments = {}
    for f in sorted((root / "experiments").glob("*.yaml")):
        e = _yaml_load(f.read_text())
        experiments[e["id"]] = {"workflow": e.get("workflow"), "versions": [v["id"] for v in e.get("versions") or []]}
    modules = [{"id": m["id"], "title": m.get("title", "")} for m in spec.get("modules") or []]
    services = {k: v.get("use") for k, v in (spec.get("services") or {}).items()}
    return {"version": spec.get("version"), "pages": pages, "workflows": workflows, "experiments": experiments,
            "modules": modules, "services": services}


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    print("\n".join(sync(src, sys.argv[2] if len(sys.argv) > 2 else "")) or "no change")
