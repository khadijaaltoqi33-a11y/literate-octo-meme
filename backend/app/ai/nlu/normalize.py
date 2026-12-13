"""Normalisation + tokenisation for the Omani Arabic understanding agent (deterministic)."""

import re

from app.core.text import normalize_name

_PUNCT = re.compile(r"[؟?!,،؛;:\"'«»()\[\]{}…\-–—_/\\|*#@~^`]+")
_DOT_NOT_DECIMAL = re.compile(r"(?<!\d)\.|\.(?!\d)")
_DIGIT_WORD = re.compile(r"(\d)([^\d\s.])|([^\d\s.بو])(\d)")


def normalize(text: str) -> str:
    s = (text or "").replace("٫", ".").replace("٬", "")
    s = normalize_name(s)
    s = _PUNCT.sub(" ", s)
    s = _DOT_NOT_DECIMAL.sub(" ", s)
    s = _DIGIT_WORD.sub(lambda m: f"{m.group(1)} {m.group(2)}" if m.group(1) else f"{m.group(3)} {m.group(4)}", s)
    return re.sub(r"\s+", " ", s).strip()


def tokenize(text: str) -> list[str]:
    return normalize(text).split()


def stem(word: str) -> str:
    """Very light stem for name matching: drop the definite article and a final ه/ات."""
    w = word
    if w.startswith("ال") and len(w) > 3:
        w = w[2:]
    for suf in ("ات", "ه"):
        if w.endswith(suf) and len(w) > len(suf) + 1:
            w = w[: -len(suf)]
            break
    return w
