"""Checks an answer's figures against its sources, outside the model."""

import re
from collections.abc import Iterable
from typing import Any

from app.schemas import Statement

_NUMBER = re.compile(
    r"(?P<currency>\$)?(?P<digits>\d[\d,]*(?:\.\d+)?)\s?"
    r"(?P<suffix>%|×|x\b|k\b|m\b|bn?\b|thousand\b|million\b|billion\b)?",
    re.IGNORECASE,
)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}


def numbers_in(value: Any) -> list[float]:
    """Every number in a tool's output, including the ones written inside text."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, dict):
        return [n for child in value.values() for n in numbers_in(child)]
    if isinstance(value, list):
        return [n for child in value for n in numbers_in(child)]
    return [_parse(m)[0] for m in _NUMBER.finditer(str(value))]


def _parse(match: re.Match[str]) -> tuple[float, float]:
    """The value written, and how far off rounding to the digits shown can make it."""
    digits = match["digits"].replace(",", "")
    scale = _SCALE.get((match["suffix"] or "").lower(), 1)
    decimals = len(digits.partition(".")[2])
    return float(digits) * scale, 0.5 * 10**-decimals * scale


def written_numbers(written: str) -> list[tuple[float, float, bool]]:
    """Each figure in a text, how far off its rounding can make it, and if it is a percentage."""
    return [(*_parse(m), m["suffix"] == "%") for m in _NUMBER.finditer(written)]


def unsupported_numbers(text: str, known: Iterable[float]) -> list[str]:
    """Figures in the text that match none of the known values, allowing for rounding.

    Plain whole numbers under 2,100 are not checked: they are mostly years, dates and counts.
    """
    values = [abs(n) for n in known]
    # Stored shares such as 0.124 are written as 12.4%.
    percentages = values + [n * 100 for n in values]
    missing = []
    for match in _NUMBER.finditer(text):
        plain = not match["currency"] and not match["suffix"]
        value, tolerance = _parse(match)
        if plain and match["digits"].isdigit() and value < 2100:
            continue
        candidates = percentages if match["suffix"] == "%" else values
        if not any(abs(value - n) <= tolerance * 1.001 + 1e-9 for n in candidates):
            missing.append(match[0].strip())
    return missing


def check(statement: Statement, numbers: dict[str, list[float]]) -> Statement:
    """Keep only real sources. Relabel a fact or calculation that its sources don't support."""
    sources = [s for s in dict.fromkeys(statement.sources) if s in numbers]
    kind = statement.kind
    if kind in ("fact", "calculation"):
        known = [n for s in sources for n in numbers[s]]
        if not sources or unsupported_numbers(statement.text, known):
            kind = "unverified"
    return Statement(kind=kind, text=statement.text, sources=sources)
