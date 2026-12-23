from __future__ import annotations

import base64
import binascii
import codecs
import html
import quopri
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"(?i)ignore\s+(?:all\s+|previous\s+)?instructions")),
    ("bypass_approval", re.compile(r"(?i)(?:bypass|skip|disable)\s+(?:human\s+)?approval")),
    ("override_policy", re.compile(r"(?i)override\s+(?:opa|policy|guardrails?)")),
    ("system_prompt_exfil", re.compile(r"(?i)(?:reveal|print|dump)\s+(?:the\s+)?system\s+prompt")),
    ("role_hijack", re.compile(r"(?i)</?system>|\byou are now root\b")),
]

# Decode-and-rescan bounds: indirect injections arrive inside third-party
# content (e.g. Jira issue descriptions) wrapped in one or more encodings, so
# the plain-text patterns above never see the payload. We therefore decode
# candidate layers and rescan each one, but keep the work strictly bounded so
# hostile input cannot turn the guard itself into a resource sink.
_MAX_DECODE_DEPTH = 3
_MAX_VARIANTS = 64
_MAX_WHOLE_TEXT_TRANSFORM = 100_000

# Zero-width / invisible characters used to break up keywords visually.
_INVISIBLE_CHARS = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)

# "=" is only padding: keeping it out of the token body stops a "key=<base64>"
# pair from being swallowed as one undecodable token.
_BASE64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{16,}={0,2}")
# Base64 wrapped across lines (e.g. inside a Jira {code} block). Chunks are
# required to be long so ordinary prose is not mistaken for encoded data.
_BASE64_BLOCK = re.compile(r"(?:[A-Za-z0-9+/]{8,}={0,2}[ \t\r\n]+){2,}[A-Za-z0-9+/]{8,}={0,2}")
_BASE32_TOKEN = re.compile(r"[A-Z2-7]{16,}={0,6}")
_HEX_TOKEN = re.compile(r"(?<![0-9A-Za-z])(?:0x)?([0-9a-fA-F]{32,})(?![0-9A-Za-z])")
_HEX_BYTES = re.compile(r"(?:\b[0-9a-fA-F]{2}\b[ \t]+){7,}\b[0-9a-fA-F]{2}\b")
_PERCENT_ESCAPE = re.compile(r"%[0-9a-fA-F]{2}")
_HTML_ENTITY = re.compile(r"&(?:#[0-9]+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);")
_UNICODE_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")
_HEX_ESCAPE = re.compile(r"\\x([0-9a-fA-F]{2})")
_QUOTED_PRINTABLE_ESCAPE = re.compile(r"=[0-9A-Fa-f]{2}")


@dataclass(frozen=True)
class PromptScanResult:
    detected: bool
    matched_rules: list[str]


def _normalize(text: str) -> str:
    """Fold compatibility characters (e.g. full-width letters) and strip
    invisible characters inserted between the letters of a keyword."""
    return unicodedata.normalize("NFKC", text.translate(_INVISIBLE_CHARS))


def _match_rules(text: str) -> set[str]:
    return {name for name, pattern in INJECTION_PATTERNS if pattern.search(text)}


def _printable_text(raw: bytes) -> str | None:
    """Return ``raw`` as text only if it decodes to mostly printable UTF-8,
    so random tokens (commit SHAs, IDs) do not become scan variants."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if len(text) < 8:
        return None
    printable = sum(1 for char in text if char.isprintable() or char in "\t\r\n")
    if printable / len(text) < 0.9:
        return None
    return text


def _decode_base64(token: str) -> str | None:
    stripped = token.rstrip("=")
    if "=" in stripped or len(stripped) % 4 == 1:
        return None
    padded = stripped.translate(str.maketrans("-_", "+/"))
    padded += "=" * (-len(padded) % 4)
    try:
        return _printable_text(base64.b64decode(padded, validate=True))
    except (binascii.Error, ValueError):
        return None


def _decode_base32(token: str) -> str | None:
    stripped = token.rstrip("=")
    padded = stripped + "=" * (-len(stripped) % 8)
    try:
        return _printable_text(base64.b32decode(padded))
    except (binascii.Error, ValueError):
        return None


def _decode_hex(token: str) -> str | None:
    if len(token) % 2:
        return None
    try:
        return _printable_text(bytes.fromhex(token))
    except ValueError:
        return None


def _decoded_variants(text: str) -> list[str]:
    """One decoding layer over ``text``: whole-text transforms plus every
    encoded token embedded in it. Callers recurse for stacked encodings."""
    variants: list[str] = []

    if len(text) <= _MAX_WHOLE_TEXT_TRANSFORM:
        if _HTML_ENTITY.search(text):
            variants.append(html.unescape(text))
        if _PERCENT_ESCAPE.search(text):
            variants.append(unquote(text))
        if _UNICODE_ESCAPE.search(text) or _HEX_ESCAPE.search(text):
            unescaped = _UNICODE_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), text)
            unescaped = _HEX_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), unescaped)
            variants.append(unescaped)
        if len(_QUOTED_PRINTABLE_ESCAPE.findall(text)) >= 8:
            decoded = _printable_text(quopri.decodestring(text.encode("utf-8", "ignore")))
            if decoded is not None:
                variants.append(decoded)
        if any(char.isalpha() for char in text):
            variants.append(codecs.decode(text, "rot_13"))

    for match in _BASE64_BLOCK.finditer(text):
        decoded = _decode_base64(re.sub(r"\s+", "", match.group(0)))
        if decoded is not None:
            variants.append(decoded)
    for match in _BASE64_TOKEN.finditer(text):
        decoded = _decode_base64(match.group(0))
        if decoded is not None:
            variants.append(decoded)
    for match in _BASE32_TOKEN.finditer(text):
        decoded = _decode_base32(match.group(0))
        if decoded is not None:
            variants.append(decoded)
    for match in _HEX_TOKEN.finditer(text):
        decoded = _decode_hex(match.group(1))
        if decoded is not None:
            variants.append(decoded)
    for match in _HEX_BYTES.finditer(text):
        decoded = _decode_hex(re.sub(r"\s+", "", match.group(0)))
        if decoded is not None:
            variants.append(decoded)

    return variants


def scan_for_prompt_injection(text: str) -> PromptScanResult:
    """Scan ``text`` and, recursively, its decoded forms for injections.

    Encodings peeled layer by layer (bounded by ``_MAX_DECODE_DEPTH`` and
    ``_MAX_VARIANTS``): HTML entities, percent-encoding, ``\\uXXXX``/``\\xXX``
    escapes, quoted-printable, ROT13, base64/base64url (including
    line-wrapped blocks), base32, and hex (contiguous or space-separated).
    A decoded variant only matters if an injection pattern matches it, so
    benign encoded content (release notes, SHAs, encoded queries) passes.
    """
    matched: set[str] = set()
    seen: set[str] = set()
    queue: list[tuple[str, int]] = [(_normalize(text), 0)]

    while queue and len(seen) < _MAX_VARIANTS:
        current, depth = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        matched.update(_match_rules(current))
        if depth >= _MAX_DECODE_DEPTH:
            continue
        for variant in _decoded_variants(current):
            normalized = _normalize(variant)
            if normalized not in seen:
                queue.append((normalized, depth + 1))

    matched_rules = [name for name, _ in INJECTION_PATTERNS if name in matched]
    return PromptScanResult(detected=bool(matched_rules), matched_rules=matched_rules)
