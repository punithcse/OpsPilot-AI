from ingestion.classifier import classify_message, pick_primary_category, signature_of, summarize
from ingestion.log_parser import parse_line, parse_logs


def test_plain_line():
    e = parse_line(1, "2026-11-28 10:15:01.123 ERROR [checkout-service] Database connection timeout")
    assert e.level == "ERROR"
    assert e.service == "checkout-service"
    assert e.timestamp == "2026-11-28 10:15:01"
    assert e.message == "Database connection timeout"


def test_bare_service_name():
    e = parse_line(1, "2026-11-29T04:01:10Z ERROR billing-api java.lang.OutOfMemoryError: Java heap space")
    assert e.service == "billing-api"
    assert e.message == "java.lang.OutOfMemoryError: Java heap space"
    # a plain first word is not mistaken for a service, and bracketed services still win
    assert parse_line(2, "2026-11-29T04:01:10Z ERROR Connection refused").service == "unknown"
    b = parse_line(3, "2026-11-29T04:01:10Z ERROR [orders] re-try failed")
    assert b.service == "orders" and b.message == "re-try failed"


def test_json_line():
    e = parse_line(1, '{"timestamp":"2026-11-28T14:00:01.000Z","level":"warn","service":"kubelet","message":"OOMKilled"}')
    assert (e.level, e.service, e.message, e.timestamp) == ("WARN", "kubelet", "OOMKilled", "2026-11-28 14:00:01")


def test_key_value_line():
    e = parse_line(1, '2026-11-28T03:00:01Z level=error service=postgres msg="No space left on device"')
    assert (e.level, e.service, e.message) == ("ERROR", "postgres", "No space left on device")


def test_unstructured_line_guesses_level():
    assert parse_line(1, "something failed badly").level == "ERROR"
    assert parse_line(1, "all good").level == "INFO"


def test_stack_trace_is_merged():
    entries = parse_logs("2026-11-28 10:00:00 ERROR [api] NullPointerException\n    at a.b(C.java:1)\n"
                         "2026-11-28 10:00:01 INFO [api] ok")
    assert len(entries) == 2
    assert "at a.b" in entries[0].message


def test_classification():
    assert classify_message("HikariPool-1 - Connection pool exhausted") == "database"
    assert classify_message("x509: certificate has expired") == "tls_certificate"
    assert classify_message("No space left on device") == "disk"
    assert classify_message("java.lang.OutOfMemoryError: Java heap space") == "memory"
    assert classify_message("429 Too Many Requests") == "rate_limit"
    assert classify_message("502 Bad Gateway") == "network"


def test_signature_normalises_variables():
    a = signature_of("Order 8f3a2b1c failed after 3000ms")
    b = signature_of("Order 1234abcd failed after 15ms")
    assert a == b


def test_summary_and_primary_category():
    log = "\n".join([
        "2026-11-28 10:00:00 ERROR [db] Connection pool exhausted",
        "2026-11-28 10:00:01 ERROR [db] Connection pool exhausted",
        "2026-11-28 10:00:02 ERROR [gw] 503 Service Unavailable",
        "2026-11-28 10:00:03 INFO [gw] ok",
    ])
    s = summarize(parse_logs(log))
    assert s["level_counts"]["ERROR"] == 3
    assert s["problem_count"] == 3
    assert pick_primary_category(s) == "database"  # network 503 is a symptom
