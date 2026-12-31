"""Fresh, synthetic smoke tests for ClearMed's M2 Simplifier + retrieval.

Run from the root of the ClearMed repository, with the environment activated
and Ollama running:

    python scripts/test_m2_fresh_samples_v2.py --limit 2
    python scripts/test_m2_fresh_samples_v2.py

This calls the actual M2 pipeline node (_simplify), not the entire 5-agent
pipeline. Review generated explanations manually for medical faithfulness.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from clearmed.pipeline import _simplify

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# These 10 original synthetic examples are not the old 20-query retrieval benchmark
# or the earlier five-sample smoke-test set. Keep them fixed when comparing prompts.
SAMPLES = [
    {
        "id": "new-01",
        "type": "lab result + timeline",
        "source": "A blood test showed hyperkalemia and a creatinine level of 1.6 mg/dL. A repeat blood test was planned in 3 days.",
        "atoms": "Hyperkalemia found; creatinine 1.6 mg/dL; repeat blood test planned in 3 days.",
        "person_specific": True,
    },
    {
        "id": "new-02",
        "type": "imaging + negative finding",
        "source": "The MRI showed a meniscus tear in the left knee. No fracture was found. Surgery has not been scheduled.",
        "atoms": "MRI showed a left-knee meniscus tear; no fracture; surgery not scheduled.",
        "person_specific": True,
    },
    {
        "id": "new-03",
        "type": "symptoms + uncertainty",
        "source": "The person's urine leakage during coughing and sneezing is consistent with stress urinary incontinence. No fever was reported.",
        "atoms": "Urine leakage with coughing and sneezing consistent with stress urinary incontinence; no fever reported.",
        "person_specific": True,
    },
    {
        "id": "new-04",
        "type": "suspected diagnosis + pending test",
        "source": "Thyroiditis was suspected but not confirmed. The TSH test result was still pending.",
        "atoms": "Thyroiditis suspected, not confirmed; TSH result pending.",
        "person_specific": True,
    },
    {
        "id": "new-05",
        "type": "numeric lab value + no diagnosis",
        "source": "The fasting plasma glucose measurement was 112 mg/dL. A follow-up visit was requested in 2 weeks. No diagnosis was made.",
        "atoms": "Fasting plasma glucose 112 mg/dL; follow-up in 2 weeks; no diagnosis made.",
        "person_specific": True,
    },
    {
        "id": "new-06",
        "type": "medication + frequency",
        "source": "After starting a new medicine, the person reported dizziness twice daily for 4 days. The medicine dose was not changed.",
        "atoms": "Dizziness twice daily for 4 days after new medicine; dose unchanged.",
        "person_specific": True,
    },
    {
        "id": "new-07",
        "type": "ECG + negative symptoms",
        "source": "An electrocardiogram showed an arrhythmia. No chest pain was reported.",
        "atoms": "Electrocardiogram showed arrhythmia; no chest pain reported.",
        "person_specific": True,
    },
    {
        "id": "new-08",
        "type": "study population -- not about reader",
        "source": "In a study of 150 adults with hyperthyroidism, participants reported less fatigue on average after the intervention. These findings do not establish a diagnosis in any reader.",
        "atoms": "A study of 150 adults with hyperthyroidism found average reduction in fatigue after an intervention; no individual diagnosis is established.",
        "person_specific": False,
    },
    {
        "id": "new-09",
        "type": "cyst size + absence of infection",
        "source": "Imaging found a popliteal cyst measuring 2.8 cm behind the right knee. No infection was identified.",
        "atoms": "2.8 cm popliteal cyst behind right knee; no infection.",
        "person_specific": True,
    },
    {
        "id": "new-10",
        "type": "confirmed condition + treatment not given",
        "source": "The person was diagnosed with Graves' disease. Treatment options were discussed, but no medication was prescribed at this visit.",
        "atoms": "Graves' disease diagnosed; treatments discussed; no medication prescribed at visit.",
        "person_specific": True,
    },
]


def check_flags(sample: dict, draft: str) -> dict:
    """Simple screening flags, NOT proof of medical correctness."""
    original_numbers = re.findall(r"\b\d+(?:\.\d+)?\b", sample["source"])
    absent_numbers = [n for n in original_numbers if not re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", draft)]
    return {
        "says_patient": bool(re.search(r"\bpatient\b", draft, re.IGNORECASE)),
        "gendered_pronouns": bool(re.search(r"\b(?:he|him|his|she|her|hers)\b", draft, re.IGNORECASE)),
        "uses_you_or_your": bool(re.search(r"\b(?:you|your|yours)\b", draft, re.IGNORECASE)),
        "possibly_missing_numbers": absent_numbers,
        "research_case": not sample["person_specific"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run new synthetic ClearMed M2 smoke tests.")
    parser.add_argument("--limit", type=int, default=len(SAMPLES), help="Number of examples to run (default: all 10)")
    args = parser.parse_args()
    if not 1 <= args.limit <= len(SAMPLES):
        parser.error(f"--limit must be between 1 and {len(SAMPLES)}")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    output_dir = PROJECT_ROOT / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"m2_fresh_samples_{timestamp}.jsonl"

    print("Testing the real M2 node (_simplify), including its glossary retrieval.")
    print("These are synthetic smoke-test examples, not held-out clinical gold labels.")
    with output_path.open("w", encoding="utf-8") as log:
        for sample in SAMPLES[: args.limit]:
            print(f"\n{'=' * 65}\n{sample['id']} | {sample['type']}")
            try:
                result = _simplify({"source": sample["source"], "atoms": sample["atoms"]})
                draft = result["draft"]
                definitions = result.get("definitions", "")
                flags = check_flags(sample, draft)
                print(f"SOURCE: {sample['source']}")
                print(f"\nGLOSSARY FOUND:\n{definitions or '(none)'}")
                print(f"\nSIMPLIFIER OUTPUT:\n{draft}")
                print(f"\nAUTOMATIC FLAGS: {json.dumps(flags, ensure_ascii=False)}")
                record = {
                    "sample": sample,
                    "retrieved_definitions": definitions,
                    "output": draft,
                    "flags": flags,
                    "review": {
                        "plain_language": None,
                        "direct_address_when_appropriate": None,
                        "preserves_all_facts": None,
                        "preserves_negation_and_uncertainty": None,
                        "adds_no_unsupported_facts": None,
                        "notes": "",
                    },
                }
            except Exception as exc:
                print(f"ERROR: {type(exc).__name__}: {exc}")
                record = {"sample": sample, "error": f"{type(exc).__name__}: {exc}"}
            log.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"\nSaved run log to: {output_path}")
    print("Review the explanations manually; flags are only a first-pass screen.")


if __name__ == "__main__":
    main()
