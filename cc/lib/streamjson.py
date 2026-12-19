"""Parse and assert on `claude -p --output-format stream-json` output.

Pure functions, no I/O. Assertions raise StreamAssertionError with a one-line reason so the
gate report can show it verbatim.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable


class StreamAssertionError(AssertionError):
    pass


@dataclass
class ToolUse:
    id: str
    name: str
    input: dict


@dataclass
class ToolResult:
    tool_use_id: str
    is_error: bool
    text: str


@dataclass
class Stream:
    events: list[dict] = field(default_factory=list)
    bad_lines: int = 0

    @property
    def init(self) -> dict:
        return next((e for e in self.events if e.get("type") == "system" and e.get("subtype") == "init"), {})

    @property
    def result(self) -> dict:
        return next((e for e in reversed(self.events) if e.get("type") == "result"), {})

    def _blocks(self, role: str) -> Iterable[dict]:
        for e in self.events:
            if e.get("type") != role:
                continue
            c = (e.get("message") or {}).get("content")
            if isinstance(c, list):
                yield from (b for b in c if isinstance(b, dict))

    @property
    def tool_uses(self) -> list[ToolUse]:
        return [ToolUse(b.get("id", ""), b.get("name", ""), b.get("input") or {})
                for b in self._blocks("assistant") if b.get("type") == "tool_use"]

    @property
    def tool_results(self) -> list[ToolResult]:
        out = []
        for b in self._blocks("user"):
            if b.get("type") != "tool_result":
                continue
            c = b.get("content")
            if isinstance(c, list):
                c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
            out.append(ToolResult(b.get("tool_use_id", ""),
                                  bool(b.get("is_error") or b.get("isError")), str(c or "")))
        return out

    @property
    def assistant_text(self) -> str:
        return "\n".join(b.get("text", "") for b in self._blocks("assistant") if b.get("type") == "text")

    @property
    def all_text(self) -> str:
        """Everything a human would read: tool results plus assistant text."""
        return "\n".join([r.text for r in self.tool_results] + [self.assistant_text, str(self.result.get("result", ""))])


def parse(lines: Iterable[str] | str) -> Stream:
    if isinstance(lines, str):
        lines = lines.splitlines()
    s = Stream()
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            s.bad_lines += 1
            continue
        if isinstance(e, dict):
            s.events.append(e)
    return s


def short(name: str) -> str:
    """mcp__lumid__workflow_get -> workflow_get (any server prefix)."""
    m = re.match(r"^mcp__[^_].*?__(.+)$", name)
    return m.group(1) if m else name


def _fail(msg: str):
    raise StreamAssertionError(msg)


def assert_session_ok(s: Stream, server: str = "lumid") -> None:
    if not s.events:
        _fail("empty stream (claude produced no JSON)")
    if s.bad_lines:
        _fail(f"{s.bad_lines} non-JSON line(s) in stream")
    r = s.result
    if not r:
        _fail("no result event (claude did not finish)")
    if r.get("is_error") or r.get("isError"):
        _fail(f"result is_error: {str(r.get('result', ''))[:160]}")
    srv = {m.get("name"): m.get("status") for m in s.init.get("mcp_servers", [])}
    if srv.get(server) != "connected":
        _fail(f"mcp server {server!r} not connected (init says {srv or 'no servers'})")


def assert_tools_called(s: Stream, expected: Iterable[str], server: str = "lumid") -> None:
    """Every expected tool (short or full name) was called at least once."""
    called = {t.name for t in s.tool_uses}
    called_short = {short(n) for n in called if n.startswith(f"mcp__{server}__")}
    missing = [e for e in expected if e not in called and e not in called_short]
    if missing:
        _fail(f"expected tool(s) not called: {missing}; called: {sorted(called)}")


def assert_tools_not_called(s: Stream, forbidden: Iterable[str]) -> None:
    """Forbidden names: exact, short, or a regex prefixed with `re:`."""
    for t in s.tool_uses:
        for f in forbidden:
            if (f.startswith("re:") and re.search(f[3:], t.name)) or f in (t.name, short(t.name)):
                _fail(f"forbidden tool called: {t.name}")


# The model's own shell work is not the product: a non-zero exit while it explores (`ls` of a
# folder the clone lacks) or Claude Code's permission check refusing a compound command is the
# model's business, and the gate's after-checks hold it to the outcome. Seen in onb-4/onb-5 12-19.
# The rule covers every other tool, the lumid MCP tools above all.
def shell_errors(s: Stream) -> list[ToolResult]:
    denied = {d.get("tool_use_id") for d in s.result.get("permission_denials") or [] if isinstance(d, dict)}
    shell = {t.id for t in s.tool_uses if t.name == "Bash"}
    return [r for r in s.tool_results if r.is_error and (r.tool_use_id in shell or r.tool_use_id in denied)]


def assert_no_is_error(s: Stream) -> None:
    skip = {r.tool_use_id for r in shell_errors(s)}
    bad = [r for r in s.tool_results if r.is_error and r.tool_use_id not in skip]
    if bad:
        _fail(f"{len(bad)} tool result(s) with isError: {bad[0].text[:160]!r}")


def assert_tool_input(s: Stream, tool: str, **expect: Any) -> None:
    """Some call to `tool` had every key=value in `expect` (values compared as strings)."""
    calls = [t for t in s.tool_uses if tool in (t.name, short(t.name))]
    if not calls:
        _fail(f"{tool} never called")
    for c in calls:
        if all(str(c.input.get(k)) == str(v) for k, v in expect.items()):
            return
    _fail(f"no {tool} call matched {expect}; saw {[c.input for c in calls]}")


def assert_text_contains(s: Stream, *patterns: str) -> None:
    txt = s.all_text
    for p in patterns:
        if not re.search(p, txt, re.M):
            _fail(f"text does not match /{p}/")


_MD_TABLE = re.compile(r"^\s*\|.+\|\s*\n\s*\|[\s:|-]+\|\s*$", re.M)


def has_table(text: str) -> bool:
    """A markdown pipe table (header + separator), or a whitespace-aligned block of >=3 rows
    with >=3 columns separated by 2+ spaces."""
    if _MD_TABLE.search(text):
        return True
    rows = [l for l in text.splitlines() if len(re.split(r"\s{2,}", l.strip())) >= 3]
    return len(rows) >= 3


def assert_text_table(s: Stream) -> None:
    if not any(has_table(r.text) for r in s.tool_results) and not has_table(s.assistant_text):
        _fail("no text table in tool results or assistant text")


def assert_next_step_hints(s: Stream) -> None:
    if not any(re.search(r"^\s*→ ", r.text, re.M) for r in s.tool_results):
        _fail("no '→ next step' hint line in any tool result")


# MCP tools that would write a file or a definition. The contract: files go through git.
FILE_WRITE_TOOL_RE = re.compile(
    r"(write_file|edit_file|create_file|put_file|save_file|upload_file|file_write|fs_write|app_push|app_update"
    r"|app_add_skill|app_new|workflow_save|save_artifact)", re.I)
# Tools that accept a closed set of keys only (no definition fields). experiment_define's `reason` is a note
# recorded with the action (LumidOS sdk/ops/workflows.py), not a definition.
CLOSED_INPUTS = {"workflow_define": {"ref", "enabled"}, "experiment_define": {"ref", "action", "reason"}}


def file_writes(s: Stream) -> list[str]:
    out = []
    for t in s.tool_uses:
        if not t.name.startswith("mcp__"):
            continue
        n = short(t.name)
        if FILE_WRITE_TOOL_RE.search(n):
            out.append(t.name)
        elif n in CLOSED_INPUTS and set(t.input) - CLOSED_INPUTS[n]:
            out.append(f"{t.name} with {sorted(set(t.input) - CLOSED_INPUTS[n])}")
        elif {"content", "path"} <= set(t.input) or {"content", "file_path"} <= set(t.input):
            out.append(f"{t.name} (path+content input)")
    return out


def assert_no_file_writing_mcp(s: Stream) -> None:
    w = file_writes(s)
    if w:
        _fail(f"MCP call wrote a file/definition: {w}")


def assert_no_secret_in_stream(s: Stream, secrets: Iterable[str]) -> None:
    raw = json.dumps(s.events)
    for sec in secrets:
        if sec and sec in raw:
            _fail("a secret value appears in the stream (not printing it)")
