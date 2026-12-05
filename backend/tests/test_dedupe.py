from app.dedupe import identity_key


def test_identity_key_prefers_the_email_and_ignores_case():
    assert identity_key(" Jane@Example.com ", "06 12 34 56 78") == identity_key(
        "jane@example.com", None
    )


def test_identity_key_falls_back_to_phone_digits():
    assert identity_key(None, "+33 (6) 12-34-56-78") == identity_key("", "33 6 12 34 56 78")


def test_identity_key_is_none_without_contact_details():
    assert identity_key(None, None) is None
    assert identity_key("  ", "no digits") is None
