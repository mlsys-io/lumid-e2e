"""The v0.2 dialog's two blocks (lumid-auth-ui #698 claude-code.ts) and their idempotent execution."""
import subprocess

import pytest

from cc.lib import blocks as B

APP = {"ref": "app:onboarding", "app": "onboarding", "clone_url": "https://xp.io/owner-sub/onboarding.git",
       "checkout": {"kind": "branch", "value": "main"}, "session_id": None, "is_owner": True}


def test_two_blocks_branch():
    b = B.render2(APP)
    assert len(b) == 2 and b[0] == B.ONCE_PER_MACHINE
    assert b[1].splitlines() == [
        "[ -d onboarding/.git ] || git clone -q https://xp.io/owner-sub/onboarding.git onboarding",
        "cd onboarding && git fetch -q origin && git switch main && git pull -q --ff-only",
        'claude "/mcp__lumid__open app:onboarding"',
    ]


def test_non_owner_is_pinned_to_the_published_tag():
    r = {**APP, "is_owner": False, "checkout": {"kind": "sha", "value": "v0.2.0"}}
    assert "cd onboarding && git fetch -q origin && git switch --detach v0.2.0" in B.render2(r)[1]


def test_chat_resumes_and_quotes():
    r = {**APP, "ref": "chat:t1", "checkout": {"kind": "branch", "value": "cc/t1"}, "session_id": "sid-1"}
    assert B.render2(r)[1].splitlines()[-1] == "claude --resume sid-1"
    assert B.sh("a b") == "'a b'" and B.sh("it's") == "'it'\\''s'" and B.sh("cc/x-1") == "cc/x-1"
    assert B.dq('/x "$y" `z`') == '"/x \\"\\$y\\" \\`z\\`"'


@pytest.mark.parametrize("ref,title", [("app:onboarding", "Open this app"), ("workflow:a/b", "Open this workflow"),
                                       ("run:a/b@1", "Open this run"), ("experiment:a/e#v", "Open this version"),
                                       ("chat:t", "Open this conversation")])
def test_open_title(ref, title):
    assert B.open_title(ref) == title


def test_block2_twice_reuses_the_clone(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "GIT_CONFIG_GLOBAL": str(tmp_path / "gc"),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@x"}
    g = lambda *a, cwd: subprocess.run(["git", *a], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout
    bare = tmp_path / "x" / "owner-sub" / "onboarding.git"
    bare.parent.mkdir(parents=True)
    g("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    (tmp_path / "gc").write_text(f'[url "file://{tmp_path / "x"}/"]\n\tinsteadOf = https://xp.io/\n')
    seed = tmp_path / "seed"
    seed.mkdir()
    g("init", "-q", "-b", "main", cwd=seed)
    (seed / "f").write_text("1")
    g("add", "f", cwd=seed)
    g("commit", "-qm", "1", cwd=seed)
    g("push", "-q", "https://xp.io/owner-sub/onboarding.git", "main", cwd=seed)
    work = tmp_path / "w"
    work.mkdir()
    b = B.render2(APP)
    one = B.execute([b[1]], work, env)
    two = B.execute([b[1]], work, env)
    assert one["cwd"] == two["cwd"] == work / "onboarding"
    assert [p.name for p in work.iterdir()] == ["onboarding"]
    assert one["deferred"] == two["deferred"] == ['claude "/mcp__lumid__open app:onboarding"']
    assert g("branch", "--show-current", cwd=one["cwd"]).strip() == "main"
