"""Seed the database with 100 dummy candidates, each with its source document.

Idempotent: previous seed rows (source="seed") are removed first.

    uv run python -m scripts.seed
"""

import asyncio
import hashlib
import random
from datetime import UTC, datetime, timedelta

from bson import ObjectId

from app.db import close, ensure_indexes, get_db
from app.models import CVProfile
from app.profiles import build_candidate_profile

SEED_SOURCE = "seed"
COUNT = 100

random.seed(42)

FIRST_NAMES = [
    "Amine", "Sarah", "Youssef", "Claire", "Mehdi", "Laura", "Karim", "Emma",
    "Hugo", "Inès", "Nadia", "Thomas", "Sofia", "Julien", "Leila", "Antoine",
    "Chloé", "Reda", "Manon", "Bilal",
]
LAST_NAMES = [
    "Benali", "Martin", "El Amrani", "Dubois", "Haddad", "Bernard", "Cherkaoui",
    "Petit", "Moreau", "Lefèvre", "Bouaziz", "Garnier", "Rossi", "Faure",
    "Tazi", "Rousseau", "Blanc", "Idrissi", "Guerin", "Lambert",
]
CITIES = [
    "Paris", "Lyon", "Toulouse", "Nantes", "Bordeaux", "Lille", "Marseille",
    "Rennes", "Grenoble", "Nice", "Casablanca", "Rabat", "Tunis", "Montréal",
    "Bruxelles",
]
COMPANIES = [
    "Sopra Steria", "Capgemini", "Atos", "Thales", "Orange", "BNP Paribas",
    "Airbus", "OVHcloud", "Dassault Systèmes", "Ubisoft", "Decathlon",
    "Carrefour", "Renault", "Sanofi", "Société Générale",
]
TITLES = [
    "Backend Developer", "Data Engineer", "DevOps Engineer", "Fullstack Developer",
    "Frontend Developer", "ML Engineer", "QA Engineer", "Tech Lead",
    "Cloud Architect", "Product Owner",
]
SKILLS = [
    "Python", "FastAPI", "Django", "MongoDB", "PostgreSQL", "Docker", "Kubernetes",
    "Terraform", "AWS", "Azure", "React", "TypeScript", "Node.js", "Java",
    "Spring Boot", "Go", "C#", ".NET", "PHP", "Laravel", "Symfony", "Vue.js",
    "GraphQL", "Kafka", "Redis", "Elasticsearch", "Linux", "Ansible", "CI/CD",
    "pandas", "Spark", "Machine Learning", "Agile", "Scrum",
]
LANGUAGES = [("Français", ["native", "C2", "C1"]), ("Anglais", ["C2", "C1", "B2"]),
             ("Arabe", ["native", "C2", "B1"]), ("Espagnol", ["B2", "B1"]),
             ("Allemand", ["B2", "A2"])]
LINKS = ["https://github.com/", "https://www.linkedin.com/in/"]


