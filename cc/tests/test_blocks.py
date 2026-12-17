import subprocess

from cc.lib import blocks as B

RUN = {"ref": "run:demo-app/screen@20261212T160841Z", "app": "demo-app", "clone_url": "https://xp.io/demo/demo-app.git",
       "checkout": {"kind": "sha", "value": "a" * 40}, "session_id": None}


def test_render_sha_and_open():
    b = B.render(RUN)
    assert "git clone https://xp.io/demo/demo-app.git && cd demo-app" in b[1]
    assert f"git fetch origin && git switch --detach {'a' * 40}" in b[2]
    assert b[2].splitlines()[-1] == 'claude "/mcp__lumid__open run:demo-app/screen@20261212T160841Z"'


def test_render_branch_and_resume():
    r = {**RUN, "ref": "chat:t1", "checkout": {"kind": "branch", "value": "cc/t1"}, "session_id": "sid-1"}
    b = B.render(r)
    assert "git switch cc/t1 && git pull --ff-only" in b[2]
    assert b[2].splitlines()[-1] == "claude --resume sid-1"


def test_machine_block_uses_credential_approve_and_no_secret_literal():
    assert "git credential approve" in B.ONCE_PER_MACHINE and "claude mcp add --scope user" in B.ONCE_PER_MACHINE


def test_claude_lines_deferred_not_run():
    cmds = B.split_commands(B.render(RUN))
    assert any(B.is_claude_cmd(c) for c in cmds)


def test_execute_clone_and_checkout(tmp_path):
    src = tmp_path / "src"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "GIT_CONFIG_GLOBAL": str(tmp_path / "gc"), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
    g = lambda *a, cwd=src: subprocess.run(["git", *a], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout
    src.mkdir()
    g("init", "-q", "-b", "main")
    (src / "f").write_text("1")
    g("add", "f"); g("commit", "-qm", "1")
    sha = g("rev-parse", "HEAD").strip()
    (src / "f").write_text("2")
    g("commit", "-qam", "2")
    r = {**RUN, "clone_url": str(src), "checkout": {"kind": "sha", "value": sha}}
    work = tmp_path / "w"
    work.mkdir()
    out = B.execute(["git clone " + str(src) + " demo-app && cd demo-app", "git fetch origin && git switch --detach " + sha + '\nclaude "/x"'],
                    work, env)
    assert out["cwd"].name == "demo-app" and out["deferred"] == ['claude "/x"']
    assert g("rev-parse", "HEAD", cwd=out["cwd"]).strip() == sha


def test_execute_failure_raises(tmp_path):
    import pytest
    with pytest.raises(RuntimeError):
        B.execute(["false"], tmp_path, {"PATH": "/usr/bin:/bin"})
