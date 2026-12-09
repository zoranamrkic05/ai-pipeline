"""Normalizacija naziva leka koji lekar unese ("Brufen 400 mg" -> "brufen")."""

from __future__ import annotations

import re
import unicodedata

# (?<!-): broj posle crtice nije doza nego deo naziva (npr. izotop "Iodide I-131")
_DOSE = re.compile(
    r"(?<!-)\b\d+([.,]\d+)?\s*(mg|g|mcg|µg|ug|ml|iu|ij|%|tbl|tableta|tablete|kaps|kapsule)?\b",
    re.IGNORECASE,
)
_FORMS = re.compile(
    r"\b(tablet[ae]?|tbl|film|kapsul[ae]|kaps|sirup|sirupa|amp|ampula|retard|forte|sr|xr|mr)\b",
    re.IGNORECASE,
)
_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")
_SPACES = re.compile(r"\s+")

_SERBIAN = str.maketrans({"đ": "dj", "Đ": "dj"})


def normalize_name(raw: str) -> str:
    text = (raw or "").translate(_SERBIAN)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = _DOSE.sub(" ", text)
    text = _FORMS.sub(" ", text)
    text = _NON_ALNUM.sub(" ", text)
    return _SPACES.sub(" ", text).strip()
