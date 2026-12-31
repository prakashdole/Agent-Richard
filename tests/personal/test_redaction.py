import pytest

from server.personal import redaction

# Every value below is made up.
SECRETS = [
    ("api_key", "sk-proj-FAKEfake1234567890FAKEfake"),
    ("api_key", "sk-ant-api03-FAKEfake1234567890FAKE"),
    ("api_key", "ghp_FAKEfake1234567890FAKEfake12"),
    ("api_key", "github_pat_FAKEfake1234567890FAKE"),
    ("api_key", "xoxb-1111111111-FAKEfake"),
    ("api_key", "AKIAFAKEFAKEFAKE1234"),
    ("api_key", "fw_FAKEfake1234567890FAKE"),
    ("api_key", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmYWtlIn0.c2lnbmF0dXJlZmFrZQ"),
    ("email", "someone.fake@example.co.in"),
    ("phone", "+91 98765 43210"),
    ("phone", "98765 43210"),
    ("phone", "(555) 123-4567"),
    ("card", "4111 1111 1111 1111"),
]


@pytest.mark.parametrize(("kind", "value"), SECRETS)
def test_secret_is_found_and_removed(kind, value):
    text = f"here it is: {value} ok"
    spans = redaction.find(text)
    assert [s["kind"] for s in spans] == [kind], spans
    assert value not in redaction.apply(text, spans)
    assert redaction.redact(text).startswith("here it is: [redacted")


@pytest.mark.parametrize(
    ("text", "kind", "hidden"),
    [
        ("export API_TOKEN=Zq8fLm2Xv9Rt4Kp7Wd3Nh6Bs", "secret", "Zq8fLm2Xv9Rt4Kp7Wd3Nh6Bs"),
        ("the secret key is 9fQ2mZ7xL4vB8nC1pD6s", "secret", "9fQ2mZ7xL4vB8nC1pD6s"),
        ("Authorization: Bearer Zq8fLm2Xv9Rt4Kp7Wd3N", "secret", "Zq8fLm2Xv9Rt4Kp7Wd3N"),
        ("password: hunter22x", "secret", "hunter22x"),
        ("postgres://admin:s3cretpw@db.internal:5432/x", "url_token", "admin:s3cretpw"),
        ("https://x.test/a?token=abcdef123456&page=2", "url_token", "abcdef123456"),
        ("call me on 9876543210", "phone", "9876543210"),
        ("-----BEGIN RSA PRIVATE KEY-----\nMIIfake\n-----END RSA PRIVATE KEY-----", "secret", "MIIfake"),
    ],
)
def test_contextual_secrets(text, kind, hidden):
    spans = redaction.find(text)
    assert [s["kind"] for s in spans] == [kind], spans
    assert hidden not in redaction.apply(text, spans)


@pytest.mark.parametrize(
    "text",
    [
        "max_tokens=4096 and temperature 0.7",
        "the model has 8000000000 parameters",
        "throughput was 12,500 tokens per second on 2026-12-30 at 10:15:00",
        "token: internationalisation",
        "a KV cache key is computed per block",
        "commit 3f9a1c2b7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a",
        "version 1.2.3 of vllm, port 8000, pid 1234567",
        "run id 4111111111111112 failed",
        "sk-learn is a library",
    ],
)
def test_ordinary_technical_text_is_left_alone(text):
    assert redaction.find(text) == []


def test_apply_merges_overlaps_and_ignores_bad_spans():
    text = "abcdefghij"
    spans = [
        {"start": 1, "end": 4},
        {"start": 2, "end": 6},
        {"start": 8, "end": 99},
        {"start": 7, "end": 7},
    ]
    assert redaction.apply(text, spans) == "a[redacted]gh[redacted]"
