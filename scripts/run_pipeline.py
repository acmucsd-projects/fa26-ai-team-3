"""Run the full pipeline on the benchmark's clinical notes and compare it with the single-LLM baseline.

    python scripts/run_pipeline.py                 # the 10 MTSamples notes, qwen
    python scripts/run_pipeline.py --limit 1       # quick smoke test on one note

Needs Ollama running. Writes:
  results/pipeline_runs.csv     one row per note: the output of every stage, verdicts, seconds
  results/pipeline_summary.csv  one row per (note, system/stage): numbers kept, grade level, words
Rerunning skips notes already done. Delete pipeline_runs.csv to start over.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clearmed import checks  # noqa: E402
from clearmed.eval_harness import readability_scores  # noqa: E402
from clearmed.pipeline import build_graph  # noqa: E402

RESULTS = ROOT / "results"
RUNS = RESULTS / "pipeline_runs.csv"
SUMMARY = RESULTS / "pipeline_summary.csv"
FIELDS = ["atoms", "definitions", "first_draft", "first_verdict", "draft", "verdict",
          "refine_passes", "refine_rejected", "readability_output", "readability_rejected", "final"]


def load_notes() -> list[tuple[str, str]]:
    sample = json.loads((RESULTS / "benchmark_sample.json").read_text())
    ids = [e["id"] for e in sample["examples"] if e["dataset"] == "MTSamples"]
    notes = pd.read_csv(ROOT / "data" / "mtsamples.csv", index_col=0)
    return [(i, notes.loc[int(i), "transcription"]) for i in ids]


def run(notes: list[tuple[str, str]]) -> pd.DataFrame:
    rows = pd.read_csv(RUNS, dtype={"id": str}).to_dict("records") if RUNS.exists() else []
    done = {r["id"] for r in rows}
    graph = build_graph()
    for n, (note_id, text) in enumerate(notes, 1):
        if note_id in done:
            continue
        start = time.time()
        state = graph.invoke({"source": text})
        seconds = round(time.time() - start, 1)
        rows.append({"id": note_id, "seconds": seconds, **{f: state.get(f, "") for f in FIELDS}})
        pd.DataFrame(rows).to_csv(RUNS, index=False)  # saved after every note
        print(f"{n}/{len(notes)} note {note_id}: {seconds} s, {state.get('refine_passes', 0)} refine passes", flush=True)
    return pd.DataFrame(rows).fillna("")


def summarize(notes: list[tuple[str, str]], runs: pd.DataFrame) -> pd.DataFrame:
    source = dict(notes)
    outputs = [(r.id, stage, getattr(r, column)) for r in runs.itertuples() if r.id in source
               for stage, column in [("1 simplifier", "first_draft"), ("2 after refiner", "draft"),
                                     ("3 final", "final")]]
    baseline = pd.read_csv(RESULTS / "benchmark_baseline.csv", dtype={"id": str})
    outputs += [(r.id, f"baseline {r.model}", r.output) for r in baseline.itertuples()
                if r.dataset == "MTSamples" and r.id in source]

    rows = []
    for note_id, system, output in outputs:
        total = len(checks.compare(source[note_id], "")[1])  # numbers and frequencies in the note
        missing = len(checks.compare(source[note_id], output)[1])
        scores = readability_scores(output)
        rows.append({"id": note_id, "system": system,
                     "numbers_kept": round(1 - missing / total, 3) if total else None,
                     "numbers_added": len(checks.compare(source[note_id], output)[0]),
                     "fk_grade": round(scores["flesch_kincaid_grade"], 2), "words": scores["word_count"]})
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the pipeline and compare with the baseline.")
    parser.add_argument("--limit", type=int, help="only the first N notes")
    args = parser.parse_args()

    notes = load_notes()[: args.limit]
    summary = summarize(notes, run(notes))
    summary.to_csv(SUMMARY, index=False)
    print("\nAverages over", summary.id.nunique(), "notes (automatic checks only, not a faithfulness score):")
    print(summary.drop(columns="id").groupby("system").mean().round(2).to_string())


if __name__ == "__main__":
    main()
