"""Deterministic log parsing. Supports:
  * plain text:  2026-11-28 10:15:01 ERROR [checkout-service] message
  * key=value:   2026-11-28T10:15:01Z level=error service=api msg="message"
  * JSON lines:  {"timestamp": "...", "level": "error", "service": "...", "message": "..."}
Anything else is kept as an unstructured line with a level guessed from keywords.
No LLM is used here: parsing must be fast, free and reproducible."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime

LEVELS = ("CRITICAL", "ERROR", "WARN", "INFO", "DEBUG")

_LEVEL_ALIASES = {
    "FATAL": "CRITICAL", "CRIT": "CRITICAL", "CRITICAL": "CRITICAL", "EMERG": "CRITICAL", "ALERT": "CRITICAL", "PANIC": "CRITICAL",
    "ERROR": "ERROR", "ERR": "ERROR", "SEVERE": "ERROR",
    "WARN": "WARN", "WARNING": "WARN",
    "INFO": "INFO", "NOTICE": "INFO", "INFORMATION": "INFO",
    "DEBUG": "DEBUG", "TRACE": "DEBUG", "VERBOSE": "DEBUG",
}

_TS = r"(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
_PLAIN_RE = re.compile(
    _TS + r"\s+\[?(?P<level>[A-Za-z]+)\]?\s+(?:\[(?P<service>[^\]]+)\]\s*)?(?:(?P<service2>[a-z][a-z0-9.]*-[a-z0-9.-]+):\s+)?(?P<msg>.*)$"
)
# "ERROR billing-api java.lang.OutOfMemoryError ..." - a bare hyphenated service name before the message
_BARE_SERVICE_RE = re.compile(r"^(?P<svc>[a-z][a-z0-9]*(?:-[a-z0-9]+)+)\s+(?P<rest>\S.*)$")
_KV_RE = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)')
_TS_ANY = re.compile(_TS)
_GUESS_LEVEL = [
    ("CRITICAL", re.compile(r"\b(fatal|panic|critical|emerg)\b", re.I)),
    ("ERROR", re.compile(r"\b(error|exception|failed|failure|traceback|refused)\b", re.I)),
    ("WARN", re.compile(r"\b(warn|warning|deprecated|retrying|slow)\b", re.I)),
]


@dataclass
class LogEntry:
    line_no: int
    timestamp: str | None
    level: str
    service: str
    message: str
    raw: str

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_level(value: str | None) -> str | None:
    if not value:
        return None
    return _LEVEL_ALIASES.get(value.strip().upper())


def _normalize_ts(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().replace(",", ".")
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(v.replace(" ", "T", 1))
    except ValueError:
        return None
    return dt.replace(tzinfo=None, microsecond=0).isoformat(sep=" ")


def _guess_level(text: str) -> str:
    for level, pattern in _GUESS_LEVEL:
        if pattern.search(text):
            return level
    return "INFO"


def _parse_json(line_no: int, raw: str) -> LogEntry | None:
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    get = lambda *keys: next((str(obj[k]) for k in keys if k in obj and obj[k] is not None), None)  # noqa: E731
    message = get("message", "msg", "log", "event", "error") or raw
    level = normalize_level(get("level", "severity", "lvl", "log.level")) or _guess_level(message)
    return LogEntry(
        line_no=line_no,
        timestamp=_normalize_ts(get("timestamp", "time", "ts", "@timestamp", "datetime")),
        level=level,
        service=get("service", "app", "component", "logger", "pod", "container") or "unknown",
        message=message,
        raw=raw,
    )


def _parse_kv(line_no: int, raw: str) -> LogEntry | None:
    pairs = {k.lower(): v.strip('"') for k, v in _KV_RE.findall(raw)}
    if "level" not in pairs and "lvl" not in pairs:
        return None
    ts_match = _TS_ANY.search(raw)
    message = pairs.get("msg") or pairs.get("message") or pairs.get("error") or raw
    return LogEntry(
        line_no=line_no,
        timestamp=_normalize_ts(pairs.get("ts") or pairs.get("time") or (ts_match.group("ts") if ts_match else None)),
        level=normalize_level(pairs.get("level") or pairs.get("lvl")) or _guess_level(message),
        service=pairs.get("service") or pairs.get("app") or pairs.get("component") or "unknown",
        message=message,
        raw=raw,
    )


def parse_line(line_no: int, raw: str) -> LogEntry:
    stripped = raw.strip()
    if stripped.startswith("{"):
        entry = _parse_json(line_no, stripped)
        if entry:
            return entry

    m = _PLAIN_RE.match(stripped)
    if m and normalize_level(m.group("level")):
        service, message = m.group("service") or m.group("service2"), m.group("msg").strip()
        if not service and (bare := _BARE_SERVICE_RE.match(message)) and "=" not in bare.group("svc"):
            service, message = bare.group("svc"), bare.group("rest")
        return LogEntry(
            line_no=line_no,
            timestamp=_normalize_ts(m.group("ts")),
            level=normalize_level(m.group("level")),  # type: ignore[arg-type]
            service=(service or "unknown").strip(),
            message=message,
            raw=raw,
        )

    entry = _parse_kv(line_no, stripped)
    if entry:
        return entry

    ts_match = _TS_ANY.search(stripped)
    return LogEntry(
        line_no=line_no,
        timestamp=_normalize_ts(ts_match.group("ts")) if ts_match else None,
        level=_guess_level(stripped),
        service="unknown",
        message=stripped,
        raw=raw,
    )


def parse_logs(text: str) -> list[LogEntry]:
    """Parse a whole log file. Stack-trace continuation lines (indented, 'at ...',
    'Caused by') are appended to the previous entry instead of becoming new events."""
    entries: list[LogEntry] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        is_continuation = (
            entries
            and (raw.startswith((" ", "\t")) or raw.lstrip().startswith(("at ", "Caused by", "...")))
            and not _TS_ANY.match(raw.strip())
        )
        if is_continuation:
            prev = entries[-1]
            if len(prev.message) < 2000:
                prev.message += " | " + raw.strip()
            prev.raw += "\n" + raw
            continue
        entries.append(parse_line(idx, raw))
    return entries
