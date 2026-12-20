"""Gate report writer: cc/reports/<gate>-<ts>.md, everything passed through the redactor."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .redact import Redactor


@dataclass
class StepResult:
    name: str
    ok: bool
    secs: float
    detail: str = ""
    excerpt: str = ""
    skipped: bool = False      # not run, on purpose (the detail says why); does not fail the gate


class Report:
    def __init__(self, gate: str, mode: str, redactor: Redactor | None = None, title: str = ""):
        self.gate, self.mode, self.title = gate, mode, title
        self.red = redactor or Redactor()
        self.steps: list[StepResult] = []
        self.started = time.time()

    def add(self, name: str, ok: bool, secs: float, detail: str = "", excerpt: str = "") -> StepResult:
        r = StepResult(name, ok, secs, detail, excerpt)
        self.steps.append(r)
        return r

    def skip(self, name: str, why: str) -> StepResult:
        r = StepResult(name, True, 0.0, "skipped: " + why, skipped=True)
        self.steps.append(r)
        return r

    @property
    def passed(self) -> bool:
        return bool(self.steps) and all(s.ok for s in self.steps)

    def render(self, max_excerpt: int = 1500) -> str:
        n_ok = sum(s.ok and not s.skipped for s in self.steps)
        n_skip = sum(s.skipped for s in self.steps)
        out = [f"# Gate {self.gate} ({self.mode}) — {'PASS' if self.passed else 'FAIL'}",
               "",
               f"{self.title}".strip(),
               f"- when: {datetime.fromtimestamp(self.started, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
               f"- steps: {n_ok}/{len(self.steps)} passed{f', {n_skip} skipped' if n_skip else ''}, total {sum(s.secs for s in self.steps):.1f}s",
               "",
               "| # | step | result | secs | detail |", "|---|---|---|---|---|"]
        for i, s in enumerate(self.steps, 1):
            d = s.detail.replace("|", "\\|").replace("\n", " ")[:200]
            out.append(f"| {i} | {s.name} | {'SKIP' if s.skipped else 'PASS' if s.ok else 'FAIL'} | {s.secs:.1f} | {d} |")
        for i, s in enumerate(self.steps, 1):
            if s.excerpt:
                cap = max_excerpt if s.ok else max(max_excerpt, 12000)   # a failure is read in full, not clipped
                ex = s.excerpt if len(s.excerpt) <= cap else s.excerpt[:cap] + "\n… (truncated)"
                out += ["", f"### {i}. {s.name}", "```", ex.rstrip(), "```"]
        return self.red("\n".join(out) + "\n")

    def write(self, outdir: Path) -> Path:
        outdir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        p = outdir / f"{self.gate}-{ts}.md"
        p.write_text(self.render())
        return p
