"""Free text to search terms.

Separate from normalization.py, which converts between Macedonian
Cyrillic and Latin: this is the earlier step of deciding which words in
a topic or a client's notes are worth searching for at all.
"""

from typing import Optional


def briefing_terms(topic: str, requirements: Optional[str]) -> list[str]:
    raw = f"{topic} {requirements or ''}".replace(",", " ").replace(";", " ")
    terms = []
    for chunk in raw.split():
        value = chunk.strip().lower()
        if len(value) >= 4 and value not in {
            "what", "with", "from", "that", "this", "they", "want",
            "about", "please", "press", "conference",
        }:
            terms.append(value)
    if topic.strip():
        terms.insert(0, topic.strip())
    seen = set()
    unique = []
    for term in terms:
        if term not in seen:
            seen.add(term)
            unique.append(term)
    return unique[:12]
