"""Small helpers for English report text."""


import re


def whole_words(phrases: list[str]) -> str:
    """A pattern for any of the phrases as whole words, the longest first (so "Ashford Hospital" before "Ashford")."""
    options = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
    return rf"(?<!\w)(?:{options})(?!\w)"


def has_phrase(text: str, phrases: list[str]) -> bool:
    """Whether the text has at least one of the phrases, as whole words, in upper or lower case."""
    return re.search(whole_words(phrases), text, re.IGNORECASE) is not None


def join_list(items: list[str]) -> str:
    """'A', 'A and B', 'A, B and C'."""
    if len(items) <= 2:
        return " and ".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"
