import logging
import re
import unicodedata
from datetime import datetime
from typing import Protocol

from app import config
from app.models import Certification, CVProfile, Education, Experience, Language

log = logging.getLogger("extraction")


class CVExtractor(Protocol):
    model: str
    prompt_version: str
    tokens_used: int

    async def extract(self, markdown: str) -> CVProfile: ...


class FallbackExtractor:
    """LLM first; a failed call falls back to the offline parser, no job is lost."""

    def __init__(self, primary: CVExtractor, fallback: CVExtractor) -> None:
        self._primary = primary
        self._fallback = fallback
        self._used = primary

    @property
    def model(self) -> str:
        return self._used.model

    @property
    def prompt_version(self) -> str:
        return self._used.prompt_version

    @property
    def tokens_used(self) -> int:
        return getattr(self._used, "tokens_used", 0)

    @property
    def used_fallback(self) -> bool:
        """True when the last call dropped to the offline parser (an LLM error, not a choice)."""
        return self._used is self._fallback

    async def extract(self, markdown: str) -> CVProfile:
        try:
            profile = await self._primary.extract(markdown)
        except Exception as exc:  # noqa: BLE001 - any LLM failure must not stall the queue
            # Only our own HTTP errors carry a safe message (status + provider body). A JSON or
            # validation error embeds the model's reply, i.e. CV text, so it is never printed.
            detail = f": {exc}" if isinstance(exc, RuntimeError) else ""
            log.warning("LLM extraction failed (%s)%s; using local parser", type(exc).__name__, detail)
            self._used = self._fallback
            return await self._fallback.extract(markdown)
        self._used = self._primary
        return profile

    async def aclose(self) -> None:
        if hasattr(self._primary, "aclose"):
            await self._primary.aclose()


def build_extractor() -> CVExtractor:
    if not config.LLM_ENABLED:
        return LocalMarkdownExtractor()
    from app.llm_extractor import LLMCVExtractor

    return FallbackExtractor(LLMCVExtractor(), LocalMarkdownExtractor())


_BULLET = re.compile(r"^[\s•▪◦*·\-–—]+")
_QUALIFIER_ONLY = re.compile(
    r"^(?:de\s+|du\s+)?(?:premier|tres\s+bon|bon|excellent|moyen)?\s*niveau$", re.I
)
_NOISE_VALUES = {"", "-", "--", "n/a", "na", "none", "@certified", "certified", "certifie"}
# A one-word action is a responsibility, not a skill ("Analyser").
_ACTION_WORDS = {
    "analyser", "analyser", "diagnostiquer", "resoudre", "gerer", "planifier", "superviser",
    "rapporter", "developper", "realiser", "administrer", "assurer", "coordonner", "analize",
    "analyze", "manage", "report", "develop", "implement", "configure",
}
# "iOS" starts lowercase but is a product, not a sentence continuation.
_INITIALISM = re.compile(r"^[a-z][A-Z]{1,3}\b")
# Certification badges glued to a value: "ISTQB Foundation @Certified".
_BADGE = re.compile(r"@\s*[\w\s]{0,20}certifi(?:e|ed)\b", re.I)


def clean_list(values: list[str], *, skills: bool = False) -> list[str]:
    """Turn raw list values into clean, self-contained items.

    The LLM and the offline parser both inherit the CV layout: bullets, "@Certified" badges,
    qualifiers standing on their own and values split across table cells. Clean them up so the
    stored data is usable for search and analysis.
    """
    items: list[str] = []
    pending = ""
    for raw in values:
        text = _BULLET.sub("", str(raw or "")).strip()
        text = _BADGE.sub("", text)
        text = re.sub(r"\s+", " ", text).strip(" \t\"'«»")
        dangling = text.endswith((",", "-", "–", ";"))
        text = text.replace(".)", ")").rstrip(" .,;")
        if not text or text.lower() in _NOISE_VALUES:
            continue
        if _QUALIFIER_ONLY.fullmatch(text):
            continue
        if skills and (
            text.lower() in _ACTION_WORDS
            or (text[0].islower() and not _INITIALISM.match(text))
        ):
            continue
        if pending:
            text = f"{pending} {text}"
            pending = ""
        if (dangling or text.count("(") > text.count(")")) and len(text.split()) <= 8:
            pending = text
            continue
        if not any(existing.lower() == text.lower() for existing in items):
            items.append(text)
    if pending:
        text = pending.replace(".)", ")").rstrip(" .,;")
        if text and text.lower() not in _NOISE_VALUES:
            items.append(text)
    return items


