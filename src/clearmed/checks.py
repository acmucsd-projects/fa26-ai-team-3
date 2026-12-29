"""Checks done in plain code, no model: do the numbers and dose frequencies match?

The pipeline uses these two ways:
  - next to the Verifier: compare each draft against the original note
  - after Readability: keep the previous draft if the rewrite changed a number or added a section
"""
from __future__ import annotations

import json
import re

from .agents.refiner import parse_verdict

_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
          "eleven", "twelve"]

# A number, plus the unit right after it if there is one ("40 mg"), so the Refiner gets exact words.
_NUMBER = re.compile(r"\d+(?:\.\d+)?(?:\s?(?:mg/dL|mg|mcg|mL|g|kg|cc|mm|cm|%|units?|days?|weeks?|months?|years?|hours?)(?![A-Za-z]))?")

# Most frequent first: "twice daily" has to match before "daily".
_FREQUENCIES = [
    ("4 times a day", r"\bq\.?i\.?d\b\.?|\b(?:four|4) times (?:a|per|each) day\b|\b(?:four|4) times daily\b"),
    ("3 times a day", r"\bt\.?i\.?d\b\.?|\b(?:three|3) times (?:a|per|each) day\b|\b(?:three|3) times daily\b"),
    ("2 times a day", r"\bb\.?i\.?d\b\.?|\btwice (?:a day|daily|per day|each day)\b|\b(?:two|2) times (?:a day|daily|per day|each day)\b"),
    ("once a day", r"\bq\.?d\b\.?|\bonce (?:a day|daily|per day|each day)\b|\b(?:every|each) day\b|\bdaily\b"),
]


def _clean(text: str) -> str:
    """Drop list numbering ('1. ', 'Step 2') and thousands commas, which aren't clinical numbers."""
    text = re.sub(r"(?m)(^|[:,;])(\s*[*-]?\s*)\**\d{1,2}[.)]\**\s+(?=\**[A-Za-z])", r"\1\2", str(text))
    text = re.sub(r"(?i)\b(step|option|part|tip|point)\s+\d+", r"\1", text)
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)


def _value(number: str) -> float:
    return float(re.match(r"\d+(?:\.\d+)?", number).group())


def _values(text: str) -> set[float]:
    """Every number in the text, including small ones written as words."""
    found = {_value(n) for n in re.findall(r"\d+(?:\.\d+)?", _clean(text))}
    low = text.lower()
    found |= {float(i) for i, word in enumerate(_WORDS) if re.search(rf"\b{word}\b", low)}
    return found


def _frequencies(text: str) -> dict[str, str]:
    """{meaning: exact words used} for each dose frequency in the text."""
    found = {}
    for meaning, pattern in _FREQUENCIES:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            found[meaning] = match.group()
            text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    return found


def compare(source: str, rewrite: str) -> tuple[list[str], list[str]]:
    """(wrong words in the rewrite, things from the source that are missing)."""
    source_values, rewrite_values = _values(source), _values(rewrite)
    source_freq, rewrite_freq = _frequencies(source), _frequencies(rewrite)

    added = [n for n in _NUMBER.findall(_clean(rewrite)) if _value(n) not in source_values]
    added += [words for meaning, words in rewrite_freq.items() if meaning not in source_freq]
    missing = [f"the source says {n}" for n in _NUMBER.findall(_clean(source))
               if _value(n) not in rewrite_values]
    missing += [f"the source says {meaning}" for meaning in source_freq if meaning not in rewrite_freq]
    return list(dict.fromkeys(added)), list(dict.fromkeys(missing))


def add_to_verdict(verdict: str, source: str, draft: str) -> str:
    """The Verifier's verdict plus whatever the code check found, as one JSON string.

    Wrong numbers go to the Refiner. Missing numbers are only recorded under "code_check": given to
    the Refiner as omissions, it wrote "the source says 08" into the patient text.
    """
    added, missing = compare(source, draft)
    parsed = parse_verdict(verdict)
    if not parsed and not added and not missing:
        return verdict  # unreadable and nothing to add: leave it for the Refiner to see
    claims = list(parsed.get("unsupported_claims") or [])
    omissions = list(parsed.get("omissions") or [])
    claims += [a for a in added if a not in claims]
    faithful = parsed.get("faithful", bool(parsed) and not claims and not omissions)
    return json.dumps({**parsed, "faithful": bool(faithful) and not added,
                       "unsupported_claims": claims, "omissions": omissions,
                       "code_check": {"added": added, "missing": missing}})


_LEAK = r"(?im)^\s*(MISSING|BLANK|VERDICT|Answer)\s*:|the source says|the draft wrongly says|state the correct fact|___"


def refine_problem(source: str, before: str, after: str) -> str:
    """Why a Refiner edit should be thrown away, or "" if it is fine to keep."""
    if re.search(_LEAK, after) and not re.search(_LEAK, before):
        return "prompt text leaked into the draft"
    new = set(compare(source, after)[0]) - set(compare(source, before)[0])
    return f"added: {', '.join(sorted(new))}" if new else ""


def rewrite_problem(before: str, after: str) -> str:
    """Why a final rewrite should be thrown away, or "" if it is fine to keep."""
    added, missing = compare(before, after)
    if added:
        return f"added: {', '.join(added)}"
    if missing:
        return f"dropped: {', '.join(missing)}"
    section = r"(?im)^[\s#*_-]*(glossary|definitions|key terms)\b"
    if re.search(section, after) and not re.search(section, before):
        return "added a glossary section"
    if len(after.split()) > 1.6 * len(before.split()) + 20:
        return "much longer than the draft"
    return ""
