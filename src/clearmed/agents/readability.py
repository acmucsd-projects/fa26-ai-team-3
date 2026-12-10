"""Readability agent (owner: M5) — final pass to hit the target grade level and tone.

Owner TODO: hit Flesch-Kincaid <= 8 on >= 80% of outputs without dropping or adding any fact;
optional personalization (adjustable target level / tone).

Prompt versions (tested on M4's 20 PLABA baseline outputs, see notes/M5-readability-log.md):
  v1  starter prompt. Safest on facts, but leaves markdown and long text.         <- DEFAULT
  v2  rules from v1's failures. Easier + clean format, but summarizes and drops facts.
  v3  v2 minus the length rule. Right length; keeps facts on short drafts, not long ones.
v1 stays the default until a version beats it on BOTH readability and facts.
"""
from __future__ import annotations

import time
from typing import TypedDict

from ..eval_harness import TARGET_GRADE, numbers_kept, readability_scores
from ..models import DEFAULT_MODEL, call_model

PROMPTS: dict[str, str] = {
    "v1": (
        "Polish the DRAFT to a Flesch-Kincaid grade level of 8 or below while preserving every fact. "
        "Do not introduce new clinical content. Keep a calm, plain, reassuring tone."
    ),
    "v2": (
        "You rewrite health text so a patient with an 8th-grade reading level can understand it.\n"
        "Rules:\n"
        "1. Keep EVERY fact. Copy all numbers, doses, frequencies, dates and drug names exactly.\n"
        "2. Do NOT add anything that is not in the DRAFT: no new advice, causes, reassurance or examples.\n"
        "3. Use short sentences (15 words or fewer), one idea per sentence.\n"
        "4. Use everyday words. If a medical term must stay, keep it and add a short plain meaning in parentheses once.\n"
        "5. Plain text only: no greeting, no headings, no bold, no bullet points, no questions to the reader.\n"
        "6. Do not make it longer than the DRAFT.\n"
        "Return only the rewritten text."
    ),
    "v3": (
        "You rewrite health text so a patient with an 8th-grade reading level can understand it.\n"
        "Rules:\n"
        "1. Keep EVERY fact and EVERY sentence's meaning. Do not summarize or skip details.\n"
        "2. Copy all numbers, percentages, doses, frequencies, dates, years and drug names exactly.\n"
        "3. Do NOT add anything that is not in the DRAFT: no new advice, causes, reassurance or examples.\n"
        "4. Use short sentences (15 words or fewer). Split long sentences instead of cutting content.\n"
        "5. Use everyday words. If a medical term must stay, keep it and add a short plain meaning in parentheses once.\n"
        "6. Plain text only: no greeting, no headings, no bold, no bullet points, no questions to the reader.\n"
        "7. The result may be about as long as the DRAFT. That is fine.\n"
        "Return only the rewritten text."
    ),
}
DEFAULT_VERSION = "v1"

# Added to any version's prompt when the pipeline passes glossary definitions (M2 retrieval).
GLOSSARY_RULE = (
    "\nA GLOSSARY of plain meanings is given after the DRAFT. When a GLOSSARY term (or one of its "
    "aliases) appears in the DRAFT, keep the term and add its plain meaning in parentheses the first "
    "time it appears, using the GLOSSARY wording in everyday words. Use only these meanings for these "
    "terms. Do not add GLOSSARY terms that are not in the DRAFT."
)
PROMPT = PROMPTS[DEFAULT_VERSION]  # kept for anything that imported PROMPT before


class PolishResult(TypedDict):
    """One structured record per polish() call, so every run is logged the same way."""
    version: str
    model: str
    prompt: str
    skipped: bool          # True = draft already met the target, returned unchanged
    seconds: float
    draft: str
    output: str
    before: dict           # readability_scores(draft)
    after: dict            # readability_scores(output)
    numbers_kept: float | None
    used_definitions: bool  # True = glossary definitions were given to the model


def build_messages(draft: str, version: str = DEFAULT_VERSION, definitions: str = "") -> tuple[str, str]:
    """(system prompt, user message). With definitions, adds GLOSSARY_RULE + a GLOSSARY block."""
    system = PROMPTS[version]
    user = f"DRAFT:\n{draft}"
    if definitions.strip():
        system += GLOSSARY_RULE
        user += f"\n\nGLOSSARY:\n{definitions.strip()}"
    return system, user


def polish(draft: str, model: str = DEFAULT_MODEL, version: str = DEFAULT_VERSION,
           definitions: str = "") -> str:
    """Return the final, grade-level-targeted version of `draft` (what the pipeline calls).

    definitions: the glossary entries M2's retrieval found for this note ("term (aliases): meaning",
    one per line). Passing them makes Readability explain terms the same way the Simplifier did.
    """
    system, user = build_messages(draft, version, definitions)
    return call_model(system, user, model=model)  # dont change, for free / local ollama models to avoid api keys


def polish_structured(draft: str, model: str = DEFAULT_MODEL, version: str = DEFAULT_VERSION,
                      skip_if_readable: bool = False, definitions: str = "") -> PolishResult:
    """polish() plus a structured log: prompt version, before/after scores, numbers kept, time.

    skip_if_readable=True measures first and leaves drafts already at FK <= 8 untouched
    (every rewrite is a chance to lose a fact).
    """
    before = readability_scores(draft)
    start = time.time()
    if skip_if_readable and before["flesch_kincaid_grade"] <= TARGET_GRADE:
        output, skipped = draft, True
    else:
        output, skipped = polish(draft, model=model, version=version, definitions=definitions), False
    return PolishResult(
        version=version, model=model, prompt=build_messages(draft, version, definitions)[0], skipped=skipped,
        seconds=round(time.time() - start, 2), draft=draft, output=output,
        before=before, after=readability_scores(output), numbers_kept=numbers_kept(draft, output),
        used_definitions=bool(definitions.strip()),
    )
