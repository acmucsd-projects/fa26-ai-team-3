"""Turn a glossary JSON entry into searchable text for ChromaDB."""


def format_glossary_document(entry: dict) -> str:
    """Format one entry as 'term (alias1, alias2): definition'."""
    term = entry["term"].strip()
    definition = entry["definition"].strip()
    aliases = entry.get("aliases", [])

    if not isinstance(aliases, list):
        raise ValueError(f"aliases must be a list for {term!r}")

    if aliases:
        return f"{term} ({', '.join(aliases)}): {definition}"

    return f"{term}: {definition}"
