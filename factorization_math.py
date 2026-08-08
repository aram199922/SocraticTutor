"""Small deterministic math layer for the prime-factorization tutor."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import re


_SUPERSCRIPTS = str.maketrans(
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

# Words needed by the six exercise-17 division paths, plus common small inputs.
_ARMENIAN_NUMBER_WORDS = {
    "հարյուրքսանվեց": 126,
    "յոթանասունհինգ": 75,
    "վաթսուներեք": 63,
    "իննսունվեց": 96,
    "քառասունութ": 48,
    "երեսունվեց": 36,
    "երեսուներկու": 32,
    "քսանհինգ": 25,
    "քսանչորս": 24,
    "քսանմեկ": 21,
    "տասնութ": 18,
    "տասնվեց": 16,
    "տասնհինգ": 15,
    "տասներկու": 12,
    "երեսուն": 30,
    "քսան": 20,
    "տաս": 10,
    "ինը": 9,
    "ութ": 8,
    "յոթ": 7,
    "վեց": 6,
    "հինգ": 5,
    "չորս": 4,
    "երեք": 3,
    "երկու": 2,
    "մեկ": 1,
}


@dataclass(frozen=True)
class ProductTerm:
    base: int
    exponent: int = 1


@dataclass(frozen=True)
class FactorizationAssessment:
    found: bool
    expression: str | None = None
    value: int | None = None
    equals_target: bool = False
    all_terms_prime: bool = False
    prime_factors_complete: bool = False
    canonical: bool = False
    terms: tuple[ProductTerm, ...] = ()


def is_prime(value: int) -> bool:
    if value < 2:
        return False
    if value == 2:
        return True
    if value % 2 == 0:
        return False
    limit = int(math.isqrt(value))
    return all(value % divisor for divisor in range(3, limit + 1, 2))


def prime_factors(value: int) -> list[int]:
    if value < 2:
        return []
    factors: list[int] = []
    divisor = 2
    remaining = value
    while divisor * divisor <= remaining:
        while remaining % divisor == 0:
            factors.append(divisor)
            remaining //= divisor
        divisor = 3 if divisor == 2 else divisor + 2
    if remaining > 1:
        factors.append(remaining)
    return factors


def smallest_prime_divisor(value: int) -> int:
    factors = prime_factors(value)
    if not factors:
        raise ValueError(f"Expected an integer greater than one, got {value}")
    return factors[0]


def factor_counter(value: int) -> Counter[int]:
    return Counter(prime_factors(value))


def canonical_expression(value: int, multiplication: str = " · ") -> str:
    parts = []
    for base, exponent in sorted(factor_counter(value).items()):
        parts.append(str(base) if exponent == 1 else f"{base}^{exponent}")
    return multiplication.join(parts)


def expanded_expression(value: int, multiplication: str = " · ") -> str:
    return multiplication.join(str(factor) for factor in prime_factors(value))


def normalize_math(text: str) -> str:
    value = str(text or "").lower()
    value = value.replace("\\cdot", "*").replace("\\times", "*")
    value = value.replace("×", "*").replace("·", "*").replace("∙", "*")
    value = re.sub(r"(?<=[0-9])\s*[xх]\s*(?=[0-9])", "*", value)
    value = value.replace("**", "^")
    value = re.sub(
        r"(?<=\d)([⁰¹²³⁴⁵⁶⁷⁸⁹]+)",
        lambda match: "^" + match.group(1).translate(_SUPERSCRIPTS),
        value,
    )
    value = value.translate(_SUPERSCRIPTS)
    value = value.replace("{", "").replace("}", "").replace("$", "")
    return value


def extract_integer_mentions(text: str) -> list[int]:
    """Extract Arabic digits and common Armenian number words from chat text."""

    value = str(text or "").lower()
    found = [int(token) for token in re.findall(r"(?<!\d)\d+(?!\d)", value)]
    tokens = re.findall(r"[\u0531-\u0556\u0560-\u0588]+", value)
    suffixes = {"", "ը", "ն", "ին", "ից", "ով", "ի", "նը"}
    words = sorted(_ARMENIAN_NUMBER_WORDS, key=len, reverse=True)
    for token in tokens:
        compact = token.replace(" ", "")
        for word in words:
            if compact.startswith(word) and compact[len(word) :] in suffixes:
                found.append(_ARMENIAN_NUMBER_WORDS[word])
                break
    return found


def parse_product(expression: str) -> tuple[ProductTerm, ...] | None:
    compact = re.sub(r"\s+", "", normalize_math(expression))
    compact = compact.strip("։.!?,;:")
    if not compact or not re.fullmatch(r"\d+(?:\^\d+)?(?:\*\d+(?:\^\d+)?)*", compact):
        return None
    terms = []
    for raw_term in compact.split("*"):
        match = re.fullmatch(r"(\d+)(?:\^(\d+))?", raw_term)
        if not match:
            return None
        base = int(match.group(1))
        exponent = int(match.group(2) or "1")
        if base < 1 or exponent < 1 or exponent > 100:
            return None
        terms.append(ProductTerm(base, exponent))
    return tuple(terms)


def product_value(terms: tuple[ProductTerm, ...]) -> int:
    result = 1
    for term in terms:
        result *= term.base ** term.exponent
    return result


def _expanded_prime_counter(terms: tuple[ProductTerm, ...]) -> Counter[int]:
    result: Counter[int] = Counter()
    for term in terms:
        for factor in prime_factors(term.base):
            result[factor] += term.exponent
    return result


def assess_factorization(text: str, target: int) -> FactorizationAssessment:
    """Assess a proposed ``target = product`` or product-only answer."""

    normalized = normalize_math(text)
    candidates: list[str] = []

    equation = re.search(
        rf"(?<!\d){target}\s*=\s*([0-9\s*^]+)",
        normalized,
    )
    if equation:
        candidates.append(equation.group(1))

    # A product-only answer is also common in chat. Require an operation so a
    # lone quotient is not mistaken for a final answer.
    candidates.extend(
        match.group(0)
        for match in re.finditer(r"\d+(?:\s*\^\s*\d+)?(?:\s*\*\s*\d+(?:\s*\^\s*\d+)?)+", normalized)
    )

    seen: set[str] = set()
    for expression in candidates:
        compact = re.sub(r"\s+", "", expression).strip("։.!?,;:")
        if compact in seen:
            continue
        seen.add(compact)
        terms = parse_product(compact)
        if not terms:
            continue
        value = product_value(terms)
        all_prime = all(is_prime(term.base) for term in terms)
        actual_counter = _expanded_prime_counter(terms)
        expected_counter = factor_counter(target)
        complete = value == target and all_prime and actual_counter == expected_counter
        bases = [term.base for term in terms]
        # Reordered canonical factors are mathematically equivalent and should
        # be accepted; canonicality here means repeated bases are grouped.
        canonical = complete and len(bases) == len(set(bases))
        return FactorizationAssessment(
            found=True,
            expression=compact,
            value=value,
            equals_target=value == target,
            all_terms_prime=all_prime,
            prime_factors_complete=complete,
            canonical=canonical,
            terms=terms,
        )

    return FactorizationAssessment(found=False)


def has_correct_factor_multiset(text: str, target: int) -> bool:
    return assess_factorization(text, target).prime_factors_complete
