from security.redactor import redact


def test_redacts_secrets_and_pii():
    text = ("Connecting to postgres://app:S3cr3t@10.0.0.5:5432/db password=hunter2 "
            "user jane.doe@example.com Authorization: Bearer abcdefghijklmnop1234 api_key=xyz123")
    out, report = redact(text)
    for secret in ("S3cr3t", "hunter2", "jane.doe@example.com", "10.0.0.5", "abcdefghijklmnop1234", "xyz123"):
        assert secret not in out
    assert report.total >= 5


def test_keeps_timestamps_and_normal_text():
    text = "2026-11-28 10:15:01 ERROR [checkout-service] Database connection timeout after 30000ms"
    out, report = redact(text)
    assert out == text
    assert report.total == 0


def test_card_numbers_need_luhn():
    out, _ = redact("card 4111 1111 1111 1111 and order 1234567890123")
    assert "4111 1111 1111 1111" not in out
    assert "1234567890123" in out
