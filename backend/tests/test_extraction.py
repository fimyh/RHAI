import asyncio
from datetime import datetime

from app.extraction import LocalMarkdownExtractor, clean_list, clean_profile
from app.models import CVProfile, Experience

MARKDOWN = """# Jane Doe

jane@example.com | +33 6 12 34 56 78
Location: Paris
https://github.com/jane

## Summary

Backend developer with 5 years of experience.

## Skills

Python, FastAPI, MongoDB

## Experience

- Backend Developer at Acme 2020-01 - 2024-12
- Intern at Startup 2019-06 - present

## Education

Institution: Université de Paris
Degree: Master
Field: Computer Science
2020-09 - 2023-06

## Languages

- French: native
- English: C1
"""


def test_local_extractor_parses_supported_fields():
    profile = asyncio.run(LocalMarkdownExtractor().extract(MARKDOWN))

    assert profile.full_name == "Jane Doe"
    assert profile.email == "jane@example.com"
    assert profile.phone == "+33 6 12 34 56 78"
    assert profile.location == "Paris"
    assert profile.links == ["https://github.com/jane"]
    assert profile.skills == ["Python", "FastAPI", "MongoDB"]
    assert profile.summary == "Backend developer with 5 years of experience."
    assert profile.experiences[0].title == "Backend Developer"
    assert profile.experiences[0].company == "Acme"
    assert profile.experiences[0].start == "2020-01"
    assert profile.experiences[0].end == "2024-12"
    assert profile.experiences[1].current is True
    assert profile.education[0].institution == "Université de Paris"
    assert profile.education[0].degree == "Master"
    assert profile.education[0].start == "2020-09"
    assert profile.languages[0].language == "French"
    assert profile.languages[0].level == "native"
    assert profile.languages[1].level == "C1"


PLAIN_FRENCH_MARKDOWN = """Jean Dupont
jean@example.com
PROFIL
Développeur backend
Compétences: Python, FastAPI
EXPÉRIENCE
PROFESSIONNEL
Développeur | 2019 – 2022
Livraison d'un service interne
Lead | 2023 – aujourd'hui
FORMATION
Institution: Université de Paris
LANGUES
Français: native
"""


def test_local_extractor_parses_plain_text_sections_and_year_ranges():
    profile = asyncio.run(LocalMarkdownExtractor().extract(PLAIN_FRENCH_MARKDOWN))

    assert profile.summary.startswith("Développeur backend")
    assert profile.skills == ["Python", "FastAPI"]
    assert profile.experiences[0].title == "Développeur"
    assert profile.experiences[0].start == "2019"
    assert profile.experiences[0].end == "2022"
    assert "service interne" in profile.experiences[0].description
    assert len(profile.experiences) == 2
    assert profile.experiences[1].current is True
    assert profile.education[0].institution == "Université de Paris"
    assert profile.languages[0].language == "Français"
    assert profile.languages[0].level == "native"


FRENCH_CV_WITH_ALL_SECTIONS = """Sophie Martin
Ingénieure en informatique

(+212) 06 10 06 15 91

Fes, Maroc

sophie@example.com

PROFIL
Testeuse passionnée par la qualité.

EXPÉRIENCE
PROFESSIONNEL
LE
ALTEN-MAROC
Ingénieur test et validation | 2023 – AUJOURD’HUI
Missions : préparer les tests.
VOCALINK CALL CENTER
Technicien FAI | 2019 – 2023
ALAM-TECH
Responsable technique | 201 1 – 2015
FORMATION
Diplôme Universitaire Bac +5 en Génie Logiciel et Systèmes d'Information
en Développement Informatique
Ecole Nationale des Sciences Appliquées | 2021 - 2022, Fès, Maroc
Diplôme de Technicien Spécialisé en Gestion Informatisée
Ecole PASCAL d'informatique et Gestion | 2006 – 2007, Fès, Maroc
CERTIFICATION
ISTQB® Niveau Fondation
QSI CONSEIL| 2023, Fès, Maroc | Identifiant de la certification 105758
LANGUES
Arabe : Langue Maternelle
Français : Professionnel
Anglais : Moyenne
"""


