from app.nl_filters import _user_prompt, clean_filters


def test_user_prompt_carries_the_thread_and_current_filters():
    prompt = _user_prompt(
        [
            {"role": "user", "content": "QA in Rabat"},
            {"role": "assistant", "content": "Searching Rabat."},
            {"role": "user", "content": "and rated 7 or more"},
        ],
        {"city": "Rabat"},
    )
    assert "user: QA in Rabat" in prompt
    assert "assistant: Searching Rabat." in prompt
    assert "user: and rated 7 or more" in prompt
    assert '"city": "Rabat"' in prompt


def test_clean_filters_keeps_known_keys_and_coerces_types():
    raw = {
        "country": " Morocco ",
        "skills": "Python, JIRA",
        "min_quality": "7",
        "max_rating": 3,
        "imported_from": "2026-01-05",
    }
    assert clean_filters(raw) == {
        "country": "Morocco",
        "skills": ["Python", "JIRA"],
        "min_quality": 7,
        "max_rating": 3,
        "imported_from": "2026-01-05",
    }


def test_clean_filters_drops_unknown_keys_and_invalid_values():
    raw = {
        "name": 42,
        "min_rating": 12,
        "max_quality": "high",
        "imported_to": "soon",
        "salary": "1000",
        "skills": ["", "  "],
    }
    assert clean_filters(raw) == {}


def test_clean_filters_tolerates_a_non_object_reply():
    assert clean_filters(None) == {}
    assert clean_filters(["country"]) == {}
