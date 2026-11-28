from datetime import UTC, datetime

from app.models import CVProfile, Education, Experience, Location
from app.profiles import build_candidate_profile


def test_builds_nested_profile_and_derives_name_parts():
    profile = CVProfile(
        full_name="Anas MARAHATI",
        date_of_birth="1991-05-25",
        email="anas@example.com",
        phone="+212621697019",
        location="Fes, Morocco",
        source_language="fr",
        experiences=[
            Experience(
                title="Commercial Advisor",
                company="Webhelp",
                start="2019-11",
                end="2022-06",
                current=False,
                location=Location(city="Fes", country="Morocco"),
                responsibilities=["Client portfolio management"],
            )
        ],
        skills=["Sales"],
        education=[
            Education(institution="ENSA", degree="Master", start="2010-09", end="2015-06")
        ],
    )

    result = build_candidate_profile(
        profile,
        extraction_model="fake-model",
        prompt_version="fake-v1",
        imported_at=datetime(2026, 11, 27, tzinfo=UTC),
    )

    assert result["first_name"] == "Anas"
    assert result["last_name"] == "MARAHATI"
    assert result["date_of_birth"] == datetime(1991, 5, 25, tzinfo=UTC)
    assert result["contact"] == {
        "email": "anas@example.com",
        "phone": "+212621697019",
        "location": {"city": "Fes", "country": "Morocco"},
    }
    assert result["work_experience"][0]["start_date"] == datetime(2019, 11, 1, tzinfo=UTC)
    assert result["work_experience"][0]["end_date"] == datetime(2022, 6, 1, tzinfo=UTC)
    assert result["work_experience"][0]["responsibilities"] == ["Client portfolio management"]
    assert result["education"][0]["start_date"] == datetime(2010, 9, 1, tzinfo=UTC)
    assert result["education"][0]["end_date"] == datetime(2015, 6, 1, tzinfo=UTC)
    assert result["metadata"]["extracted_language"] == profile.source_language
    assert result["metadata"]["extraction_model"] == "fake-model"


def test_normalizes_country_to_english():
    profile = CVProfile(full_name="Jane Doe", city="Fes", country="Maroc")

    result = build_candidate_profile(profile, extraction_model="llm", prompt_version="v4")

    assert result["contact"]["location"] == {"city": "Fes", "country": "Morocco"}


def test_finished_job_is_not_current():
    profile = CVProfile(experiences=[Experience(title="QA", start="2018", end="2020")])

    result = build_candidate_profile(profile, extraction_model="llm", prompt_version="v4")

    assert result["work_experience"][0]["is_current"] is False
    assert result["work_experience"][0]["end_date"] == datetime(2020, 1, 1, tzinfo=UTC)


def test_falls_back_to_description_and_keeps_unknowns_empty():
    profile = CVProfile(
        experiences=[
            Experience(description="Did A\n• Did B", current=True, start="201 1")
        ]
    )

    result = build_candidate_profile(
        profile, extraction_model="local", prompt_version="v1"
    )

    assert result["first_name"] is None
    assert result["last_name"] is None
    assert result["contact"]["location"] is None
    assert result["work_experience"][0]["responsibilities"] == ["Did A", "Did B"]
    assert result["work_experience"][0]["start_date"] is None
    assert result["work_experience"][0]["end_date"] is None
    assert result["work_experience"][0]["is_current"] is True
