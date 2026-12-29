"""M5 (Laura): does giving Readability the glossary definitions help it explain medical terms?

The pipeline now passes M2's retrieved definitions to polish() (pipeline.py, _readability).
This checks the effect on M4's baseline outputs, without needing ChromaDB: for each output we
look up the glossary entries it actually contains (glossary_jargon) and format them the same way
M2's retrieval does (clearmed.glossary.format_glossary_document).

Only outputs that contain at least one glossary term are used (others have nothing to explain).
Each is polished twice with the same prompt version: without and with definitions.

Run from the repo root, with Ollama open:   python week5/m5_definitions_check.py
Quick test on 2 outputs:                     python week5/m5_definitions_check.py 2
Output: results/m5_definitions_check.csv + a summary table. Does NOT use the gold set.
"""
import sys
import time

import pandas as pd

from clearmed.agents.readability import polish
from clearmed.eval_harness import glossary_jargon, load_glossary, numbers_kept, readability_scores
from clearmed.glossary import format_glossary_document
from clearmed.models import DEFAULT_MODEL

VERSION = "v1"  # the current default; change to "v3" to test the newer prompt
glossary = load_glossary()
by_term = {e["term"]: e for e in glossary}

baseline = pd.read_csv("results/baseline_log.csv", dtype={"id": str})
baseline["terms"] = [glossary_jargon(t, glossary)["terms"] for t in baseline.output]
todo = baseline[baseline.terms.map(len) > 0]
if len(sys.argv) > 1:
    todo = todo.head(int(sys.argv[1]))
print(f"{len(todo)} of {len(baseline)} baseline outputs contain glossary terms; model {DEFAULT_MODEL}, prompt {VERSION}\n")

rows = []
for i, r in todo.iterrows():
    definitions = "\n".join(format_glossary_document(by_term[t]) for t in r.terms)
    for label, defs in [("no_definitions", ""), ("with_definitions", definitions)]:
        start = time.time()
        out = polish(r.output, version=VERSION, definitions=defs)
        g = glossary_jargon(out, glossary)
        s = readability_scores(out)
        rows.append({"row": i, "id": r.id, "baseline_model": r.model, "condition": label,
                     "terms_in_draft": len(r.terms), "terms_kept": g["glossary_terms"],
                     "terms_explained": g["glossary_terms_explained"],
                     "fk": s["flesch_kincaid_grade"], "words": s["word_count"],
                     "numbers_kept": numbers_kept(r.output, out),
                     "seconds": round(time.time() - start, 1), "output": out})
        print(f"{i:>2} {r.id:>9} {label:17s} terms explained {g['glossary_terms_explained']}/{len(r.terms)}  FK {s['flesch_kincaid_grade']:.1f}")
    pd.DataFrame(rows).to_csv("results/m5_definitions_check.csv", index=False)  # saved after every output

df = pd.DataFrame(rows)
summary = df.groupby("condition").agg(
    outputs=("row", "count"), terms_in_draft=("terms_in_draft", "sum"), terms_kept=("terms_kept", "sum"),
    terms_explained=("terms_explained", "sum"), mean_fk=("fk", "mean"), mean_words=("words", "mean"),
    numbers_kept=("numbers_kept", "mean"), seconds=("seconds", "mean")).round(2)
summary["share_explained"] = (summary.terms_explained / summary.terms_in_draft).round(2)
print("\n" + summary.to_string())
