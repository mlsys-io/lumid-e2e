import json

import pytest

from cc.lib import streamjson as sj

N = "mcp__lumid__"


def ev(*events):
    return sj.parse([json.dumps(e) for e in events])


INIT = {"type": "system", "subtype": "init", "mcp_servers": [{"name": "lumid", "status": "connected"}],
        "tools": [N + "workflow_get"], "slash_commands": [N + "open", N + "status"]}


def use(name, inp=None, id="t1"):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": id, "name": name, "input": inp or {}}]}}


def res(text, err=False, id="t1"):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": id, "content": text, "is_error": err}]}}


OK = {"type": "result", "subtype": "success", "is_error": False, "result": "done", "total_cost_usd": 0.01}
TABLE = "| ref | state |\n|---|---|\n| a | b |\n→ run_get(x)\n→ open in Studio: u"


def test_parse_skips_garbage():
    s = sj.parse(["", "not json", json.dumps(INIT)])
    assert len(s.events) == 1 and s.bad_lines == 1


def test_session_ok_and_failures():
    sj.assert_session_ok(ev(INIT, OK))
    with pytest.raises(sj.StreamAssertionError, match="not connected"):
        sj.assert_session_ok(ev({**INIT, "mcp_servers": [{"name": "lumid", "status": "failed"}]}, OK))
    with pytest.raises(sj.StreamAssertionError, match="no result"):
        sj.assert_session_ok(ev(INIT))
    with pytest.raises(sj.StreamAssertionError, match="is_error"):
        sj.assert_session_ok(ev(INIT, {**OK, "is_error": True}))
    with pytest.raises(sj.StreamAssertionError, match="empty"):
        sj.assert_session_ok(sj.parse(""))


def test_tools_called_short_and_full():
    s = ev(INIT, use(N + "workflow_get"), res(TABLE), OK)
    sj.assert_tools_called(s, ["workflow_get"])
    sj.assert_tools_called(s, [N + "workflow_get"])
    with pytest.raises(sj.StreamAssertionError, match="run_get"):
        sj.assert_tools_called(s, ["run_get"])


def test_other_server_prefix_does_not_count():
    s = ev(INIT, use("mcp__other__workflow_get"), OK)
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_tools_called(s, ["workflow_get"])


def test_forbidden_exact_and_regex():
    s = ev(INIT, use("Bash"), use(N + "app_push", id="t2"), OK)
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_tools_not_called(s, ["Bash"])
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_tools_not_called(s, [r"re:^mcp__lumid__(?!sandbox_)"])
    sj.assert_tools_not_called(s, ["Write"])


def test_is_error_both_spellings():
    sj.assert_no_is_error(ev(INIT, use("x"), res("fine"), OK))
    with pytest.raises(sj.StreamAssertionError, match="isError"):
        sj.assert_no_is_error(ev(INIT, use("x"), res("boom", err=True), OK))
    s = ev({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": [{"type": "text", "text": "x"}], "isError": True}]}})
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_no_is_error(s)


def test_tool_input_match():
    s = ev(INIT, use(N + "run_get", {"ref": "r", "view": "logs"}), OK)
    sj.assert_tool_input(s, "run_get", view="logs")
    with pytest.raises(sj.StreamAssertionError, match="no run_get call matched"):
        sj.assert_tool_input(s, "run_get", view="trace")
    s = ev(use(N + "workflow_run", {"wait_sec": 120}))
    sj.assert_tool_input(s, "workflow_run", wait_sec=120)


def test_tables():
    assert sj.has_table("| a | b |\n|---|---|\n| 1 | 2 |")
    assert sj.has_table("ref    state    last\nx    ok    1\ny    ok    2")
    assert not sj.has_table("just a sentence | with a pipe")
    sj.assert_text_table(ev(INIT, use("x"), res(TABLE), OK))
    with pytest.raises(sj.StreamAssertionError, match="no text table"):
        sj.assert_text_table(ev(INIT, use("x"), res("plain"), OK))


def test_hints():
    sj.assert_next_step_hints(ev(use("x"), res(TABLE)))
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_next_step_hints(ev(use("x"), res("| a |\n|-|\n")))


@pytest.mark.parametrize("tool,inp,bad", [
    ("write_file", {"path": "a", "content": "b"}, True),
    ("app_push", {}, True),
    ("workflow_define", {"ref": "r", "enabled": True}, False),
    ("workflow_define", {"ref": "r", "enabled": True, "steps": []}, True),
    ("experiment_define", {"ref": "r", "action": "conclude"}, False),
    ("experiment_define", {"ref": "r", "action": "conclude", "reason": "structured wins"}, False),
    ("experiment_define", {"ref": "r", "action": "fork", "yaml": "x"}, True),
    ("something_new", {"path": "a", "content": "b"}, True),
    ("workflow_run", {"ref": "r", "git_ref": "cc/x"}, False),
    ("sandbox_exec", {"sandbox_id": "s", "command": "echo hi > f"}, False),
])
def test_file_writing_mcp(tool, inp, bad):
    s = ev(use(N + tool, inp))
    if bad:
        with pytest.raises(sj.StreamAssertionError, match="wrote a file"):
            sj.assert_no_file_writing_mcp(s)
    else:
        sj.assert_no_file_writing_mcp(s)


def test_native_write_is_not_an_mcp_write():
    sj.assert_no_file_writing_mcp(ev(use("Write", {"file_path": "a", "content": "b"}), use("Edit", {}, id="t2")))


def test_secret_not_in_stream():
    s = ev(res("token=abc123456"))
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_no_secret_in_stream(s, ["abc123456"])
    sj.assert_no_secret_in_stream(s, ["zzz", ""])


def test_text_contains():
    s = ev(res("hello 42"), OK)
    sj.assert_text_contains(s, r"hello \d+")
    with pytest.raises(sj.StreamAssertionError):
        sj.assert_text_contains(s, "absent")


def test_the_models_own_shell_errors_are_not_tool_errors():
    # onb-4 12-19: the model's compound sed was refused by Claude Code's permission check
    s = ev(INIT, use("Bash", {"command": "a && sed x"}, id="b1"),
           res("This Bash command contains multiple operations. The following part requires approval: sed", True, "b1"),
           use("Bash", {"command": "cat <(x)"}, id="b2"),
           res("A command used as a file in this command can't be checked before it runs", True, "b2"),
           use("Bash", {"command": "ls commands"}, id="b3"), res("Exit code 2", True, "b3"), OK)
    sj.assert_no_is_error(s)
    assert [r.tool_use_id for r in sj.shell_errors(s)] == ["b1", "b2", "b3"]


def test_listed_permission_denials_are_skipped_but_mcp_errors_still_fail():
    denied = dict(OK, permission_denials=[{"tool_name": "Write", "tool_use_id": "w1"}])
    sj.assert_no_is_error(ev(INIT, use("Write", id="w1"), res("denied", True, "w1"), denied))
    with pytest.raises(sj.StreamAssertionError, match="requires approval"):
        # an MCP tool's error is always a real one
        sj.assert_no_is_error(ev(INIT, use(N + "guide_get", id="m1"), res("requires approval", True, "m1"), OK))
