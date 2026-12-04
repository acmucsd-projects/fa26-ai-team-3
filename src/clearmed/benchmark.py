"""Benchmark (owner: M4): run the single-LLM baseline on a fixed, seeded sample, on every model.

    python -m clearmed.benchmark                         # 25 PLABA + 10 MTSamples, seed 42, qwen + gemma
    python -m clearmed.benchmark --plaba 30 --seed 7     # different size or seed

Same seed = same examples every time, on every laptop, so everyone's results line up.

Writes:
  results/benchmark_sample.json   which examples were picked (IDs only)
  results/benchmark_baseline.csv  one row per (example, model): dataset, id, title, model, seconds, words, output

PLABA is research-use only: we save IDs and model outputs, never abstract or reference text.
Needs data/plaba/data.json and data/mtsamples.csv locally (see data/README.md).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import time
from pathlib import Path

import pandas as pd

from .models import call_model

ROOT = Path(__file__).resolve().parents[2]
PLABA = ROOT / "data" / "plaba" / "data.json"
MTSAMPLES = ROOT / "data" / "mtsamples.csv"
SAMPLE_OUT = ROOT / "results" / "benchmark_sample.json"
RESULTS_OUT = ROOT / "results" / "benchmark_baseline.csv"

MODELS = ["ollama/qwen3.5:2b", "ollama/gemma2:2b"]
PLABA_WORDS = (100, 250)      # same filter as the pilot (notebooks/04a_single_llm_baseline.ipynb)
MTSAMPLES_WORDS = (100, 300)  # short enough to run fast; the pilot notes were 156-247 words

# The baseline prompt from the pilot: one instruction, no agents.
SYSTEM = "You are a helpful medical assistant who explains clinical notes to patients."
PROMPT = "Explain this clinical note to the patient in plain language.\n\n"

COLUMNS = ["dataset", "id", "title", "model", "seconds", "words", "output"]


def _words(text: str) -> int:
    return len(str(text).split())


def sample_plaba(n: int, seed: int, path: Path = PLABA) -> list[dict]:
    """n random PLABA abstracts (100-250 words, with a human adaptation). Same seed = same picks."""
    plaba = json.load(open(path))
    pool = []
    for q, abstracts in plaba.items():
        if not isinstance(abstracts, dict):
            continue
        for pmid, e in abstracts.items():
            if isinstance(e, dict) and e.get("abstract") and e.get("adaptations"):
                text = " ".join(e["abstract"].values())
                if PLABA_WORDS[0] <= _words(text) <= PLABA_WORDS[1]:
                    pool.append({"dataset": "PLABA", "question": q, "id": pmid,
                                 "title": e.get("Title", "").strip(), "text": text})
    pool.sort(key=lambda x: (int(x["question"]), x["id"]))  # fixed order, so only the seed decides
    return random.Random(seed).sample(pool, n)


def sample_mtsamples(n: int, seed: int, path: Path = MTSAMPLES) -> list[dict]:
    """n random MTSamples notes (100-300 words). Same seed = same picks."""
    df = pd.read_csv(path, index_col=0).dropna(subset=["transcription"])
    df = df[df["transcription"].map(_words).between(*MTSAMPLES_WORDS)].sort_index()
    rows = random.Random(seed).sample(list(df.index), n)
    return [{"dataset": "MTSamples", "id": str(i), "title": str(df.loc[i, "sample_name"]).strip(),
             "text": df.loc[i, "transcription"]} for i in rows]


def run(examples: list[dict], models: list[str], out: Path = RESULTS_OUT) -> None:
    """Run the baseline prompt on every example with every model. Rows are saved as they finish."""
    done = set()
    if out.exists():  # pick up where a stopped run left off
        done = {(r["dataset"], r["id"], r["model"]) for r in csv.DictReader(open(out))}
    else:
        with open(out, "w", newline="") as f:
            csv.writer(f).writerow(COLUMNS)

    for model in models:
        call_model(SYSTEM, "Hi", model=model)  # warm-up, so loading the model isn't timed
        short = model.split("/")[-1]
        for i, ex in enumerate(examples, 1):
            if (ex["dataset"], ex["id"], short) in done:
                continue
            start = time.time()
            output = call_model(SYSTEM, PROMPT + ex["text"], model=model)
            seconds = round(time.time() - start, 2)
            with open(out, "a", newline="") as f:
                csv.writer(f).writerow([ex["dataset"], ex["id"], ex["title"], short, seconds, _words(output), output])
            print(f"{short} {i}/{len(examples)} {ex['dataset']} {ex['id']}: {seconds} s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the single-LLM baseline on a seeded sample.")
    parser.add_argument("--plaba", type=int, default=25, help="number of PLABA abstracts")
    parser.add_argument("--mtsamples", type=int, default=10, help="number of MTSamples notes")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--models", nargs="+", default=MODELS)
    args = parser.parse_args()

    examples = sample_plaba(args.plaba, args.seed) + sample_mtsamples(args.mtsamples, args.seed)
    SAMPLE_OUT.parent.mkdir(exist_ok=True)
    json.dump({
        "seed": args.seed,
        "plaba_filter": f"abstracts with {PLABA_WORDS[0]}-{PLABA_WORDS[1]} words and a human adaptation",
        "mtsamples_filter": f"notes with {MTSAMPLES_WORDS[0]}-{MTSAMPLES_WORDS[1]} words",
        "examples": [{k: ex[k] for k in ("dataset", "question", "id", "title") if k in ex} for ex in examples],
    }, open(SAMPLE_OUT, "w"), indent=2)
    print(f"Picked {args.plaba} PLABA + {args.mtsamples} MTSamples (seed {args.seed}) -> {SAMPLE_OUT.relative_to(ROOT)}")
    run(examples, args.models)
    print(f"Done -> {RESULTS_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
