"""Load our reviewed glossary and rebuild the Simplifier's ChromaDB index."""

import json
from pathlib import Path

from clearmed.glossary import format_glossary_document
from clearmed.retrieval import build_index, retrieve

ROOT = Path(__file__).resolve().parents[1]
GLOSSARY_PATH = ROOT / "data/m2/m2-glossary.json"


def main() -> None:
    glossary = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    docs = [format_glossary_document(entry) for entry in glossary]

    print(f"Loaded {len(docs)} glossary entries.")
    print("Example document:", docs[0])
    for doc in docs:
        if "SUI" in doc:
            print("Alias example:", doc)
            break

    # This replaces the existing 'medlineplus_glossary' collection.
    build_index(docs)
    print("Rebuilt ChromaDB collection: medlineplus_glossary")

    for query in ["SUI", "high blood potassium"]:
        print(f"\nQuery: {query}")
        for rank, document in enumerate(retrieve(query, k=3), start=1):
            print(f"{rank}. {document}")


if __name__ == "__main__":
    main()
