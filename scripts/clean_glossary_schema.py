
import json
from pathlib import Path

# Path to our medical glossary
path = Path("data/m2/m2-glossary.json")

# Load the current JSON
with open(path, "r") as file:
    glossary = json.load(file)

cleaned_glossary = []

# Go through each glossary entry
for entry in glossary:
    cleaned_entry = {
        "term": entry["term"],
        "aliases": entry.get("aliases", []),
        "definition": entry["definition"],
        "review_status": entry.get("review_status", "unverified")
    }

    cleaned_glossary.append(cleaned_entry)

# Save the updated glossary
with open(path, "w") as file:
    json.dump(cleaned_glossary, file, indent=2, ensure_ascii=False)
    file.write("\n")

print(f"Updated {len(cleaned_glossary)} glossary entries.")