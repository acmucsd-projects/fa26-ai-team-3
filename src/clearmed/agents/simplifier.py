"""Simplifier agent (owner: M2) — rewrite the source in plain language, grounded by RAG.

Owner TODO: wire `retrieval.retrieve()` into the prompt, measure retrieval hit quality,
tune against the PLABA professional<->plain gold pairs.
"""
from __future__ import annotations

from ..models import DEFAULT_MODEL, call_model


PROMPT = (
    "Rewrite the SOURCE in plain, everyday language "
    "at about an 8th-grade reading level. "

    "Speak directly to the reader using 'you' and 'your' "
    "when describing facts about that person. "
    "Do not call the reader 'the patient' or assume gender. "
    "Avoid pronouns like 'he' or 'she'. "

    "Use short, clear sentences and explain difficult "
    "medical terms using the provided DEFINITIONS. "

    "Use only the medical facts supported by SOURCE and ATOMS. "
    "Preserve numbers, dates, doses, negative findings, "
    "and uncertainty. Do not invent new information. "

    "If SOURCE describes research participants rather than "
    "the reader, preserve that distinction instead of "
    "claiming those findings happened to 'you'. "

    "Do not interpret lab values as high, low, abnormal, "
    "or concerning unless the SOURCE explicitly says so. "

    "Do not add reassurance, assumptions, predictions, "
    "treatment recommendations, or explanations that "
    "are not supported by the SOURCE and ATOMS. "

    "Preserve uncertainty and timing. For example, "
    "do not change a planned test into a guaranteed test. "

    "Keep the explanation concise and avoid repeating "
    "medical terms unnecessarily. "

    "Return only the simplified explanation."
)

def simplify(source: str, atoms: str, definitions: str = "", model: str = DEFAULT_MODEL) -> str:
    """Return a patient-friendly draft of `source` constrained to `atoms`."""
    user = f"SOURCE:\n{source}\n\nATOMS:\n{atoms}\n\nDEFINITIONS:\n{definitions or '(none yet)'}"
    return call_model(PROMPT, user, model=model)  # dont change, for free / local ollama models to avoid api keys