COUNTRY_VALUES = {
    "maroc": "Morocco", "morocco": "Morocco", "france": "France",
    "belgique": "Belgium", "belgium": "Belgium", "tunisie": "Tunisia",
    "tunisia": "Tunisia", "algerie": "Algeria", "algeria": "Algeria",
    "espagne": "Spain", "spain": "Spain", "allemagne": "Germany",
    "germany": "Germany", "royaume uni": "United Kingdom",
    "united kingdom": "United Kingdom", "canada": "Canada",
}


def canonical_country(value: str | None) -> str | None:
    """Country in English, whatever spelling the CV or the search box used; unknown passes through.

    One function on purpose: `candidates` and `candidate_profiles` must agree, or a search on the
    canonical name silently returns nothing. Unknown values pass through unchanged -- guessing a
    country from a city is inventing data.
    """
    if not value:
        return None
    return COUNTRY_VALUES.get(LocalMarkdownExtractor._ascii_key(value), value)


def clean_profile(profile: CVProfile) -> CVProfile:
    """Apply `clean_list` to every list field that carries free text, and canonicalize country."""
    return profile.model_copy(
        update={
            "country": canonical_country(profile.country),
            "skills": clean_list(profile.skills, skills=True),
            "experiences": [
                experience.model_copy(
                    update={"responsibilities": clean_list(experience.responsibilities)}
                )
                for experience in profile.experiences
            ],
        }
    )


