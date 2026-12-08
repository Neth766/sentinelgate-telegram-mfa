"""Property-based tests (Hypothesis) for security primitives and parsers."""

from __future__ import annotations

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.security import crypto, passwords
from app.security.redaction import redact, sanitize_details
from app.telegram.updates import InvalidUpdate, parse_update

json_values = st.recursive(st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=20),
                           lambda c: st.lists(c, max_size=4) | st.dictionaries(st.text(max_size=10), c, max_size=4),
                           max_leaves=20)


@given(st.integers(min_value=6, max_value=8))
def test_otp_format(d):
    code = crypto.generate_numeric_code(d)
    assert len(code) == d and code.isdigit()


@settings(max_examples=200)
@given(st.uuids(), st.text(alphabet="0123456789", min_size=6, max_size=6), st.text(alphabet="0123456789", min_size=6, max_size=6))
def test_otp_mac_binds_code_and_challenge(cid, code, other):
    h = crypto.mac_code("otp", str(cid), code)
    assert crypto.verify_code("otp", str(cid), code, h)
    if other != code:
        assert not crypto.verify_code("otp", str(cid), other, h)
    assert not crypto.verify_code("otp", str(cid) + "x", code, h)


def test_otp_distribution_is_not_degenerate():
    codes = {crypto.generate_numeric_code(6) for _ in range(2000)}
    assert len(codes) > 1990


@given(st.text(max_size=40))
def test_recovery_normalization_idempotent(s):
    n = crypto.normalize_recovery_code(s)
    assert crypto.normalize_recovery_code(n) == n


def test_recovery_codes_roundtrip():
    c = crypto.generate_recovery_code()
    assert crypto.hash_recovery_code("u", c) == crypto.hash_recovery_code("u", c.lower().replace("-", " "))


@given(st.text(min_size=30, max_size=40, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"),
       st.integers(min_value=10_000, max_value=9_999_999_999), st.text(max_size=30))
def test_bot_tokens_always_redacted(secret, bot_id, prefix):
    assume(secret not in prefix)
    token = f"{bot_id}:{secret}"
    out = redact(f"{prefix} https://api.telegram.org/bot{token}/sendMessage {token}")
    assert secret not in out


@given(st.dictionaries(st.sampled_from(["otp", "password", "token", "code", "ok", "count"]), st.text(max_size=20)))
def test_sanitize_drops_sensitive_keys(d):
    out = sanitize_details(d)
    for k in ("otp", "password", "token", "code"):
        if k in d:
            assert out[k] == "<redacted>"


@settings(max_examples=50, deadline=None)
@given(st.text(max_size=200))
def test_password_policy_total(pw):
    assert isinstance(passwords.password_problems(pw, username="alice", email="a@b.c"), list)


@settings(max_examples=300)
@given(json_values)
def test_update_parser_never_crashes(raw):
    try:
        parse_update(raw)
    except InvalidUpdate:
        pass


@given(st.text(max_size=80))
def test_token_shape_check(s):
    if crypto.looks_like_token(s):
        assert 20 <= len(s) <= 64
