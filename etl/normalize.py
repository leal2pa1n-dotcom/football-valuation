"""
Cross-source player name matching.

Different providers format names differently:
    FPL:          "David Raya Martín"      (full name, both surnames)
    API-Football: "David Raya"             (first + primary surname)
    Transfermarkt: "David Raya Martin"     (no accent)
    Korean/Japanese: "Hee-Chan Hwang" vs "Hwang Hee-chan" (name order)

Normalization handles accents AND special characters (ø, đ, ł, ß, æ …) that
Unicode NFKD does not decompose. Token matching handles subset and reorder.
"""

import re
import unicodedata

# Characters NFKD does NOT decompose — transliterate to plain ASCII.
_SPECIAL = {
    "ø": "o", "Ø": "o",
    "đ": "d", "Đ": "d",
    "ł": "l", "Ł": "l",
    "ß": "ss",
    "æ": "ae", "Æ": "ae",
    "œ": "oe", "Œ": "oe",
    "ð": "d", "Ð": "d",
    "þ": "th", "Þ": "th",
    "ħ": "h", "Ħ": "h",
    "ı": "i", "İ": "i",
}


def normalize_name(name: str) -> str:
    """Lowercase, strip accents/special chars, collapse whitespace."""
    if not name:
        return ""
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c))  # strip accents
    name = name.lower()
    for special, plain in _SPECIAL.items():
        name = name.replace(special, plain)
    # hyphens / apostrophes become spaces (so "Solanke-Mitchell" → "solanke mitchell")
    name = name.replace("-", " ").replace("'", " ").replace("’", " ")
    name = re.sub(r"[^a-z\s]", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def name_match_confidence(a: str, b: str) -> float | None:
    """
    Return a match confidence (0-1) if two names refer to the same person,
    else None.

    Rules (in order, descending confidence):
      1. exact normalized match                                → 0.98
      2. ordered token-subset: shorter name's tokens all appear (in order) in
         the longer name, AND the first token (first name) matches.
         → "David Raya" == "David Raya Martín", but NOT "David Silva" == "Bernardo Silva".  → 0.85
      3. unordered token-set (same token count) for name-order differences.
         → "Hwang Hee-chan" == "Hee-Chan Hwang", "Ao Tanaka" == "Tanaka Ao".               → 0.80
      4. single-token nickname: exact token match in the other name.
         → "Rodri" in "Rodrigo Rodri Hernandez Cascante", not "Rodri" == "Rodrigo".        → 0.60
    """
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return None
    if na == nb:
        return 0.98

    ta, tb = na.split(), nb.split()

    # ordered token-subset (first name must match)
    shorter, longer = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if shorter[0] == longer[0]:
        it = iter(longer)
        if all(tok in it for tok in shorter):
            return 0.85

    # unordered token-set (name order differences, e.g. Korean/Japanese)
    if len(ta) == len(tb) and set(ta) == set(tb):
        return 0.80

    # single-token nickname (lowest confidence — most ambiguous)
    if len(ta) == 1 and ta[0] in tb:
        return 0.60
    if len(tb) == 1 and tb[0] in ta:
        return 0.60

    return None


def names_match(a: str, b: str) -> bool:
    """Return True if two player names refer to the same person (bool wrapper)."""
    return name_match_confidence(a, b) is not None
