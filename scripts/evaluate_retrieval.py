"""Compare MiniLM and MPNet on the revised ClearMed glossary.

Run from the repository root:
    python scripts/evaluate_retrieval.py

Saves one row per model/query in results/m2-retrieval-evaluation.csv
and model-level statistics in results/m2-retrieval-summary.json.
"""

import csv
import json
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

from clearmed.glossary import format_glossary_document

ROOT = Path(__file__).resolve().parents[1]
COLLECTION = "medlineplus_glossary"
K = 3

MODELS = {
    "MiniLM": "all-MiniLM-L6-v2",
    "MPNet": "all-mpnet-base-v2",
}

# Each test is: (search query, expected canonical glossary term, category).
TESTS = [
    ("Hyperkalemia", "Hyperkalemia", "exact"),
    ("Creatinine", "Creatinine", "exact"),
    ("Thyroiditis", "Thyroiditis", "exact"),
    ("Meniscus tear", "Meniscus tear", "exact"),
    ("high blood potassium", "Hyperkalemia", "synonym"),
    ("abnormal heart rhythm", "Arrhythmias", "synonym"),
    ("uncontrolled urine leakage", "Urinary incontinence", "synonym"),
    ("too much sugar in the bloodstream", "Hyperglycemia", "synonym"),
    ("diabetes-related kidney disease", "Diabetic nephropathy", "synonym"),
    ("blood sugar test after not eating", "Fasting plasma glucose", "synonym"),
    ("overactive thyroid", "Hyperthyroidism", "synonym"),
    ("surgery to remove the thyroid gland", "Thyroidectomy", "synonym"),
    ("fluid-filled swelling behind the knee", "Popliteal cysts", "synonym"),
    ("joint cartilage wearing down", "Cartilage degeneration", "synonym"),
    ("high triglyceride levels", "Hypertriglyceridemia", "synonym"),
    ("SUI", "Stress urinary incontinence", "abbreviation"),
    ("IDDM", "IDDM", "abbreviation"),
    ("NIDDM", "NIDDM", "abbreviation"),
    ("TSH", "Thyroid-stimulating hormone", "abbreviation"),
    ("MRI", "Magnetic resonance imaging", "abbreviation"),
]


def main() -> None:
    # Load the revised terms, definitions, and aliases.
    glossary_path = ROOT / "data/m2/m2-glossary.json"
    glossary = json.loads(glossary_path.read_text(encoding="utf-8"))
    docs = [format_glossary_document(entry) for entry in glossary]
    terms = {entry["term"].casefold() for entry in glossary}

    # Catch typos or expected terms accidentally removed from the glossary.
    for query, expected, category in TESTS:
        if expected.casefold() not in terms:
            raise ValueError(f"Expected term not in glossary: {expected!r}")

    rows = []
    summaries = []

    for model_label, model_name in MODELS.items():
        db_path = ROOT / "data/chroma_eval" / model_label.lower()
        client = chromadb.PersistentClient(path=str(db_path))
        existing_names = {
            c if isinstance(c, str) else c.name for c in client.list_collections()
        }
        if COLLECTION in existing_names:
            client.delete_collection(name=COLLECTION)

        embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=model_name
        )
        collection = client.create_collection(
            name=COLLECTION, embedding_function=embedding_fn
        )

        # Both models index the same 50 documents, including their aliases.
        collection.add(
            ids=[f"glossary-{i}" for i in range(len(docs))],
            documents=docs,
        )

        top1 = 0
        top3 = 0
        for query, expected, category in TESTS:
            result = collection.query(
                query_texts=[query],
                n_results=min(K, len(glossary)),
                include=["documents"],
            )

            # ChromaDB returns the IDs we assigned, so we can look up canonical
            # names directly. Do NOT split formatted documents at a colon:
            # "term (alias): definition" would give the wrong name.
            retrieved_terms = [
                glossary[int(entry_id.rsplit("-", 1)[1])]["term"]
                for entry_id in result["ids"][0]
            ]

            expected_lower = expected.casefold()
            rank = next(
                (i for i, term in enumerate(retrieved_terms, 1)
                 if term.casefold() == expected_lower),
                None,
            )
            hit1 = rank == 1
            hit3 = rank is not None
            top1 += int(hit1)
            top3 += int(hit3)

            rows.append({
                "model": model_label,
                "category": category,
                "query": query,
                "expected_term": expected,
                "rank_in_top_3": rank if rank is not None else "",
                "top_1_hit": int(hit1),
                "top_3_hit": int(hit3),
                "retrieved_1": retrieved_terms[0] if len(retrieved_terms) > 0 else "",
                "retrieved_2": retrieved_terms[1] if len(retrieved_terms) > 1 else "",
                "retrieved_3": retrieved_terms[2] if len(retrieved_terms) > 2 else "",
            })

            if not hit1:
                print(f"  Top-1 miss: {query!r} -> {retrieved_terms}")

        total = len(TESTS)
        summaries.append({
            "model": model_label,
            "embedding_model": model_name,
            "glossary_entries": len(glossary),
            "queries": total,
            "k": K,
            "top_1_hits": top1,
            "top_1_hit_rate": round(100 * top1 / total, 1),
            "top_3_hits": top3,
            "top_3_hit_rate": round(100 * top3 / total, 1),
        })
        print(f"\n{model_label} ({model_name})")
        print(f"Top-1: {top1}/{total} = {100 * top1 / total:.1f}%")
        print(f"Top-3: {top3}/{total} = {100 * top3 / total:.1f}%")

    # Store results to compare against the previous baseline or future versions.
    output_dir = ROOT / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "m2-retrieval-evaluation.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    summary_path = output_dir / "m2-retrieval-summary.json"
    summary_path.write_text(json.dumps(summaries, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved {csv_path.relative_to(ROOT)}")
    print(f"Saved {summary_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
