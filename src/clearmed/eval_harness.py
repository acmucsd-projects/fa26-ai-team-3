"""
ClearMed — starter evaluation harness.

Build this out in Week 1-2, BEFORE the agents. You can't improve what you can't measure.
Run: python -m clearmed.eval_harness  (runs small demos; does NOT load the gold set)

Provides:
  - strip_markdown(text): clean LLM markdown so sentence counts are right (M5)
  - readability_scores(text): Flesch-Kincaid grade, SMOG, jargon density, length
  - meets_readability_target(text): the <= 8th-grade success criterion
  - readability_report(texts): readability-only table + summary for a batch of outputs (M5)
  - load_glossary() / glossary_jargon(text): medical-term jargon from the M2 glossary (M5)
  - numbers_kept(source, output): rough fact check, share of real numbers that survive (M5)
  - load_medaesqa(path): loads the gold eval set
  - verifier_agreement(human, verifier): accuracy + Cohen's kappa for Verifier calibration

This is model-agnostic — it scores text, whatever produced it. Extend, don't treat as final.
Each agent owner plugs their agent's outputs into this harness.
"""
from __future__ import annotations
import json
import re
from pathlib import Path

import textstat
from sklearn.metrics import cohen_kappa_score, accuracy_score

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "medaesqa_v1.json"
GLOSSARY = ROOT / "data" / "m2" / "m2-glossary.json"

TARGET_GRADE = 8.0  # success criterion: >= 80% of outputs at FK <= 8


# ── Text cleaning (M5) ────────────────────────────────────────────────────────

def strip_markdown(text: str) -> str:
    """Remove markdown and end every line with a period before scoring.

    LLM outputs use **bold**, # headings and bullet lines with no period. textstat only ends a
    sentence at . ! ?, so a bullet list counts as ONE giant sentence and inflates the grade.
    """
    text = re.sub(r"[*#>`_]+", "", str(text))
    lines = [line.strip(" -•\t") for line in text.splitlines() if line.strip()]
    return " ".join(line if re.search(r"[.!?:]$", line) else line + "." for line in lines)


# ── Readability ───────────────────────────────────────────────────────────────

def readability_scores(text: str, clean_markdown: bool = True) -> dict:
    """Core readability metrics. Jargon density ~ fraction of 'difficult' (non-familiar) words.

    difficult_words() uses the Dale-Chall familiar-word list as a proxy for jargon. It mostly flags
    everyday words (doctors, treatment, okay), so also report glossary_jargon() for real medical terms.
    clean_markdown=True strips markdown first (no effect on plain prose like PLABA abstracts).
    """
    if clean_markdown:
        text = strip_markdown(text)
    words = max(textstat.lexicon_count(text, removepunct=True), 1)
    return {
        "flesch_kincaid_grade": textstat.flesch_kincaid_grade(text),
        "smog_index": textstat.smog_index(text),
        "jargon_density": textstat.difficult_words(text) / words,
        "word_count": words,
    }


def meets_readability_target(text: str, max_grade: float = TARGET_GRADE, clean_markdown: bool = True) -> bool:
    """Success criterion: <= 8th-grade reading level (Flesch-Kincaid)."""
    if clean_markdown:
        text = strip_markdown(text)
    return textstat.flesch_kincaid_grade(text) <= max_grade


def readability_report(texts: list[str], labels: list[str] | None = None, max_grade: float = TARGET_GRADE):
    """Readability ONLY (no faithfulness) for a batch of outputs.

    Returns (per_output DataFrame, summary dict). Summary: n, mean FK, mean SMOG, mean words,
    and pass_rate = share of outputs at FK <= max_grade (the success criterion wants >= 0.80).
    """
    import pandas as pd

    rows = []
    for i, text in enumerate(texts):
        row = {"label": labels[i] if labels else i, **readability_scores(text)}
        row["meets_target"] = row["flesch_kincaid_grade"] <= max_grade
        rows.append(row)
    df = pd.DataFrame(rows)
    summary = {
        "n": len(df),
        "mean_fk": round(float(df.flesch_kincaid_grade.mean()), 2),
        "mean_smog": round(float(df.smog_index.mean()), 2),
        "mean_words": round(float(df.word_count.mean()), 1),
        "pass_rate": round(float(df.meets_target.mean()), 2),
        "meets_success_criterion": bool(df.meets_target.mean() >= 0.80),
    }
    return df, summary