class LocalMarkdownExtractor:
    """Offline markdown parser: unknown fields stay None, nothing is invented."""

    model = "local-markdown-v4"
    prompt_version = "v4"
    tokens_used = 0

    EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
    PHONE = re.compile(r"(?<!\d)\(?\+?\d[\d ().-]{6,}\d\)?(?!\d)")
    URL = re.compile(r"https?://[^\s<>]+")
    DATE_RANGE = re.compile(
        r"((?:\d{4}|\d{2,3}\s\d{1,2})(?:-\d{2})?)\s*(?:-|–|—|\bto\b|\bà\b)\s*"
        r"((?:\d{4}|\d{2,3}\s\d{1,2})(?:-\d{2})?|present|current|aujourd['’]hui|today)",
        re.I,
    )
    HEADING = re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*#*\s*$")
    SKILLS_LABEL = re.compile(
        r"^\s*(?:[-*•]\s*)?(?:skills?|compétences?|competences?|technologies|tech stack)"
        r"\s*[:\-]\s*(.+?)\s*$",
        re.I,
    )
    LANGUAGE_LEVEL = re.compile(
        r"^\s*([A-Za-zÀ-ÿ][\wÀ-ÿ' -]{1,30})\s*[:\-–—]\s*"
        r"(langue maternelle|maternelle|natif|native|fluent|professional|professionnel|courant|advanced|"
        r"avancé|intermediate|intermédiaire|moyenne|débutant|bilingual|bilingue|"
        r"A1|A2|B1|B2|C1|C2)\b",
        re.I,
    )
    CURRENT_WORDS = {"present", "current", "aujourd'hui", "aujourd’hui", "today"}
    MONTHS = {
        "january": 1, "janvier": 1, "fevrier": 2, "mars": 3, "march": 3, "avril": 4,
        "april": 4, "mai": 5, "may": 5, "juin": 6, "june": 6, "juillet": 7, "july": 7,
        "aout": 8, "august": 8, "septembre": 9, "september": 9, "octobre": 10,
        "october": 10, "novembre": 11, "november": 11, "decembre": 12, "december": 12,
    }
    LOCATION_PAIR = re.compile(
        r"([A-ZÀ-Ý][\wÀ-ÿ'’-]*(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]*)*)\s*,\s*"
        r"([A-ZÀ-Ý][\wÀ-ÿ'’-]*(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]*)*)\s*$"
    )
    DOB_TEXT = re.compile(r"\b(\d{1,2})(?:er)?\s+([^\W\d_]+)\s+(\d{4})\b", re.I)
    DOB_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
    DOB_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
    AGE = re.compile(r"\b(\d{1,2})\s*(?:ans|years?(?:\s+old)?)\b", re.I)
    MARITAL = re.compile(
        r"\b(mari[ée]e?|celibataire|célibataire|single|divorce\w*|veuf\w*|widowed|married)\b", re.I
    )
    MARITAL_VALUES = {
        "marie": "Married", "mariee": "Married", "married": "Married",
        "celibataire": "Single", "single": "Single",
        "divorce": "Divorced", "divorcee": "Divorced", "divorced": "Divorced",
        "veuf": "Widowed", "veuve": "Widowed", "widowed": "Widowed",
    }
    FR_MARKERS = (
        "né le", "nee le", "née le", "marié", "mairie", "célibataire", "compétences",
        "competences", "parcours", "formation", "langues", "diplôme", "expériences",
    )
    EN_MARKERS = (
        "born on", "date of birth", "married", "single", "work experience", "education",
        "skills", "languages", "summary", "profile",
    )
    SECTION_ALIASES = {
        "summary": "summary",
        "profile": "summary",
        "profil": "summary",
        "about": "summary",
        "skills": "skills",
        "competences": "skills",
        "technologies": "skills",
        "tech stack": "skills",
        "experience": "experience",
        "experiences": "experience",
        "professionnel": "experience",
        "work experience": "experience",
        "employment": "experience",
        "education": "education",
        "formation": "education",
        "certification": "certifications",
        "certifications": "certifications",
        "certificats": "certifications",
        "languages": "languages",
        "langues": "languages",
    }

    async def extract(self, markdown: str) -> CVProfile:
        return CVProfile.model_validate(self.parse(markdown))

    def parse(self, markdown: str) -> dict:
        lines = markdown.splitlines()
        sections = self._sections(lines)
        location = self._labelled(lines, ("location", "localisation", "city", "ville")) or (
            self._header_location(lines)
        )
        city, country = self._split_location(location)
        return {
            "full_name": self._name(lines),
            "email": self._first(self.EMAIL, markdown),
            "phone": self._phone(markdown),
            "location": location,
            "city": city,
            "country": country,
            "date_of_birth": self._date_of_birth(markdown),
            "age_at_time_of_resume": self._age(markdown),
            "marital_status": self._marital_status(markdown),
            "source_language": self._source_language(markdown),
            "links": list(
                dict.fromkeys(m.group(0).rstrip(".,);") for m in self.URL.finditer(markdown))
            ),
            "skills": self._skills(sections, lines),
            "summary": self._text_section(sections, ("summary",)),
            "experiences": self._experiences(sections),
            "education": self._education(sections),
            "certifications": self._certifications(sections),
            "languages": self._languages(sections),
        }

    @classmethod
    def _section_key(cls, label: str) -> str | None:
        text = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()
        text = re.sub(r"[^a-z0-9 ]", " ", text)
        return cls.SECTION_ALIASES.get(" ".join(text.split()))

    def _sections(self, lines: list[str]) -> dict[str, list[str]]:
        sections: dict[str, list[str]] = {}
        current = None
        for line in lines:
            heading = self.HEADING.match(line)
            label = heading.group(1) if heading else line.strip(" #*_:-")
            key = self._section_key(label)
            if key:
                current = key
                sections.setdefault(current, [])
            elif current is not None:
                sections[current].append(line)
        return sections

    @staticmethod
    def _section_lines(sections: dict[str, list[str]], names: tuple[str, ...]) -> list[str]:
        return [line for name in names for line in sections.get(name, [])]

    @staticmethod
    def _first(pattern: re.Pattern, text: str) -> str | None:
        match = pattern.search(text)
        return match.group(0) if match else None

    def _phone(self, text: str) -> str | None:
        for match in self.PHONE.finditer(text):
            value = match.group(0).strip()
            digits = re.sub(r"\D", "", value)
            if 8 <= len(digits) <= 15:
                return value
        return None

    def _name(self, lines: list[str]) -> str | None:
        for line in lines[:5]:
            value = re.sub(r"^[\s#*_-]+|[\s#*_-]+$", "", line)
            if not value or self.EMAIL.search(value):
                continue
            if re.fullmatch(r"[A-ZÀ-Ý][\w'’-]+(?:\s+[A-ZÀ-Ý][\w'’-]+){1,2}", value):
                return value
        return None

    @staticmethod
    def _labelled(lines: list[str], labels: tuple[str, ...]) -> str | None:
        pattern = re.compile(
            r"^\s*(?:[-*•]\s*)?(?:" + "|".join(labels) + r")\s*[:\-]\s*(.+?)\s*$", re.I
        )
        for line in lines:
            match = pattern.match(line)
            if match:
                return match.group(1).strip(" *_-")
        return None

    @staticmethod
    def _header_location(lines: list[str]) -> str | None:
        # CV headers often put "City, Country" on its own line with no "Location:" label.
        for line in lines[:8]:
            value = line.strip(" #*_:-")
            match = LocalMarkdownExtractor.LOCATION_PAIR.search(value)
            if match and "@" not in match.group(0) and not re.search(r"\d", match.group(0)):
                return f"{match.group(1)}, {match.group(2)}"
        for line in lines[:8]:
            value = line.strip(" #*_-")
            if (
                "," in value
                and len(value) < 60
                and not re.search(r"\d|@", value)
                and value.count(" ") < 6
            ):
                return value
        return None

    @classmethod
    def _split_location(cls, location: str | None) -> tuple[str | None, str | None]:
        if not location:
            return None, None
        parts = [part.strip() for part in location.split(",") if part.strip()]
        if not parts:
            return None, None
        city = parts[0]
        country = parts[-1] if len(parts) > 1 else None
        if country:
            country = canonical_country(country)
        return city, country

    @classmethod
    def _date_of_birth(cls, markdown: str) -> datetime | None:
        for match in cls.DOB_ISO.finditer(markdown):
            try:
                return datetime(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                break
        for match in cls.DOB_SLASH.finditer(markdown):
            day, month, year = (int(group) for group in match.groups())
            try:
                return datetime(year, month, day)
            except ValueError:
                continue
        for match in cls.DOB_TEXT.finditer(markdown):
            month = cls.MONTHS.get(cls._ascii_key(match.group(2)))
            if not month:
                continue
            try:
                return datetime(int(match.group(3)), month, int(match.group(1)))
            except ValueError:
                continue
        return None

    @staticmethod
    def _age(markdown: str) -> int | None:
        match = LocalMarkdownExtractor.AGE.search(markdown)
        if not match:
            return None
        age = int(match.group(1))
        return age if 15 <= age <= 100 else None

    @classmethod
    def _marital_status(cls, markdown: str) -> str | None:
        match = cls.MARITAL.search(markdown)
        if not match:
            return None
        return cls.MARITAL_VALUES.get(cls._ascii_key(match.group(1)))

    @classmethod
    def _source_language(cls, markdown: str) -> str | None:
        text = markdown.lower()
        french = sum(text.count(marker) for marker in cls.FR_MARKERS)
        english = sum(text.count(marker) for marker in cls.EN_MARKERS)
        if french == english:
            return None
        return "fr" if french > english else "en"

    @staticmethod
    def _ascii_key(value: str) -> str:
        text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
        return " ".join(text.split())

    def _skills(self, sections: dict[str, list[str]], lines: list[str]) -> list[str]:
        items: list[str] = []
        values = [line.strip() for line in self._section_lines(sections, ("skills",))]
        if not values:
            values = [
                match.group(1)
                for line in lines
                if (match := self.SKILLS_LABEL.match(line))
            ]
        for value in values:
            value = re.sub(r"^\s*[-*•]\s*", "", value)
            for part in re.split(r"[,;|]|\s{2,}", value):
                token = part.strip(" •-")
                if token and len(token) < 40 and not self.DATE_RANGE.search(token):
                    items.append(token)
        return list(dict.fromkeys(items))

    def _text_section(self, sections: dict[str, list[str]], names: tuple[str, ...]) -> str | None:
        values = []
        for line in self._section_lines(sections, names):
            value = re.sub(r"^\s*[-*•]\s*", "", line.strip())
            if value:
                values.append(value)
        return " ".join(values) or None

    def _experiences(self, sections: dict[str, list[str]]) -> list[Experience]:
        entries = []
        pending_company = None
        for line in self._section_lines(sections, ("experience",)):
            value = re.sub(r"^\s*[-*•]\s*", "", line.strip())
            if not value:
                continue
            dates = self.DATE_RANGE.search(value)
            if not dates and " at " not in value and "|" not in value:
                # CVs often put the ALL-CAPS company on the line above "title | dates".
                if value.upper() == value and len(value) < 40:
                    pending_company = value
                elif entries:
                    entries[-1].description = " ".join(
                        part for part in (entries[-1].description, value) if part
                    )
                continue
            start = end = None
            current = None
            if dates:
                start = dates.group(1)
                raw_end = dates.group(2)
                current = raw_end.lower() in self.CURRENT_WORDS
                end = None if current else raw_end
                value = (value[: dates.start()] + " " + value[dates.end() :]).strip("–- |").strip()
            if not value:
                continue
            title = company = None
            if " at " in value:
                title, company = (part.strip() for part in value.split(" at ", 1))
            elif "|" in value:
                title, company = (part.strip() for part in value.split("|", 1))
            if not title and not company:
                title = value or None
            company = company or pending_company
            pending_company = None
            entries.append(
                Experience(
                    company=company,
                    title=title,
                    start=start,
                    end=end,
                    current=current,
                    description=value if not company and not title else None,
                )
            )
        return entries

    def _education(self, sections: dict[str, list[str]]) -> list[Education]:
        entries = []
        current: dict[str, str | None] = {}
        in_degree = False
        for line in self._section_lines(sections, ("education",)):
            value = re.sub(r"^\s*[-*•]\s*", "", line.strip())
            if not value:
                continue
            if re.match(
                r"^(dipl[ôo]me|master|licence|bac\b|degree|bachelor|doctorat)\b(?!\s*[:\-])",
                value,
                re.I,
            ):
                if current:
                    entries.append(Education(**current))
                current = {"degree": value}
                in_degree = True
                continue
            if in_degree and not self.DATE_RANGE.search(value) and "|" not in value and ":" not in value:
                current["degree"] = " ".join(part for part in (current.get("degree"), value) if part)
                continue
            in_degree = False
            for label, key in (
                ("institution", "institution"),
                ("school", "institution"),
                ("university", "institution"),
                ("degree", "degree"),
                ("diploma", "degree"),
                ("field", "field"),
                ("major", "field"),
            ):
                match = re.match(rf"^\s*{label}\s*[:\-]\s*(.+)$", value, re.I)
                if match:
                    current[key] = match.group(1).strip()
            if "|" in value:
                current["institution"] = value.split("|", 1)[0].strip()
            dates = self.DATE_RANGE.search(value)
            if dates:
                current["start"] = dates.group(1)
                current["end"] = (
                    None if dates.group(2).lower() in self.CURRENT_WORDS else dates.group(2)
                )
        if current:
            entries.append(Education(**current))
        return entries

    def _certifications(self, sections: dict[str, list[str]]) -> list[Certification]:
        entries = []
        current: dict[str, str | None] = {}
        for line in self._section_lines(sections, ("certifications",)):
            value = re.sub(r"^\s*[-*•]\s*", "", line.strip())
            if not value:
                continue
            if not current:
                current = {"name": value}
                continue
            for part in (part.strip() for part in value.split("|") if part.strip()):
                identifier = re.search(
                    r"identifiant\s*(?:de la certification)?\s*[:#]?\s*([\w-]+)", part, re.I
                )
                if identifier:
                    current["identifier"] = identifier.group(1)
                    continue
                if self.DATE_RANGE.search(part) or re.match(r"^\d{4}(?:-\d{2})?(?:\s*,|$)", part):
                    current["date"] = re.match(r"\d{4}(?:-\d{2})?", part).group(0)
                    continue
                current["issuer"] = part.split(",", 1)[0].strip()
            entries.append(Certification(**current))
            current = {}
        if current:
            entries.append(Certification(**current))
        return entries

    def _languages(self, sections: dict[str, list[str]]) -> list[Language]:
        entries = []
        for line in self._section_lines(sections, ("languages",)):
            value = re.sub(r"^\s*[-*•]\s*", "", line.strip())
            match = self.LANGUAGE_LEVEL.match(value)
            if match:
                level = match.group(2)
                if level.lower() in {"natif", "maternelle", "langue maternelle"}:
                    level = "native"
                entries.append(
                    Language(
                        language=match.group(1).strip(),
                        level=level.upper() if re.fullmatch(r"[A-C][12]", level, re.I) else level.lower(),
                    )
                )
        return entries
