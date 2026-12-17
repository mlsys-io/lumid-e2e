"""Token redactor for reports and console output."""
from __future__ import annotations

import re

MASK = "[REDACTED]"
_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer|basic)\s+)[^\s\"',;]+"), r"\1" + MASK),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer " + MASK),
    (re.compile(r"(?i)((?:x-bridge-secret|x-api-key)\s*[:=]\s*)[^\s\"',;]+"), r"\1" + MASK),
    (re.compile(r"(?i)\b(LUMID_PAT|ANTHROPIC_API_KEY|[A-Z_]*(?:TOKEN|SECRET|PASSWORD)[A-Z_]*)(\s*[=:]\s*)[^\s\"',;]+"),
     r"\1\2" + MASK),
    (re.compile(r"(?i)(password=)[^\s&\"']+"), r"\1" + MASK),
    (re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)"), r"\1" + MASK + r"\2"),           # url userinfo
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), MASK),  # JWT
    (re.compile(r"\b(?:sk-ant-|ghp_|gho_|github_pat_|xox[bp]-|lm_|lmpat_|lumid_pat_|pat_)[A-Za-z0-9_-]{10,}"), MASK),
]


class Redactor:
    def __init__(self, secrets: list[str] | None = None):
        self._secrets: list[str] = []
        for s in secrets or []:
            self.add_secret(s)

    def add_secret(self, s: str) -> None:
        """Exact values to scrub wherever they appear (ignored if shorter than 6 chars)."""
        if s and len(s) >= 6 and s not in self._secrets:
            self._secrets.append(s)
            self._secrets.sort(key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for s in self._secrets:
            text = text.replace(s, MASK)
        for pat, rep in _PATTERNS:
            text = pat.sub(rep, text)
        return text


_default = Redactor()


def redact(text: str) -> str:
    return _default(text)
