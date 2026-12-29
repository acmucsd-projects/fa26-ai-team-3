"""Refiner agent (owner: M4) — fix only what the Verifier flagged. No free rewriting.

Owner TODO: keep edits minimal and localized, design the bounded loop, confirm it converges
within 2 passes on the gold set.

How refine() works:
  1. Parse the Verifier's verdict (a JSON string, maybe wrapped in ```json fences) into a dict.
  2. If there is nothing to fix (faithful, or no claims/omissions listed), return the draft as is.
     No model call, so a faithful draft can never get changed by accident.
  3. Unsupported claims, one sentence at a time: blank the flagged phrase out ("___") and ask the
     model to fill the blank from the source facts (e.g. "twice a day" -> "daily"). The model only
     returns the missing words. Rebuild from the original sentence and verify again.
  4. Omissions: short draft (<= SHORT_DRAFT_WORDS) -> model works the fact into the draft;
     long draft -> model writes one plain sentence with the fact, added at the end.
  5. Clean each reply (drop <think> blocks, code fences, "Corrected draft:" labels, echoed prompt).
     Reject anything that fails the checks above or is much longer than what it replaces; the
     original text is kept and the Verifier <-> Refiner loop gets another try.
  6. changes(before, after) lists every word-level edit, to check nothing else got changed.
"""
from __future__ import annotations

import difflib
import json
import re

from ..models import DEFAULT_MODEL, call_model

SHORT_DRAFT_WORDS = 120  # above this, missing facts are added as a new sentence instead of worked in
BLANK = "___"

PROMPT = (
    "You fix a patient-friendly DRAFT. The VERDICT lists exactly what is wrong with it.\n"
    "Rules:\n"
    "1. BLANK: the ___ in DRAFT replaced wrong words. Fill each ___ with the correct words from "
    "SOURCE FACTS. If nothing fits, remove the ___ and fix the grammar around it.\n"
    "2. MISSING: add that fact in plain words inside the sentence it belongs with. "
    "If DRAFT is empty, write one short plain sentence that states the fact.\n"
    "3. Change nothing else. Keep every other word, and formatting like ** or *, exactly the same.\n"
    "Return only the corrected draft. No labels, notes, or explanations.\n\n"
    "Example:\n"
    "DRAFT: Take your water pill ___.\n"
    "VERDICT: BLANK: fill the ___\nMISSING: dose is 40 mg\nSOURCE FACTS: Furosemide 40 mg daily.\n"
    "Answer: Take your water pill, 40 mg, daily."
)

# A sentence = text up to . ! or ? followed by a space/end, or up to a line break.
# "2.29" and "mg/dL." mid-line don't split, because the period isn't followed by a space.
_SENTENCE = re.compile(r"[^\n]*?(?:[.!?]+[\"')\]*]*(?=\s|$)|(?=\n)|$)")


def parse_verdict(verdict) -> dict:
    """Turn the Verifier's output into a dict. Returns {} if it can't be read as JSON."""
    if isinstance(verdict, dict):
        return verdict
    text = re.sub(r"<think>.*?</think>", "", str(verdict), flags=re.DOTALL)
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return {}
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(v) for v in value if str(v).strip()]


