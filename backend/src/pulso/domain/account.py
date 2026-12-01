"""Accounts and workspaces (US-09, US-10): what counts as a valid email, password and slug."""

import re
import unicodedata

MIN_PASSWORD = 10
MAX_PASSWORD = 128
SLUG_MIN, SLUG_MAX = 3, 40
# Slugs that would collide with app routes or read as official.
RESERVED_SLUGS = frozenset(
    {"admin", "api", "app", "login", "logout", "signup", "settings", "status", "pulso", "www"}
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SLUG = re.compile(rf"^[a-z0-9](?:[a-z0-9-]{{{SLUG_MIN - 2},{SLUG_MAX - 2}}})[a-z0-9]$")


class InvalidAccount(ValueError):
    """The message is safe to show to the user."""


def normalize_email(email: str) -> str:
    e = email.strip().lower()
    if len(e) > 254 or not _EMAIL.match(e):
        raise InvalidAccount("Enter a valid email address.")
    return e


def validate_password(password: str, email: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise InvalidAccount(f"Use a password of at least {MIN_PASSWORD} characters.")
    if password.strip().lower() == email.strip().lower():
        raise InvalidAccount("The password cannot be your email.")


def validate_slug(slug: str) -> str:
    if slug in RESERVED_SLUGS:
        raise InvalidAccount("That address is reserved. Choose another one.")
    if not _SLUG.match(slug) or "--" in slug:
        raise InvalidAccount(
            f"Use {SLUG_MIN}-{SLUG_MAX} lowercase letters, numbers or single hyphens, "
            "starting and ending with a letter or number."
        )
    return slug


def slugify(text: str) -> str:
    """'Café Ñandú Labs' → 'cafe-nandu-labs'. Always returns something `validate_slug` accepts,
    except for reserved words, which the caller must still check."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)[:SLUG_MAX].strip("-")
    if len(slug) < SLUG_MIN:
        slug = f"{slug}-status".strip("-") if slug else "my-status"
    return slug
