"""Deterministic classification + grouping of parsed log entries into a compact,
structured summary. This summary (not the raw log) is what the LLM agents see,
which keeps token usage small and predictable."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ingestion.log_parser import LogEntry

# Category -> patterns. Order matters: the first matching category wins.
CATEGORY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("tls_certificate", re.compile(r"x509|certificate (has )?expired|ssl handshake|tls handshake|cert(ificate)? verify failed|SSLError|CERT_HAS_EXPIRED", re.I)),
    ("disk", re.compile(r"no space left on device|disk (is )?full|ENOSPC|disk usage|inode|filesystem .* full|could not write|write-ahead log", re.I)),
    ("memory", re.compile(r"out ?of ?memory|OOMKilled|OOM-?kill|heap space|memory limit|GC overhead|heap usage|memory usage|allocation failed", re.I)),
    ("database", re.compile(r"connection pool|pool exhausted|HikariPool|too many connections|deadlock|SQLSTATE|jdbc|postgres|mysql|database|db query|db connection|slow query|replication lag", re.I)),
    ("cache", re.compile(r"redis|memcache|sentinel|cache lookup failed|cache (node|cluster|server) (down|unavailable)", re.I)),
    ("rate_limit", re.compile(r"\b429\b|rate.?limit|throttl|quota exceeded|too many requests", re.I)),
    ("auth", re.compile(r"\b401\b|\b403\b|unauthori[sz]ed|forbidden|invalid token|token expired|authentication failed|access denied|permission denied", re.I)),
    ("kubernetes", re.compile(r"CrashLoopBackOff|Back-off restarting|liveness probe|readiness probe|ImagePullBackOff|evicted|pod .* (terminated|restarted)|node not ready", re.I)),
    ("deployment", re.compile(r"deploy(ment|ed|ing)?\b|rollout|release v?\d|config (reload|change)|feature flag", re.I)),
    ("network", re.compile(r"connection refused|connection reset|ECONNRESET|ECONNREFUSED|timed? ?out|timeout|unreachable|dns|\b50[234]\b|bad gateway|gateway timeout|service unavailable|upstream", re.I)),
    ("performance", re.compile(r"latency|response time|exceeded \d+ ?ms|slow|p99|high cpu|cpu usage|queue (depth|backlog)", re.I)),
    ("application", re.compile(r"\b500\b|internal server error|exception|traceback|NullPointer|TypeError|ValueError|KeyError|stack ?trace|panic:|segfault|unhandled", re.I)),
]

# Categories that are usually *symptoms* of another problem, not the root cause.
SYMPTOM_CATEGORIES = {"network", "performance", "application", "kubernetes", "other"}

_NORMALIZERS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\b0x[0-9a-f]+\b", re.I), "<hex>"),
    (re.compile(r"\b[0-9a-f]{16,}\b", re.I), "<id>"),
    (re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{6,}\b", re.I), "<id>"),  # short hex ids
    (re.compile(r"\b\d+(\.\d+)?(ms|s|mb|gb|kb|%)?\b", re.I), "<n>"),
    (re.compile(r'"[^"]{0,80}"'), '"<str>"'),
    (re.compile(r"\s+"), " "),
]

# INFO-level lines that describe a change (often the trigger of an incident).
CHANGE_EVENT = re.compile(
    r"deploy(ment|ed)?\b|rollout|rolled out|release v?\d|migration|config (reload|change)|feature flag|"
    r"campaign|scaled (up|down)|restart(ed)? by|maintenance", re.I)

SEVERITY_WEIGHT = {"CRITICAL": 5, "ERROR": 3, "WARN": 1, "INFO": 0, "DEBUG": 0}


def classify_message(message: str) -> str:
    for category, pattern in CATEGORY_PATTERNS:
        if pattern.search(message):
            return category
    return "other"


def signature_of(message: str) -> str:
    sig = message
    for pattern, repl in _NORMALIZERS:
        sig = pattern.sub(repl, sig)
    return sig.strip()[:200]


@dataclass
class Signature:
    signature: str
    category: str
    level: str
    count: int
    first_seen: str | None
    last_seen: str | None
    first_line: int
    services: list[str]
    sample: str
    sample_lines: list[int] = field(default_factory=list)

    @property
    def weight(self) -> int:
        return SEVERITY_WEIGHT.get(self.level, 0) * self.count


def _worst(a: str, b: str) -> str:
    return a if SEVERITY_WEIGHT.get(a, 0) >= SEVERITY_WEIGHT.get(b, 0) else b


def summarize(entries: list[LogEntry], max_signatures: int = 15) -> dict:
    """Build the structured incident summary used by every downstream agent."""
    level_counts: Counter[str] = Counter(e.level for e in entries)
    service_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    category_first: dict[str, tuple[str | None, int]] = {}
    groups: dict[str, Signature] = {}
    timeline: dict[str, Counter[str]] = defaultdict(Counter)
    change_events: list[dict] = []

    for e in entries:
        if e.timestamp:
            timeline[e.timestamp[:16]][e.level] += 1  # per-minute bucket
        if e.level not in ("CRITICAL", "ERROR", "WARN"):
            if len(change_events) < 10 and CHANGE_EVENT.search(e.message):
                change_events.append({"line": e.line_no, "timestamp": e.timestamp, "service": e.service,
                                      "message": e.message[:300]})
            continue
        category = classify_message(e.message)
        service_counts[e.service] += 1
        category_counts[category] += 1
        if category not in category_first:
            category_first[category] = (e.timestamp, e.line_no)
        sig = signature_of(e.message)
        key = f"{category}|{sig}"
        if key not in groups:
            groups[key] = Signature(sig, category, e.level, 0, e.timestamp, e.timestamp, e.line_no, [], e.message[:400])
        g = groups[key]
        g.count += 1
        g.level = _worst(g.level, e.level)
        g.last_seen = e.timestamp or g.last_seen
        if e.service not in g.services and len(g.services) < 5:
            g.services.append(e.service)
        if len(g.sample_lines) < 5:
            g.sample_lines.append(e.line_no)

    signatures = sorted(groups.values(), key=lambda s: (-s.weight, s.first_line))
    top = signatures[:max_signatures]
    timestamps = [e.timestamp for e in entries if e.timestamp]
    problem_count = level_counts["CRITICAL"] + level_counts["ERROR"] + level_counts["WARN"]

    category_details = []
    for cat, count in category_counts.most_common():
        ts, line = category_first[cat]
        errors = sum(s.count for s in signatures if s.category == cat and s.level in ("CRITICAL", "ERROR"))
        category_details.append({
            "category": cat, "count": count, "error_count": errors,
            "first_seen": ts, "first_line": line, "is_symptom": cat in SYMPTOM_CATEGORIES,
        })

    return {
        "total_lines": len(entries),
        "level_counts": {lvl: level_counts.get(lvl, 0) for lvl in ("CRITICAL", "ERROR", "WARN", "INFO", "DEBUG")},
        "problem_count": problem_count,
        "error_rate": round((level_counts["CRITICAL"] + level_counts["ERROR"]) / max(len(entries), 1), 4),
        "time_range": {"start": min(timestamps) if timestamps else None, "end": max(timestamps) if timestamps else None},
        "services": dict(service_counts.most_common(10)),
        "categories": category_details,
        "signatures": [
            {
                "signature": s.signature, "category": s.category, "level": s.level, "count": s.count,
                "first_seen": s.first_seen, "last_seen": s.last_seen, "first_line": s.first_line,
                "services": s.services, "sample": s.sample, "sample_lines": s.sample_lines,
            }
            for s in top
        ],
        "unique_signatures": len(signatures),
        "change_events": change_events,
        "timeline": [
            {"minute": minute, **{lvl: counts.get(lvl, 0) for lvl in ("CRITICAL", "ERROR", "WARN", "INFO")}}
            for minute, counts in sorted(timeline.items())
        ],
    }


def pick_primary_category(summary: dict) -> str | None:
    """Heuristic root-cause category: earliest non-symptom category with real errors,
    falling back to the earliest category overall."""
    cats = [c for c in summary["categories"] if c["error_count"] > 0] or summary["categories"]
    if not cats:
        return None
    sort_key = lambda c: (c["first_seen"] or "9999", c["first_line"])  # noqa: E731
    non_symptom = sorted([c for c in cats if not c["is_symptom"] and c["category"] != "deployment"], key=sort_key)
    if non_symptom:
        return non_symptom[0]["category"]
    return sorted(cats, key=sort_key)[0]["category"]