def clean_output(text: str) -> str:
    """Strip the extras small models add around the answer."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    fence = re.fullmatch(r"```[a-zA-Z]*\n?(.*?)\n?```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    text = re.sub(r"^(corrected draft|corrected|draft|output|answer)\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    # Small models sometimes echo the prompt back ("VERDICT: ... SOURCE FACTS: <whole source>").
    # Keep only what comes before the first echoed label.
    text = re.split(r"\b(?:VERDICT|SOURCE FACTS|DRAFT)\s*:", text)[0].strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    return text


def changes(before: str, after: str) -> list[tuple[str, str, str]]:
    """Word-level edits from `before` to `after`, as (op, old, new). Empty list = unchanged."""
    a, b = before.split(), after.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op != "equal":
            out.append((op, " ".join(a[i1:i2]), " ".join(b[j1:j2])))
    return out


def _too_long(old: str, new: str) -> bool:
    """A real fix swaps or adds a few words. Much longer = the model rewrote or padded it."""
    return len(new.split()) > 2 * len(old.split()) + 15


def _with_source(text: str, atoms: str) -> str:
    return text + (f"\nSOURCE FACTS: {atoms}" if atoms else "")


_STOP = {"the", "and", "for", "with", "your", "you", "are", "was", "were", "this", "that", "from",
         "have", "has", "not", "but", "can", "may", "will", "which", "their", "they", "its", "into"}


def _words(text: str) -> set[str]:
    """Content words, for matching a sentence to the source facts it's about ("40" counts, "a" doesn't)."""
    return {w for w in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())
            if w not in _STOP and (len(w) >= 3 or any(ch.isdigit() for ch in w))}


def _relevant(atoms: str, sentence: str) -> str:
    """Only the source sentences that share a content word with `sentence`.

    Given every fact, a small model stuffs unrelated ones into the blank ("40 mg ___" ->
    "40 mg daily, with potassium 3.1 (low)"). If nothing overlaps, keep all the facts.
    """
    if not atoms:
        return atoms
    near = _words(sentence)
    facts = [m.group().strip() for m in _SENTENCE.finditer(atoms) if m.group().strip()]
    keep = [f for f in facts if _words(f) & near]
    return " ".join(keep) if keep else atoms


def _call(draft: str, verdict: str, model: str) -> str:
    return call_model(PROMPT, f"DRAFT:\n{draft}\n\nVERDICT:\n{verdict}", model=model)  # dont change, for free / local ollama models to avoid api keys


FILL_PROMPT = (
    "Fill in the blank (___) using SOURCE FACTS.\n"
    "Reply with ONLY the missing words. Include units (mg, weeks). "
    "Do not repeat words that are next to the blank. "
    "If nothing fits, reply NONE.\n\n"
    "Example:\n"
    "SENTENCE: Take ___ of your water pill twice a day.\n"
    "SOURCE FACTS: Furosemide 40 mg b.i.d.\n"
    "Answer: 40 mg"
)


MAX_FILL_WORDS = 12


def _locate_claim(claim: str, draft: str) -> str | None:
    """Return the exact phrase from `claim` that appears in `draft` (supports quoted labels like 'A4: ..., "29 patients"')."""
    if claim.lower() in draft.lower():
        return claim
    for quoted in re.findall(r'"([^"]+)"', claim):
        if quoted.strip() and quoted.lower() in draft.lower():
            return quoted
    return None


def _trim_boundary_overlap(fill: str, before: str, after: str) -> str:
    """Drop words at the start/end of `fill` that duplicate the adjacent words around the blank."""
    words = fill.split()
    before_words = before.split()
    after_words = after.split()
    for k in range(min(len(words), len(before_words)), 0, -1):
        if [w.lower() for w in words[:k]] == [w.lower() for w in before_words[-k:]]:
            words = words[k:]
            break
    for k in range(min(len(words), len(after_words)), 0, -1):
        if [w.lower() for w in words[-k:]] == [w.lower() for w in after_words[:k]]:
            words = words[:-k]
            break
    return " ".join(words)


# Check number and unit together. The verifier still checks which fact they belong to.
_QUANTITY = re.compile(
    r"(?<![\d.])([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(%|(?:mg|mcg|µg|g|kg|ml|l|units?|weeks?|days?|hours?)\b)?",
    re.I,
)


def _quantities(text: str) -> set[tuple[str, str]]:
    return {(number, unit.lower()) for number, unit in _QUANTITY.findall(text)}


def _fill_blank(masked: str, claim: str, atoms: str, model: str) -> str | None:
    """Ask the model for ONLY the words to put in `___`. An empty string deletes the phrase. None rejects the edit."""
    rel = _relevant(atoms, masked)
    if not rel.strip():
        return ""  # Remove the flagged text without guessing a replacement.
    user = f"SENTENCE: {masked}\nSOURCE FACTS: {rel}"
    reply = clean_output(call_model(FILL_PROMPT, user, model=model))
    if not reply or BLANK in reply:
        return None
    fill = reply.strip().strip("*").strip()
    if fill.upper().rstrip(".") == "NONE":
        return ""
    before, _, after = masked.partition(BLANK)
    fill = _trim_boundary_overlap(fill, before, after)
    if len(fill.split()) > MAX_FILL_WORDS or re.search(r"[.!?]\s+\S", fill):
        return None
    if not fill or claim.lower() in fill.lower():
        return None
    # Include adjacent units or numbers when the blank covers only part of a dose.
    added = _quantities(before + fill + after) - _quantities(masked)
    if not added.issubset(_quantities(rel)):
        return None
    return fill


def _only_additions(before: str, after: str) -> bool:
    """True if `after` only adds words to `before` (small 1-3 word swaps like "pill" -> "pill," allowed)."""
    return all(op == "insert" or (op == "replace" and len(old.split()) <= 3) for op, old, _ in changes(before, after))


def _fix_claims(draft: str, claims: list[str], atoms: str, model: str) -> str:
    """Blank out each flagged phrase, sentence by sentence, and fill only the blank."""
    spans = [(m.start(), m.end()) for m in _SENTENCE.finditer(draft) if m.group().strip()]
    edits = []
    for claim in claims:
        pattern = r"(?<!\w)" + re.escape(claim) + r"(?!\w)"
        for match in re.finditer(pattern, draft, re.IGNORECASE):
            left, right = match.span()
            if any(left < end and right > start for start, end, _ in edits):
                continue
            for start, end in spans:
                if start <= left and right <= end:
                    masked = draft[start:left] + BLANK + draft[right:end]
                    fill = _fill_blank(masked.strip(), claim, atoms, model)
                    if fill is not None:
                        if not fill:
                            if draft[right:right+1] == " ":
                                right += 1
                            elif left and draft[left-1] == " ":
                                left -= 1
                        edits.append((left, right, fill))
                    break
    for start, end, new in sorted(edits, reverse=True):  # back to front so offsets stay valid
        draft = draft[:start] + new + draft[end:]
    return draft


def refine(draft: str, verdict, model: str = DEFAULT_MODEL, *, atoms: str = "") -> str:
    """Return a corrected draft addressing the issues in `verdict`.

    `atoms` (optional) = the source facts. Without them, remove the flagged phrase.
    """
    v = parse_verdict(verdict)
    unsupported = _as_list(v.get("unsupported_claims")) + _as_list(v.get("number_defects"))
    omissions = _as_list(v.get("omissions")) + _as_list(v.get("critical_omissions"))

    if v and not unsupported and not omissions:
        return draft  # nothing flagged -> nothing to fix

    if not v:
        fixed = clean_output(_call(draft, _with_source(str(verdict), atoms), model))
        return draft if not fixed or _too_long(draft, fixed) else fixed

    out = draft
    if unsupported:
        located = []
        for claim in unsupported:
            hit = _locate_claim(claim, draft)
            if hit:
                located.append(hit)
            else:
                omissions.append(f'the draft wrongly says "{claim}"; state the correct fact')
        out = _fix_claims(out, located, atoms, model)

    if omissions:
        issues = _with_source("\n".join(f"MISSING: {o}" for o in omissions), atoms)
        if len(out.split()) <= SHORT_DRAFT_WORDS:
            fixed = clean_output(_call(out, issues, model))
            if fixed and not _too_long(out, fixed) and _only_additions(out, fixed):
                out = fixed
        else:
            added = clean_output(_call("", issues, model))
            if added and len(added.split()) <= 25 * len(omissions):
                out = out.rstrip() + "\n\n" + added
    return out
