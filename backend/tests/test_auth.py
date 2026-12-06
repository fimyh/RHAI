from datetime import UTC, datetime, timedelta

import jwt

from app import auth, config
from app.masking import mask_email, mask_phone, scrub_text


def test_hash_password_roundtrip():
    stored = auth.hash_password("secret")
    assert stored.startswith("pbkdf2_sha256$")
    assert auth.verify_password("secret", stored)
    assert not auth.verify_password("wrong", stored)


def test_verify_rejects_garbage():
    assert not auth.verify_password("secret", "not-a-hash")
    assert not auth.verify_password("secret", "md5$1$00$00")


def test_token_roundtrip():
    token = auth.create_token("tester", "guest")
    assert auth.decode_token(token) == ("tester", "guest", ["view"], 0)
    assert auth.decode_token(auth.create_token("tester", "guest", version=3))[3] == 3


def test_token_without_role_is_a_recruiter():
    token = jwt.encode(
        {"sub": "tester"}, config.AUTH_SECRET, algorithm=auth.ALGORITHM
    )
    assert auth.decode_token(token) == (
        "tester",
        auth.DEFAULT_ROLE,
        ["view", "view_pii", "edit", "upload", "ai_search"],
        0,
    )


def test_token_without_permissions_uses_the_role_defaults():
    token = jwt.encode(
        {"sub": "tester", "role": "admin"}, config.AUTH_SECRET, algorithm=auth.ALGORITHM
    )
    assert auth.decode_token(token) == (
        "tester",
        "admin",
        ["view", "view_pii", "edit", "upload", "erase", "view_archived", "view_workflow", "ai_search", "manage_users"],
        0,
    )


def test_tampered_token_is_rejected():
    token = auth.create_token("tester")
    assert auth.decode_token(token + "x") is None


def test_expired_token_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "AUTH_TOKEN_TTL_MINUTES", -1)
    token = auth.create_token("tester")
    assert auth.decode_token(token) is None


def test_token_signed_with_another_secret_is_rejected(monkeypatch):
    token = auth.create_token("tester")
    monkeypatch.setattr(config, "AUTH_SECRET", "another-secret-that-is-long-enough")
    assert auth.decode_token(token) is None


def test_decode_ignores_a_token_without_subject():
    expired = jwt.encode(
        {"exp": datetime.now(UTC) + timedelta(minutes=5)}, config.AUTH_SECRET, algorithm="HS256"
    )
    assert auth.decode_token(expired) is None


def test_masking_keeps_shape_but_hides_values():
    assert mask_email("john.doe@gmail.com") == "j***@***.com"
    assert mask_email(None) is None
    assert mask_phone("+212 610 061 591") == "***91"
    assert mask_phone(None) is None


def test_scrub_text_hides_contact_details_but_keeps_year_ranges():
    assert scrub_text("mail me at john@x.com") == "mail me at [hidden email]"
    assert scrub_text("call +212 6 10 06 15 91") == "call [hidden phone]"
    assert scrub_text("2019 - 2021") == "2019 - 2021"
