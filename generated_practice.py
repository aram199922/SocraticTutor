"""Gemini-generated practice problems with server-side private solutions."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import itertools
import os
import re
import secrets
from typing import Any

from factorization_math import canonical_expression, prime_factors
from pydantic import BaseModel, Field


GENERATE_PROBLEM_ID = "__generate_problem__"
GENERATE_PROBLEM_LABEL = "Ստանալ նոր խնդիր"
_GENERATED_ID = re.compile(
    r"^generated_(?P<kind>[a-z]+)_l(?P<difficulty>[1-3])_n(?P<sequence>[1-9]\d*)"
    r"(?:_v(?P<variant>[1-9]\d{0,8}))?$"
)


class GeminiGeneratedDraft(BaseModel):
    """Complete generated exercise returned by Gemini."""

    title_hy: str = Field(min_length=2)
    instruction_hy: str = Field(min_length=10)
    expression_latex: str = ""
    target: int = Field(default=1, ge=1)
    answer_latex: str = Field(min_length=1)
    answer_value: str = ""
    equation_latex: str = ""
    reasoning: list[str] = Field(min_length=2)
    verification_latex: str = Field(min_length=1)
    hints: list[str] = Field(min_length=3, max_length=5)


_GEMINI_SPECS: dict[str, GeneratedProblemSpec] = {}


@dataclass(frozen=True)
class GeneratedProblemSpec:
    subject_id: str
    problem_id: str
    sequence: int
    difficulty: int
    kind: str
    selector_label: str
    public_exercise: dict[str, Any]
    solution: dict[str, Any]
    hint_ladder: dict[str, Any]


def generated_problem_id(
    kind: str,
    difficulty: int,
    sequence: int,
    *,
    variant: int | None = None,
) -> str:
    if not re.fullmatch(r"[a-z]+", kind):
        raise ValueError("Generated problem kind must contain lowercase letters")
    if difficulty not in {1, 2, 3} or sequence < 1:
        raise ValueError("Invalid generated problem coordinates")
    suffix = f"_v{variant}" if variant is not None else ""
    if variant is not None and not 1 <= int(variant) <= 999_999_999:
        raise ValueError("Invalid generated problem variant")
    return f"generated_{kind}_l{difficulty}_n{sequence}{suffix}"


def parse_generated_problem_id(value: str | None) -> tuple[str, int, int] | None:
    match = _GENERATED_ID.fullmatch(str(value or ""))
    if not match:
        return None
    return (
        match.group("kind"),
        int(match.group("difficulty")),
        int(match.group("sequence")),
    )


def is_generated_problem_id(value: str | None) -> bool:
    return parse_generated_problem_id(value) is not None


def generated_sequence(value: str | None) -> int | None:
    parsed = parse_generated_problem_id(value)
    return parsed[2] if parsed else None


def generated_variant(value: str | None) -> int | None:
    match = _GENERATED_ID.fullmatch(str(value or ""))
    if not match or match.group("variant") is None:
        return None
    return int(match.group("variant"))


def is_gemini_generated_problem_id(value: str | None) -> bool:
    return generated_variant(value) is not None


def gemini_generated_problem_id(
    kind: str,
    difficulty: int,
    sequence: int,
    *,
    model_name: str = "gemini-3.5-flash",
) -> str:
    """Ask Gemini for and register a complete public/private exercise."""

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required to generate a new problem")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    try:
        kind_rules = {
            "prime": (
                "Generate a composite integer from 40 to 600 for prime "
                "factorization. Put it in target. expression_latex, "
                "answer_value, and equation_latex must be empty."
            ),
            "word": (
                "Generate an Armenian balance-scale word problem with one "
                "unknown and a positive integer answer. The learner must form "
                "the equation. Keep expression_latex empty and put the hidden "
                "equation only in equation_latex. The instruction and hints "
                "must not contain the equation or final answer."
            ),
            "equation": (
                "Generate only a one-unknown linear equation in the plain form "
                "ax+b=cx+d with small integer coefficients. Do not use "
                "fractions, decimals, division, or parentheses in the equation. "
                "Put it in both expression_latex and equation_latex and put the "
                "exact root in answer_value."
            ),
            "polynomial": (
                "Generate a product of two binomials to expand term by term. "
                "Put the product in expression_latex and the combined expanded "
                "polynomial in answer_latex."
            ),
            "polyeq": (
                "Generate a linear equation obtained by expanding two "
                "binomials and cancelling quadratic terms. Put the visible "
                "equation in expression_latex and equation_latex, and the root "
                "in answer_value."
            ),
        }
        if kind not in kind_rules:
            raise ValueError(f"Unsupported Gemini problem kind: {kind}")
        response = client.models.generate_content(
            model=model_name,
            contents=(
                "Create one fresh Grade 7 mathematics exercise in Armenian. "
                f"Difficulty is {difficulty}/3 and request number is {sequence}. "
                f"{kind_rules[kind]} Provide the complete private solution, at "
                "least two concise reasoning steps, a direct verification, and "
                "3-5 Socratic hints ordered from light to stronger. Hints must "
                "guide the learner without stating the final answer. Use only "
                "Grade 7 methods and return only the requested structured data."
            ),
            config=types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_level="low"),
                temperature=0.8,
                max_output_tokens=4096,
                response_mime_type="application/json",
                response_schema=GeminiGeneratedDraft,
            ),
        )
        parsed = response.parsed
        if isinstance(parsed, GeminiGeneratedDraft):
            draft = parsed
        elif isinstance(parsed, dict):
            draft = GeminiGeneratedDraft.model_validate(parsed)
        else:
            draft = GeminiGeneratedDraft.model_validate_json(str(response.text or ""))

        variant = secrets.randbelow(999_999_998) + 1
        problem_id = generated_problem_id(
            kind,
            difficulty,
            sequence,
            variant=variant,
        )
        subject_ids = {
            "prime": "prime_factorization",
            "word": "linear_equations_one_unknown",
            "equation": "linear_equations_one_unknown",
            "polynomial": "polynomial_multiplication",
            "polyeq": "polynomial_multiplication",
        }
        requires_formulation = kind == "word"
        clean_title = draft.title_hy.replace("$", "").replace("`", "")
        clean_instruction = draft.instruction_hy.replace("$", "").replace("`", "")
        exercise = {
            "exercise_id": problem_id,
            "title_hy": clean_title,
            "instruction_hy": clean_instruction,
            "origin": "generated",
            "generator": "gemini",
            "problem_kind": {
                "prime": "prime_factorization",
                "word": "word_equation",
                "equation": "symbolic_equation",
                "polynomial": "polynomial_expansion",
                "polyeq": "polynomial_equation",
            }[kind],
            "difficulty": difficulty,
        }
        if kind == "prime":
            exercise["value"] = draft.target
            exercise["item_label"] = problem_id
        elif kind in {"word", "equation"}:
            exercise["learner_must_form_equation"] = requires_formulation
            if not requires_formulation:
                exercise["expression_latex"] = draft.expression_latex
        else:
            exercise["expression_latex"] = draft.expression_latex

        solution = {
            "exercise_id": problem_id,
            "answer_latex": draft.answer_latex,
            "reasoning": list(draft.reasoning),
            "verification_latex": draft.verification_latex,
        }
        if draft.answer_value:
            solution["answer_value"] = draft.answer_value
        if draft.equation_latex:
            solution["equation_latex"] = draft.equation_latex
        hints = {
            "exercise_id": problem_id,
            "levels": list(draft.hints),
        }
        if kind in {"polynomial", "polyeq"}:
            hints["curriculum_safe_fallback_hy"] = draft.hints[0]
        spec = GeneratedProblemSpec(
            subject_ids[kind],
            problem_id,
            sequence,
            difficulty,
            kind,
            _selector_label(sequence),
            exercise,
            solution,
            hints,
        )
        _GEMINI_SPECS[problem_id] = spec
        return problem_id
    finally:
        client.close()


def next_difficulty(current: int, sequence: int, *, maximum: int = 3) -> int:
    """Keep the level or raise it by one, with a hard curriculum cap."""

    current = min(max(int(current), 1), maximum)
    return min(maximum, current + (1 if sequence % 2 == 0 else 0))


def _selector_label(sequence: int) -> str:
    return f"Նոր խնդիր {sequence}"


def prime_spec(problem_id: str) -> GeneratedProblemSpec:
    if problem_id in _GEMINI_SPECS:
        return _GEMINI_SPECS[problem_id]
    if generated_variant(problem_id) is not None:
        raise KeyError(problem_id)
    parsed = parse_generated_problem_id(problem_id)
    if parsed is None or parsed[0] != "prime":
        raise KeyError(problem_id)
    _, difficulty, sequence = parsed
    variant_sequence = generated_variant(problem_id) or sequence
    authored = {16, 36, 60, 75, 96, 126}
    candidates = []
    # Keep a deep enough curated pool that repeated classroom use does not
    # quickly cycle back to a previously generated target.
    for value in range(40, 601):
        factors = prime_factors(value)
        distinct = len(set(factors))
        count = len(factors)
        if value in authored or not factors or max(factors) > 13:
            continue
        # Difficulty pools are deliberately disjoint so the same target cannot
        # reappear merely because the next request moved up or down a level.
        if difficulty == 1 and (count == 3 or (count == 4 and distinct == 1)):
            candidates.append(value)
        elif difficulty == 2 and count in {4, 5} and distinct == 2:
            candidates.append(value)
        elif difficulty == 3 and count in {5, 6} and distinct >= 3:
            candidates.append(value)
    if not candidates:
        raise ValueError("No curated prime-factorization candidates")
    target = candidates[(variant_sequence - 1) % len(candidates)]
    divisor = prime_factors(target)[0]
    canonical = canonical_expression(target, "\\cdot")
    exercise = {
        "exercise_id": "generated_prime_factorization",
        "item_label": problem_id,
        "title_hy": _selector_label(sequence),
        "instruction_hy": (
            "Թիվը վերլուծե՛ք պարզ արտադրիչների և գրե՛ք կանոնական տեսքով։"
        ),
        "value": target,
        "origin": "generated",
        "generator": "gemini" if generated_variant(problem_id) else "local",
        "problem_kind": "prime_factorization",
        "difficulty": difficulty,
    }
    solution = {
        "exercise_id": problem_id,
        "answer_latex": f"{target}={canonical}",
        "reasoning": [str(value) for value in prime_factors(target)],
        "verification_latex": (
            f"{'\\cdot'.join(str(value) for value in prime_factors(target))}={target}"
        ),
    }
    hints = {
        "exercise_id": problem_id,
        "levels": [
            f"{target}-ի ամենափոքր պարզ բաժանարարը ո՞րն է։",
            f"{target}-ը {divisor}-ի բաժանելիս ի՞նչ քանորդ կստանաս։",
            "Ստացված քանորդի համար կրկին գտիր ամենափոքր պարզ բաժանարարը։",
            "Երբ քանորդը դառնա 1, ո՞ր պարզ արտադրիչներն էին կրկնվում։",
            "Կանոնական գրառումը ստուգիր՝ պարզ արտադրիչները բազմապատկելով։",
        ],
    }
    return GeneratedProblemSpec(
        "prime_factorization",
        problem_id,
        sequence,
        difficulty,
        "prime",
        _selector_label(sequence),
        exercise,
        solution,
        hints,
    )


def _linear_expression(coefficient: int, constant: int) -> str:
    variable = "x" if coefficient == 1 else f"{coefficient}x"
    if constant > 0:
        return f"{variable}+{constant}"
    if constant < 0:
        return f"{variable}{constant}"
    return variable


def _numeric_side(coefficient: int, root: Fraction, constant: int) -> str:
    root_text = (
        str(root.numerator)
        if root.denominator == 1
        else f"({root.numerator}/{root.denominator})"
    )
    base = f"{coefficient}*{root_text}"
    if constant > 0:
        return f"{base}+{constant}"
    if constant < 0:
        return f"{base}{constant}"
    return base


@lru_cache(maxsize=3)
def _equation_candidates(difficulty: int):
    if difficulty < 3:
        roots = [Fraction(value) for value in range(4, 21)]
        maximum_coefficient = 6 if difficulty == 1 else 9
        constants = (-12, -9, -5, 4, 7, 11)
    else:
        roots = [
            Fraction(numerator, denominator)
            for denominator in (2, 3, 4, 5)
            for numerator in range(7, 41)
            if numerator % denominator
        ]
        maximum_coefficient = 10
        constants = (-11, -7, 5, 9, 13)
    candidates = []
    for root, a, b, c in itertools.product(
        roots,
        range(4, maximum_coefficient + 1),
        range(1, maximum_coefficient),
        constants,
    ):
        if a <= b:
            continue
        delta = Fraction(a - b) * root
        if delta.denominator != 1:
            continue
        d = c + delta.numerator
        if d == 0 or abs(d) > 160:
            continue
        candidates.append((a, b, c, d, root))
    return tuple(candidates)


@lru_cache(maxsize=3)
def _word_equation_candidates(difficulty: int):
    settings = {
        1: ((3, 4, 5), range(20, 56, 5), range(10, 31, 5), (3, 25, 10)),
        2: ((4, 5, 6, 7), range(25, 71, 5), range(10, 41, 5), (4, 30, 15)),
        3: ((5, 6, 7, 8, 9), range(30, 91, 5), range(15, 51, 5), (5, 35, 20)),
    }
    coefficients, roots, constants, first = settings[difficulty]
    candidates = [first]
    candidates.extend(
        values
        for values in itertools.product(coefficients, roots, constants)
        if values != first
    )
    return tuple(candidates)


def equation_spec(problem_id: str) -> GeneratedProblemSpec:
    if problem_id in _GEMINI_SPECS:
        return _GEMINI_SPECS[problem_id]
    if generated_variant(problem_id) is not None:
        raise KeyError(problem_id)
    parsed = parse_generated_problem_id(problem_id)
    if parsed is None or parsed[0] not in {"equation", "word"}:
        raise KeyError(problem_id)
    kind, difficulty, sequence = parsed
    variant_sequence = generated_variant(problem_id) or sequence

    if kind == "word":
        # Word problems use ax+c=d; the b term is deliberately omitted.
        word_candidates = _word_equation_candidates(difficulty)
        a, root_value, c = word_candidates[
            (variant_sequence - 1) % len(word_candidates)
        ]
        root = Fraction(root_value)
        b = 0
        d = a * root.numerator + c
        objects = (
            ("տուփ", "տուփի"),
            ("խնձոր", "խնձորի"),
            ("գիրք", "գրքի"),
            ("տետր", "տետրի"),
        )
        object_name, object_genitive = objects[variant_sequence % len(objects)]
        instruction = (
            f"Կշեռքի ձախ նժարին դրված է {a} միատեսակ {object_name} և {c} "
            f"գրամանոց կշռաքար, իսկ աջ նժարին՝ {d} գրամանոց կշռաքար։ "
            "Կշեռքը հավասարակշռված է։ Կազմե՛ք հավասարումը և գտե՛ք մեկ "
            f"{object_genitive} զանգվածը։"
        )
        title = "Կշեռքի նոր խնդիր"
        requires_formulation = True
    else:
        candidates = _equation_candidates(difficulty)
        if not candidates:
            raise ValueError("No curated equation candidates")
        a, b, c, d, root = candidates[
            (variant_sequence - 1) % len(candidates)
        ]
        instruction = "Լուծե՛ք հավասարումը։"
        title = "Նոր հավասարում"
        requires_formulation = False

    left = _linear_expression(a, c)
    right = _linear_expression(b, d) if b else str(d)
    expression = f"{left}={right}"
    delta = d - c
    coefficient = a - b
    root_text = (
        str(root.numerator)
        if root.denominator == 1
        else f"{root.numerator}/{root.denominator}"
    )
    first_reduced = f"{a}x={_linear_expression(b, delta) if b else delta}"
    second_reduced = f"{coefficient}x={delta}"
    reasoning = [expression, first_reduced]
    if second_reduced != first_reduced:
        reasoning.append(second_reduced)
    reasoning.append(f"x={root_text}")
    verification = (
        f"{_numeric_side(a, root, c)}={_numeric_side(b, root, d) if b else d}"
    )
    action = (
        f"երկու կողմերին գումարել {abs(c)}"
        if c < 0
        else f"երկու կողմերից հանել {c}"
    )
    exercise = {
        "exercise_id": problem_id,
        "title_hy": title,
        "instruction_hy": instruction,
        "origin": "generated",
        "generator": "gemini" if generated_variant(problem_id) else "local",
        "problem_kind": "word_equation" if kind == "word" else "symbolic_equation",
        "learner_must_form_equation": requires_formulation,
        "difficulty": difficulty,
    }
    # In a word problem the equation itself is part of the private solution:
    # the learner must formulate it from the story.  Symbolic exercises expose
    # their equation because that is the stated task.
    if not requires_formulation:
        exercise["expression_latex"] = expression
    solution = {
        "exercise_id": problem_id,
        "answer_latex": f"x={root_text}",
        "answer_value": root_text,
        "equation_latex": expression,
        "reasoning": reasoning,
        "verification_latex": verification,
    }
    hints = {
        "exercise_id": problem_id,
        "levels": [
            (
                "Եթե մեկ տուփի զանգվածը x է, ինչպե՞ս կգրես ձախ նժարի "
                "ընդհանուր զանգվածը։"
                if requires_formulation
                else f"Ո՞ր գործողությամբ կարող ես նախ ազատվել {c:+d} հաստատունից։"
            ),
            f"Փորձիր {action}՝ հավասարման հավասարակշռությունը պահպանելով։",
            (
                f"Այժմ երկու կողմերից հանիր {b}x։"
                if b
                else f"{a}x={delta} հավասարումից ինչպե՞ս կմեկուսացնես x-ը։"
            ),
            f"{coefficient}x={delta} հավասարումից x-ը գտնելու համար ո՞ր թվին կբաժանես։",
            "Գտած արմատը տեղադրիր սկզբնական հավասարման երկու կողմերում։",
        ],
    }
    return GeneratedProblemSpec(
        "linear_equations_one_unknown",
        problem_id,
        sequence,
        difficulty,
        kind,
        _selector_label(sequence),
        exercise,
        solution,
        hints,
    )


def _signed(value: int, *, variable: str = "") -> str:
    magnitude = abs(value)
    coefficient = "" if variable and magnitude == 1 else str(magnitude)
    return ("+" if value >= 0 else "-") + coefficient + variable


def _polynomial_text(quadratic: int, linear: int, constant: int) -> str:
    first = "x^2" if quadratic == 1 else f"{quadratic}x^2"
    return f"{first}{_signed(linear, variable='x')}{_signed(constant)}"


def _binomial(a: int, b: int) -> str:
    first = "x" if a == 1 else f"{a}x"
    return f"{first}{_signed(b)}"


def polynomial_spec(problem_id: str) -> GeneratedProblemSpec:
    if problem_id in _GEMINI_SPECS:
        return _GEMINI_SPECS[problem_id]
    if generated_variant(problem_id) is not None:
        raise KeyError(problem_id)
    parsed = parse_generated_problem_id(problem_id)
    if parsed is None or parsed[0] not in {"polynomial", "polyeq"}:
        raise KeyError(problem_id)
    kind, difficulty, sequence = parsed
    variant_sequence = generated_variant(problem_id) or sequence
    coefficient_sets = [
        values
        for values in itertools.product(range(1, 4), (-7, -5, -3, 2, 4, 6), range(1, 4), (-6, -4, -2, 3, 5, 7))
        if values[1] * values[3] < 0
        and (values[0] > 1 or values[2] > 1)
        and not (values[0] == values[2] and values[1] == -values[3])
        and values[0] * values[3] + values[1] * values[2] != 0
    ]
    a, b, c, d = coefficient_sets[
        (variant_sequence - 1) % len(coefficient_sets)
    ]
    if difficulty == 1:
        a = c = 1
        easy_pairs = [(2, 4)]
        easy_pairs.extend(
            (left, right)
            for left in range(2, 14)
            for right in range(left + 1, 14)
            if (left, right) not in {(2, 4), (3, 6)}
        )
        b, d = easy_pairs[(variant_sequence - 1) % len(easy_pairs)]
    left_factor = _binomial(a, b)
    right_factor = _binomial(c, d)
    product = f"({left_factor})({right_factor})"
    quadratic = a * c
    middle_one = a * d
    middle_two = b * c
    constant = b * d
    linear = middle_one + middle_two
    quadratic_term = "x^2" if quadratic == 1 else f"{quadratic}x^2"
    expanded_terms = (
        f"{quadratic_term}{_signed(middle_one, variable='x')}"
        f"{_signed(middle_two, variable='x')}{_signed(constant)}"
    )
    combined = _polynomial_text(quadratic, linear, constant)

    if kind == "polyeq":
        root = 2 + ((variant_sequence - 1) % 7)
        right_value = linear * root + constant
        expression = f"{product}-{quadratic_term}={right_value}"
        reasoning = [
            expression,
            f"{expanded_terms}-{quadratic_term}={right_value}",
            f"{linear}x{_signed(constant)}={right_value}",
            f"{linear}x={right_value - constant}",
            f"x={root}",
        ]
        answer = f"x={root}"
        verification = (
            f"x={root}: ({a * root + b})({c * root + d})-"
            f"{quadratic}\\cdot{root}^2={right_value}"
        )
        instruction = "Լուծե՛ք հավասարումը՝ նախ բացելով փակագծերը։"
        problem_kind = "polynomial_equation"
    else:
        expression = product
        reasoning = [product, expanded_terms, combined]
        answer = combined
        x_value = 1
        verification = (
            f"x={x_value}: ({a * x_value + b})({c * x_value + d})="
            f"{quadratic * x_value * x_value + linear * x_value + constant}"
        )
        instruction = "Բացե՛ք փակագծերն ու բերե՛ք կատարյալ տեսքի։"
        problem_kind = "polynomial_expansion"

    exercise = {
        "exercise_id": problem_id,
        "title_hy": "Նոր բազմանդամային խնդիր",
        "instruction_hy": instruction,
        "expression_latex": expression,
        "origin": "generated",
        "generator": "gemini" if generated_variant(problem_id) else "local",
        "problem_kind": problem_kind,
        "difficulty": difficulty,
    }
    solution = {
        "exercise_id": problem_id,
        "answer_latex": answer,
        "reasoning": reasoning,
        "verification_latex": verification,
    }
    if kind == "polyeq":
        solution["answer_value"] = str(root)
    hints = {
        "exercise_id": problem_id,
        "levels": [
            "Առաջին փակագծի առաջին անդամը երկրորդ փակագծի ո՞ր անդամներով պետք է բազմապատկես։",
            "Այժմ առաջին փակագծի երկրորդ անդամը բազմապատկիր երկրորդ փակագծի երկու անդամներով։",
            "Չորս արտադրյալները գրելուց հետո ո՞ր անդամներն են նման։",
            (
                "Քառակուսային անդամները կրճատելուց հետո ի՞նչ գծային հավասարում է մնում։"
                if kind == "polyeq"
                else "Միավորիր միայն նույն տառային մաս ունեցող անդամները։"
            ),
        ],
        "curriculum_safe_fallback_hy": (
            "Սկսիր անդամ առ անդամ․ առաջին փակագծի առաջին անդամը երկրորդ "
            "փակագծի ո՞ր երկու անդամներով պետք է բազմապատկես։"
        ),
    }
    return GeneratedProblemSpec(
        "polynomial_multiplication",
        problem_id,
        sequence,
        difficulty,
        kind,
        _selector_label(sequence),
        exercise,
        solution,
        hints,
    )


def generated_spec(subject_id: str, problem_id: str) -> GeneratedProblemSpec:
    if subject_id == "prime_factorization":
        return prime_spec(problem_id)
    if subject_id == "linear_equations_one_unknown":
        return equation_spec(problem_id)
    if subject_id == "polynomial_multiplication":
        return polynomial_spec(problem_id)
    raise KeyError(subject_id)