def make_profile(i: int) -> dict:
    first = FIRST_NAMES[i % len(FIRST_NAMES)]
    last = LAST_NAMES[(i * 7) % len(LAST_NAMES)]
    full_name = f"{first} {last}"
    title = TITLES[i % len(TITLES)]
    years = 1 + (i % 14)
    skills = random.sample(SKILLS, random.randint(4, 9))
    city = CITIES[i % len(CITIES)]

    experiences = []
    cursor = 2025 - years
    for n in range(random.randint(1, 3)):
        length = max(1, years // 3)
        start_year = min(cursor + n * length, 2025)
        end_year = start_year + length
        current = end_year >= 2025
        experiences.append(
            {
                "company": random.choice(COMPANIES),
                "title": title if n == 0 else random.choice(TITLES),
                "start": f"{start_year}-{random.randint(1, 12):02d}",
                "end": None if current else f"{min(end_year, 2025)}-{random.randint(1, 12):02d}",
                "current": current,
                "description": f"{random.randint(2, 8)} years building and maintaining systems.",
            }
        )

    profile = {
        "full_name": full_name,
        "email": f"candidate{i:03d}@example.com",
        "phone": f"+33 6 {random.randint(10, 99)} {random.randint(10, 99)} "
                 f"{random.randint(10, 99)} {random.randint(10, 99)}",
        "location": city,
        "links": [f"{link}{first.lower()}-{last.lower().replace(' ', '-')}"
                  for link in random.sample(LINKS, random.randint(1, 2))],
        "skills": skills,
        "summary": f"{title} with {years} years of experience, mostly with "
                   f"{', '.join(skills[:3])}.",
        "experiences": experiences,
        "education": [
            {
                "institution": f"Université de {city}",
                "degree": random.choice(["Master", "Licence", "Ingénieur"]),
                "field": random.choice(["Informatique", "Data Science", "Génie logiciel"]),
                "start": f"{2010 + (i % 5)}-09",
                "end": f"{2013 + (i % 5)}-06",
            }
        ],
        "languages": [
            {"language": lang, "level": random.choice(levels)}
            for lang, levels in random.sample(LANGUAGES, random.randint(1, 3))
        ],
    }
    # Validate against the real extraction contract so seed data cannot drift from the schema.
    return CVProfile.model_validate(profile).model_dump()


async def main() -> None:
    await ensure_indexes()
    db = get_db()

    deleted_docs = (await db.documents.delete_many({"source": SEED_SOURCE})).deleted_count
    deleted_cands = (await db.candidates.delete_many({"source": SEED_SOURCE})).deleted_count
    deleted_profiles = (await db.candidate_profiles.delete_many({"source": SEED_SOURCE})).deleted_count
    print(
        f"removed previous seed rows: {deleted_docs} documents, "
        f"{deleted_cands} candidates, {deleted_profiles} profiles"
    )

    now = datetime.now(UTC)
    documents, candidates, profiles = [], [], []
    for i in range(COUNT):
        profile = make_profile(i)
        doc_id = ObjectId()
        created = now - timedelta(days=COUNT - i, minutes=i * 7)
        markdown = (
            f"# {profile['full_name']}\n\n{profile['email']} | {profile['phone']}\n\n"
            f"## Skills\n\n{', '.join(profile['skills'])}\n\n## Summary\n\n{profile['summary']}\n"
        )
        documents.append(
            {
                "_id": doc_id,
                "sha256": hashlib.sha256(f"seed-{i}".encode()).hexdigest(),
                "original_filename": f"cv_{profile['full_name'].replace(' ', '_')}.pdf",
                "content_type": "application/pdf",
                "size_bytes": 50_000 + i * 137,
                "storage_ref": f"data/uploads/seed-{i:03d}.pdf",
                "status": "done",
                "attempts": 1,
                "error": None,
                "converter": "markitdown",
                "markdown": markdown,
                "claimed_at": None,
                "source": SEED_SOURCE,
                "created_at": created,
                "updated_at": created,
            }
        )
        candidates.append(
            {
                **profile,
                "document_id": doc_id,
                "extraction_model": "seed",
                "prompt_version": "seed-v1",
                "source": SEED_SOURCE,
                "created_at": created,
                "updated_at": created,
            }
        )
        rich_profile = build_candidate_profile(
            CVProfile.model_validate(profile),
            extraction_model="seed",
            prompt_version="seed-v1",
            imported_at=created,
        )
        profiles.append(
            {
                **rich_profile,
                "document_id": doc_id,
                "sha256": hashlib.sha256(f"seed-{i}".encode()).hexdigest(),
                "source": SEED_SOURCE,
                "created_at": created,
                "updated_at": created,
            }
        )

    await db.documents.insert_many(documents)
    await db.candidates.insert_many(candidates)
    await db.candidate_profiles.insert_many(profiles)
    print(
        f"inserted {len(candidates)} candidates, {len(profiles)} profiles "
        f"and {len(documents)} documents"
    )
    await close()


if __name__ == "__main__":
    asyncio.run(main())
