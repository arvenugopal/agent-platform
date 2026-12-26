from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from safety._backend import core

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("AWS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{12,}\b")),
    ("BEARER_TOKEN", re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{12,}")),
    ("DB_URI_CRED", re.compile(r"postgres(?:ql)?://[^:\s]+:[^@\s]+@[^\s]+")),
    (
        "API_SECRET_ASSIGN",
        re.compile(r"(?i)(?:api_key|secret|password|token)\s*[:=]\s*['\"]?[A-Za-z0-9._-]{8,}['\"]?"),
    ),
]

PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
]


@dataclass
class PythonPrivateDataChannel:
    """Keeps secrets and PII out of model prompts while exposing tokens to scoped tools."""

    _vault: dict[str, str] = field(default_factory=dict)
    _counter: int = 0

    def scrub_for_prompt(self, text: str) -> tuple[str, list[str]]:
        scrubbed = text
        redactions: list[str] = []

        for label, pattern in [*SECRET_PATTERNS, *PII_PATTERNS]:
            def _replace(match: re.Match[str], kind: str = label) -> str:
                self._counter += 1
                token = f"[REDACTED_{kind}_{self._counter}]"
                self._vault[token] = match.group(0)
                redactions.append(token)
                return token

            scrubbed = pattern.sub(_replace, scrubbed)

        return scrubbed, redactions

    def resolve_token(self, token: str) -> str | None:
        return self._vault.get(token)

    def clear(self) -> None:
        self._vault.clear()


class RustPrivateDataChannel:
    """Same behaviour as ``PythonPrivateDataChannel``, scrubbing in Rust (``rust/ap-scrub``)."""

    def __init__(self) -> None:
        assert core is not None
        self._inner: Any = core.PrivateDataChannel()

    def scrub_for_prompt(self, text: str) -> tuple[str, list[str]]:
        scrubbed, redactions = self._inner.scrub_for_prompt(text)
        return scrubbed, list(redactions)

    def resolve_token(self, token: str) -> str | None:
        value: str | None = self._inner.resolve_token(token)
        return value

    def clear(self) -> None:
        self._inner.clear()


if TYPE_CHECKING:
    PrivateDataChannel = PythonPrivateDataChannel
elif core is not None:
    PrivateDataChannel = RustPrivateDataChannel
else:
    PrivateDataChannel = PythonPrivateDataChannel
