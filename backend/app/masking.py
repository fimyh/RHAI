"""Response-side masking for guests. Stored records keep the real values."""

import re

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{6,}\d")


def mask_email(value: str | None) -> str | None:
    if not value:
        return value
    local, at, domain = value.partition("@")
    if not at:
        return "***"
    tld = domain.rsplit(".", 1)[-1] if "." in domain else ""
    return f"{local[:1]}***@***{'.' + tld if tld else ''}"


def mask_phone(value: str | None) -> str | None:
    if not value:
        return value
    digits = "".join(char for char in value if char.isdigit())
    return f"***{digits[-2:]}" if len(digits) >= 2 else "***"


def _phone(match: re.Match[str]) -> str:
    # 9+ digits is a phone number; a year range such as "2019 - 2021" has 8 and survives.
    return "[hidden phone]" if sum(c.isdigit() for c in match.group()) >= 9 else match.group()


def scrub_text(value: str | None) -> str | None:
    """Catch contact details typed into free text (CV summary, responsibilities)."""
    if not value:
        return value
    return PHONE_RE.sub(_phone, EMAIL_RE.sub("[hidden email]", value))
