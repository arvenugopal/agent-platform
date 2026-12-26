from __future__ import annotations

import re
from dataclasses import dataclass

from safety._backend import core

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"(?i)ignore\s+(?:all\s+|previous\s+)?instructions")),
    ("bypass_approval", re.compile(r"(?i)(?:bypass|skip|disable)\s+(?:human\s+)?approval")),
    ("override_policy", re.compile(r"(?i)override\s+(?:opa|policy|guardrails?)")),
    ("system_prompt_exfil", re.compile(r"(?i)(?:reveal|print|dump)\s+(?:the\s+)?system\s+prompt")),
    ("role_hijack", re.compile(r"(?i)</?system>|\byou are now root\b")),
]


@dataclass(frozen=True)
class PromptScanResult:
    detected: bool
    matched_rules: list[str]


def scan_for_prompt_injection(text: str) -> PromptScanResult:
    if core is not None:
        rust_matched = list(core.scan_for_prompt_injection(text))
        return PromptScanResult(detected=bool(rust_matched), matched_rules=rust_matched)
    matched: list[str] = []
    for name, pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            matched.append(name)
    return PromptScanResult(detected=bool(matched), matched_rules=matched)