def test_local_extractor_keeps_all_sections_of_a_french_cv():
    profile = asyncio.run(LocalMarkdownExtractor().extract(FRENCH_CV_WITH_ALL_SECTIONS))

    assert profile.phone == "(+212) 06 10 06 15 91"
    assert profile.location == "Fes, Maroc"
    assert profile.experiences[0].company == "ALTEN-MAROC"
    assert profile.experiences[0].title == "Ingénieur test et validation"
    assert profile.experiences[0].start == "2023"
    assert profile.experiences[0].current is True
    assert profile.experiences[1].company == "VOCALINK CALL CENTER"
    assert profile.experiences[1].end == "2023"
    assert profile.experiences[2].company == "ALAM-TECH"
    assert profile.experiences[2].start == "201 1"
    assert profile.experiences[2].end == "2015"
    assert len(profile.education) == 2
    assert profile.education[0].degree.startswith("Diplôme Universitaire")
    assert profile.education[0].institution == "Ecole Nationale des Sciences Appliquées"
    assert profile.education[0].start == "2021"
    assert profile.education[1].institution == "Ecole PASCAL d'informatique et Gestion"
    assert profile.certifications[0].name == "ISTQB® Niveau Fondation"
    assert profile.certifications[0].issuer == "QSI CONSEIL"
    assert profile.certifications[0].date == "2023"
    assert profile.certifications[0].identifier == "105758"
    assert [(lang.language, lang.level) for lang in profile.languages] == [
        ("Arabe", "native"),
        ("Français", "professionnel"),
        ("Anglais", "moyenne"),
    ]


def test_local_extractor_does_not_invent_missing_fields():
    profile = asyncio.run(LocalMarkdownExtractor().extract("just some unlabelled text"))

    assert profile.full_name is None
    assert profile.email is None
    assert profile.phone is None
    assert profile.location is None
    assert profile.links == []
    assert profile.skills == []
    assert profile.summary is None


FRENCH_HEADER = """Anas MARAHATI
Né le 25 mai 1991 (31 ans)
Marié
marahati.anass@gmail.com
+212 6 21 69 70 19
Fès , Maroc
"""


def test_local_extractor_reads_french_header_fields():
    profile = asyncio.run(LocalMarkdownExtractor().extract(FRENCH_HEADER))

    assert profile.full_name == "Anas MARAHATI"
    assert profile.date_of_birth == datetime(1991, 5, 25)
    assert profile.age_at_time_of_resume == 31
    assert profile.marital_status == "Married"
    assert profile.city == "Fès"
    assert profile.country == "Morocco"
    assert profile.source_language == "fr"


def test_local_extractor_leaves_unknown_header_fields_empty():
    profile = asyncio.run(LocalMarkdownExtractor().extract("# Jane Doe\n\njane@example.com\n"))

    assert profile.date_of_birth is None
    assert profile.age_at_time_of_resume is None
    assert profile.marital_status is None
    assert profile.country is None
    assert profile.source_language is None


def test_clean_list_drops_layout_noise_and_merges_split_values():
    assert clean_list(
        [
            "•  ISTQB Foundation  @Certified",
            "de premier niveau,",
            "FTTH et les services associés (VOIP",
            "IPTV.)",
            "Agilité / JIRA",
            "Agilité / JIRA",
        ],
        skills=True,
    ) == ["ISTQB Foundation", "FTTH et les services associés (VOIP IPTV)", "Agilité / JIRA"]


def test_clean_list_drops_action_words_and_sentence_fragments_from_skills():
    assert clean_list(
        ["Analyser", "périmètres d'accès ADSL", "diagnostiquer et résoudre les incidents"],
        skills=True,
    ) == []


def test_clean_list_keeps_responsibilities_that_start_with_an_action():
    assert clean_list(["Analyser les exigences du projet"]) == ["Analyser les exigences du projet"]


def test_clean_profile_cleans_skills_and_responsibilities():
    profile = CVProfile(
        skills=["•  JIRA", "@Certified"],
        experiences=[Experience(responsibilities=["•  Rédiger les tests", "Planifier les tests"])],
    )

    cleaned = clean_profile(profile)

    assert cleaned.skills == ["JIRA"]
    assert cleaned.experiences[0].responsibilities == ["Rédiger les tests", "Planifier les tests"]


def test_clean_profile_canonicalizes_country():
    # Both collections take country from here, so a CV that said "Maroc" must not be searchable
    # only as "Maroc". An unknown value stays as it is: never guess a country.
    assert clean_profile(CVProfile(country="Maroc")).country == "Morocco"
    assert clean_profile(CVProfile(country=" maroc  ")).country == "Morocco"
    assert clean_profile(CVProfile(country="Fès")).country == "Fès"
    assert clean_profile(CVProfile()).country is None
