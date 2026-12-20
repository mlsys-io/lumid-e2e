# onboarding: how to work on this app

This app is Lumid's newcomer tutorial. A student runs four research loops, then builds and improves their own.
Write for an undergraduate: plain words, sentences of 20 words or fewer, no internal ids in prose, and every number measured.

## Files and actions
- Files change through **git** (commit, push; a `cc/<topic>` branch for drafts). Never write files through Lumid tools.
- Actions go through the **Lumid tools**: `workflow_run` (with `git_ref` for a draft), `run_get`, `experiment_get`, `measure`.
- Claude Code drops a tool call that is silent for 300 s. Start a run with `wait_sec` of 240 or less, then check it with `run_get` until it ends.
- `main` is live for the owner; a `vX.Y.Z` tag publishes. Bump `version` in `.xpcloud.yaml` with each tag.

## Layout (v2)
- `.xpcloud.yaml`: the header (data, services, the graders under `modules:`, pages). Edit this dotted file, never `xpcloud.yaml`.
- `workflows/<id>.yaml`: one workflow each. The four examples are chains of four stages:
  `observe` → `hypothesize` → `act` (Python stages in `commands/<example>_*.py`) → `analyze` (a `{module: …}` measurement).
- `experiments/<id>.yaml`: the last chapter's experiments (Improve it with AI).
- `guide/lumid-101.yaml`: the guide Studio's rail and `/mcp__lumid__tutorial` walk. `tests/test_guide.py` holds it to its contract.
- `ui/*.md`: the app's pages. HTML comments show as text there; do not use them.
- `data/frontiercs/`: the polar_express task, shipped unchanged (CC BY 4.0). The casebook is a mounted dataset (`data/seed/`).
- `gpu/chem-sim/`: the recipe for the chemistry example's simulator (the `gpu-chem-aimnet2` template; the operator builds it).
- `gpu/tweets/score.py`: the tweets example's vLLM batch, copied into its GPU sandbox (the `gpu-tweets-qwen35` template).

## Rules the code depends on
- Stages share the run's work folder (`_stage.work`); bulky things go there, and stages hand on short values.
- A stage output is clipped at 4000 characters. A deliverable for a grader goes through `_lumid.hand_on` (inline or as an artifact).
- A stage fails only by raising (`_stage.Stopped("words")`). A returned dict always counts as success.
- Sandboxes: `_sbx.open_box` (CPU) and `_sbx.open_gpu` (GPU) borrow lum.id's; `SBX_KEY` is an optional power-user override. Never put a key or token in a sandbox, a log or an error.
- GPU sandboxes publish no port: the work runs as a batch inside the box (files in, one command, files out).
  A template not on `_sbx.GPU_READY_TEMPLATES` (a template is listed once the GPU hosts have it) is never asked for: it stops the chemistry step in words, and the tweets step scores with the free model instead and says so. `ONBOARDING_GPU_FALLBACK=install` installs on `gpu-cuda` instead; it loads the hosts, so it is off by default.
- Graders (`grade_*.py`) are measurement services that run as the caller. They are the only code that reads an answer key.
- The knowledge graph is deferred in v0.2: write no lessons.

## Tests
`python -I -m pytest tests -q -p no:cacheprovider` must pass offline. The `lumid` fixture fakes lum.id (sandboxes, artifacts, the warehouse); any unfaked network call fails the test.
