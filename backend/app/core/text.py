"""Text normalisation for matching names (products, customers). Arabic-aware, deterministic."""

import re
import unicodedata

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")  # harakat + tatweel
_ARABIC_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_SPACES = re.compile(r"\s+")


def normalize_name(value: str) -> str:
    s = unicodedata.normalize("NFKC", value or "")
    s = _DIACRITICS.sub("", s).translate(_ARABIC_MAP).translate(_DIGITS).casefold()
    return _SPACES.sub(" ", s).strip()


def clean_text(value: str | None, max_len: int) -> str:
    """Trim, collapse whitespace, drop control characters. Rejects markup characters upstream (schemas)."""
    s = "".join(ch for ch in (value or "") if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    return s.strip()[:max_len]
