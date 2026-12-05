from app.nl_filters import clean_filters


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
