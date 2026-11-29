"""Redacts secrets and personal data from logs BEFORE anything is sent to an LLM
or to Jira/Slack. Deterministic regex rules, so the behaviour is testable."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# Order matters: more specific patterns first.
_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED_PRIVATE_KEY]"),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}"), "Bearer [REDACTED_TOKEN]"),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), "[REDACTED_AWS_KEY]"),
    ("api_key", re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|or|proj)?[-_]?[A-Za-z0-9-]{16,}\b"), "[REDACTED_API_KEY]"),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    ("url_credentials", re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^\s:/@]+):([^\s@/]+)@"), r"\1[REDACTED_USER]:[REDACTED_PASSWORD]@"),
    ("secret_assignment", re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"), r"\1\2[REDACTED_SECRET]"),
    ("credit_card", re.compile(r"\b(?:\d[ -]?){13,16}\b"), "[REDACTED_CARD]"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    ("ipv4", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"), "[REDACTED_IP]"),
]

# Lines that look like timestamps must not be eaten by the credit-card rule.
_TIMESTAMPISH = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")


@dataclass
class RedactionReport:
    total: int = 0
    by_type: dict[str, int] = field(default_factory=dict)


def _luhn_ok(digits: str) -> bool:
    nums = [int(d) for d in digits if d.isdigit()]
    if not 13 <= len(nums) <= 16:
        return False
    checksum = 0
    for i, n in enumerate(reversed(nums)):
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        checksum += n
    return checksum % 10 == 0


def redact(text: str) -> tuple[str, RedactionReport]:
    counts: Counter[str] = Counter()
    for name, pattern, replacement in _RULES:
        if name == "credit_card":
            def _card(m: re.Match[str], name: str = name, replacement: str = replacement) -> str:
                value = m.group(0)
                if _TIMESTAMPISH.search(value) or not _luhn_ok(value):
                    return value
                counts[name] += 1
                return replacement
            text = pattern.sub(_card, text)
            continue
        text, n = pattern.subn(replacement, text)
        if n:
            counts[name] += n
    return text, RedactionReport(total=sum(counts.values()), by_type=dict(counts))