# ── Medical jargon from the M2 glossary (M5) ──────────────────────────────────

def load_glossary(path: Path = GLOSSARY) -> list[dict]:
    """M2's glossary: list of {"term", "aliases", "definition", "review_status"} (50 PLABA terms)."""
    with open(path) as f:
        return json.load(f)


def glossary_jargon(text: str, glossary: list[dict] | None = None) -> dict:
    """Which glossary (medical) terms appear in the text, and are they explained?

    Matches each entry's term AND its aliases (M2 schema: term, aliases, definition), e.g.
    "Stress urinary incontinence" or "SUI". A term counts as explained if it is followed by a
    parenthesis, e.g. "hyperkalemia (high potassium)". Rough, but a real medical-term check,
    unlike Dale-Chall's difficult_words().
    """
    glossary = glossary if glossary is not None else load_glossary()
    low = str(text).lower()
    words = max(textstat.lexicon_count(strip_markdown(text), removepunct=True), 1)
    found, explained = [], []
    for entry in glossary:
        names = [entry["term"], *entry.get("aliases", [])]
        names = [re.sub(r"\s*\(.*?\)", "", n).strip().lower() for n in names]  # "SUI (…)" -> "sui"
        hits = [n for n in names if n and re.search(rf"\b{re.escape(n)}\b", low)]
        if not hits:
            continue
        found.append(entry["term"])
        if any(re.search(rf"\b{re.escape(n)}\b\s*\(", low) for n in hits):
            explained.append(entry["term"])
    return {
        "glossary_terms": len(found),
        "glossary_terms_explained": len(explained),
        "glossary_terms_per_100_words": round(100 * len(found) / words, 2),
        "terms": found,
    }


# ── Rough fact check (M5) ─────────────────────────────────────────────────────

def real_numbers(text: str) -> set[str]:
    """Numbers in the text, ignoring list numbering ('1.' at a line start, 'Step 2')."""
    text = re.sub(r"(?m)^\s*[*-]?\s*\**\d+[.)]\s", " ", str(text))
    text = re.sub(r"(?i)\b(step|option|part|tip|point)\s+\d+", " ", text)
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def numbers_kept(source: str, output: str) -> float | None:
    """Share of the source's real numbers that also appear in the output (None if it has none).

    A quick proxy for 'did we drop a dose / date / percentage'. Not a faithfulness check:
    the Verifier (M3) does that against the atoms.
    """
    nums = real_numbers(source)
    if not nums:
        return None
    return len(nums & real_numbers(output)) / len(nums)


# ── Gold set + Verifier calibration ───────────────────────────────────────────

def load_medaesqa(path: Path = DATA) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Download medaesqa_v1.json from https://osf.io/ydbzq "
            f"into the data/ folder (see data/README.md)."
        )
    with open(path) as f:
        return json.load(f)


def verifier_agreement(human_labels: list[int], verifier_labels: list[int]) -> dict:
    """Calibrate the Verifier against human faithfulness labels.

    Targets from the success criteria: accuracy >= 0.80, Cohen's kappa >= 0.6.
    Pass 0/1 (or categorical) labels of equal length.
    """
    return {
        "accuracy": accuracy_score(human_labels, verifier_labels),
        "cohen_kappa": cohen_kappa_score(human_labels, verifier_labels),
        "n": len(human_labels),
    }


if __name__ == "__main__":
    demo = ("Your discharge summary says you were prescribed a beta-blocker to manage "
            "hypertension and should follow up with cardiology in two weeks.")
    print("Readability demo:", readability_scores(demo))
    print("Meets <=8th grade:", meets_readability_target(demo))

    bullets = "**What to do:**\n* Take your medicine every morning\n* Drink lots of water"
    print("Markdown demo (cleaned vs raw FK):",
          readability_scores(bullets)["flesch_kincaid_grade"],
          readability_scores(bullets, clean_markdown=False)["flesch_kincaid_grade"])

    # Tiny agreement demo (replace with real Verifier vs. human labels):
    print("Agreement demo:", verifier_agreement([1, 1, 0, 1, 0], [1, 0, 0, 1, 0]))
