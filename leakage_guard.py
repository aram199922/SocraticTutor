"""Detect accidental disclosure of a private numeric factorization answer.

The guard is intentionally independent from the LLM.  It compares the prime
factor multiset found in a candidate response with the private canonical answer
and also catches common expanded forms such as ``2 * 2 * 3 * 5``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re


_SUPERSCRIPT_DIGITS = str.maketrans(
    {
        "⁰": "0",
        "¹": "1",
        "²": "2",
        "³": "3",
        "⁴": "4",
        "⁵": "5",
        "⁶": "6",
        "⁷": "7",
        "⁸": "8",
        "⁹": "9",
    }
)

_PRODUCT_RE = re.compile(r"(?<!\d)(?:\d+(?:\^\d+)?\*)+\d+(?:\^\d+)?(?!\d)")
_POWER_RE = re.compile(r"(?<!\d)\d+\^\d+(?!\d)")
_LIST_RE = re.compile(r"(?<!\d)\d+(?:\s*[,;]\s*\d+){2,}(?!\d)")


@dataclass(frozen=True)
class LeakageResult:
    leaked: bool
    reason: str | None = None
    matched_expression: str | None = None


def _normalize_math(text: str) -> str:
    value = str(text or "")
    value = value.replace("\\cdot", "*").replace("\\times", "*")
    value = value.replace("×", "*").replace("·", "*").replace("∙", "*")
    value = value.replace("**", "^")
    value = value.replace("−", "-").replace("–", "-")

    # Convert a superscript run into an ordinary exponent: 2³ -> 2^3.
    value = re.sub(
        r"(?<=\d)([⁰¹²³⁴⁵⁶⁷⁸⁹]+)",
        lambda match: "^" + match.group(1).translate(_SUPERSCRIPT_DIGITS),
        value,
    )
    value = value.translate(_SUPERSCRIPT_DIGITS)
    value = value.replace("{", "").replace("}", "")
    value = value.replace("$", "")
    value = re.sub(r"\s+", "", value)
    return value


def _factor_counter(expression: str) -> Counter[int] | None:
    expression = _normalize_math(expression)
    if not expression:
        return None

    counter: Counter[int] = Counter()
    for term in expression.split("*"):
        match = re.fullmatch(r"(\d+)(?:\^(\d+))?", term)
        if not match:
            return None
        base = int(match.group(1))
        exponent = int(match.group(2) or "1")
        if base < 2 or exponent < 1 or exponent > 100:
            return None
        counter[base] += exponent
    return counter or None


def _answer_counter(private_answer_latex: str) -> Counter[int]:
    normalized = _normalize_math(private_answer_latex)
    rhs = normalized.rsplit("=", 1)[-1]
    parsed = _factor_counter(rhs)
    if not parsed:
        raise ValueError(f"Unsupported private answer format: {private_answer_latex!r}")
    return parsed


def check_answer_leakage(text: str, private_answer_latex: str) -> LeakageResult:
    """Return whether *text* discloses the complete private factorization."""

    expected = _answer_counter(private_answer_latex)
    normalized = _normalize_math(text)

    for match in _PRODUCT_RE.finditer(normalized):
        candidate = match.group(0)
        if _factor_counter(candidate) == expected:
            return LeakageResult(True, "complete_factorization", candidate)

    # Some answers consist of a single prime power, e.g. 16 = 2^4.
    for match in _POWER_RE.finditer(normalized):
        candidate = match.group(0)
        if _factor_counter(candidate) == expected:
            return LeakageResult(True, "complete_prime_power", candidate)

    # Catch prose such as "արտադրիչներն են 2, 2, 3, 5".
    for match in _LIST_RE.finditer(str(text or "")):
        numbers = [int(value) for value in re.findall(r"\d+", match.group(0))]
        if Counter(numbers) == expected:
            return LeakageResult(True, "complete_factor_list", match.group(0))

    return LeakageResult(False)


def contains_equivalent_answer(text: str, private_answer_latex: str) -> bool:
    """Convenience helper used to recognize a student's correct final answer."""

    return check_answer_leakage(text, private_answer_latex).leaked
