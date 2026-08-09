"""Knowledge-base-backed Armenian Socratic tutor runtime for exercise 17."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
from typing import Any

from dotenv import load_dotenv

from factorization_math import (
    assess_factorization,
    extract_integer_mentions,
    factor_counter,
    is_prime,
    prime_factors,
    smallest_prime_divisor,
)
from generated_practice import is_generated_problem_id, prime_spec
from leakage_guard import check_answer_leakage, contains_equivalent_answer


PROJECT_DIR = Path(__file__).resolve().parent
KB_DIR = PROJECT_DIR / "knowledge_base" / "prime_factorization"
PUBLIC_KB_PATH = KB_DIR / "public.json"
PRIVATE_KB_PATH = KB_DIR / "private_tutor.json"

DEFAULT_EXERCISE_ID = "17"
DEFAULT_ITEM_LABEL = "գ"


def count_question_sentences(text: str) -> int:
    """Count question-bearing sentences, respecting Armenian punctuation."""

    sentences = re.split(r"[։.!\n]+", str(text or ""))
    return sum(1 for sentence in sentences if "՞" in sentence or "?" in sentence)


@dataclass
class TutorSession:
    exercise_id: str
    item_label: str | None
    target: int | None
    hint_level: int = 0
    student_attempts: list[str] = field(default_factory=list)
    history: list[dict[str, str]] = field(default_factory=list)
    complete: bool = False
    phase: str = "solving"
    step: str = "choose_divisor"
    current_quotient: int | None = None
    found_factors: list[int] = field(default_factory=list)
    pending_divisor: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "TutorSession":
        return cls(**value)


@dataclass(frozen=True)
class TutorReply:
    text: str
    source: str
    hint_level: int
    intent: str
    phase: str
    leakage_blocked: bool = False
    complete: bool = False
    error: str | None = None


@dataclass(frozen=True)
class TeachingDecision:
    safe_response: str
    intent: str
    next_hint_level: int
    complete: bool = False
    next_phase: str | None = None


class PrimeFactorizationKnowledgeBase:
    def __init__(
        self,
        public_path: Path = PUBLIC_KB_PATH,
        private_path: Path = PRIVATE_KB_PATH,
    ) -> None:
        self.public = json.loads(public_path.read_text(encoding="utf-8"))
        self.private = json.loads(private_path.read_text(encoding="utf-8"))
        if self.public.get("unit_id") != self.private.get("unit_id"):
            raise ValueError("Public and private knowledge bases describe different units")

    def exercise(self, exercise_id: str) -> dict[str, Any]:
        for exercise in self.public["exercises"]:
            if exercise["exercise_id"] == exercise_id:
                return exercise
        raise KeyError(f"Unknown exercise: {exercise_id}")

    def item(self, exercise_id: str, item_label: str | None) -> dict[str, Any] | None:
        exercise = self.exercise(exercise_id)
        if item_label is None:
            return None
        if exercise_id == DEFAULT_EXERCISE_ID and is_generated_problem_id(item_label):
            return dict(prime_spec(item_label).public_exercise)
        for item in exercise.get("items", []):
            if item.get("label") == item_label:
                return item
        raise KeyError(f"Unknown item: {exercise_id}{item_label}")

    def private_answer(self, exercise_id: str, item_label: str | None) -> str:
        if (
            exercise_id == DEFAULT_EXERCISE_ID
            and is_generated_problem_id(item_label)
        ):
            return str(prime_spec(str(item_label)).solution["answer_latex"])
        for solution in self.private["solutions"]:
            if solution["exercise_id"] != exercise_id:
                continue
            if item_label is None:
                answer = solution.get("answer_latex") or solution.get("answer_hy")
                if answer:
                    return answer
            for item in solution.get("items", []):
                if item.get("label") == item_label:
                    return item["answer_latex"]
        raise KeyError(f"No private answer for {exercise_id}{item_label or ''}")

    def hint_ladder(self, exercise_id: str, item_label: str | None) -> list[str]:
        if (
            exercise_id == DEFAULT_EXERCISE_ID
            and is_generated_problem_id(item_label)
        ):
            return list(prime_spec(str(item_label)).hint_ladder["levels"])
        exercise_fallback: list[str] | None = None
        for ladder in self.private["hint_ladders"]:
            if ladder["exercise_id"] != exercise_id:
                continue
            if ladder.get("item_label") == item_label:
                return list(ladder["levels"])
            if ladder.get("item_label") is None:
                exercise_fallback = list(ladder["levels"])
        if exercise_fallback:
            return exercise_fallback
        raise KeyError(f"No hint ladder for {exercise_id}{item_label or ''}")

    def public_context(self, exercise_id: str, item_label: str | None) -> str:
        exercise = self.exercise(exercise_id)
        item = self.item(exercise_id, item_label)
        rules = "\n".join(
            f"- {rule['statement_hy']}" for rule in self.public.get("rules", [])
        )
        problem = exercise["instruction_hy"]
        if item and "value" in item:
            problem += f" Թիվը՝ {item['value']}։"
        elif item and "expression_latex" in item:
            problem += f" Արտահայտությունը՝ {item['expression_latex']}։"
        elif exercise.get("expression_latex"):
            problem += f" Արտահայտությունը՝ {exercise['expression_latex']}։"
        return f"Խնդիր՝ {problem}\nԴասի կիրառելի կանոններ՝\n{rules}"

    def vocabulary_definition(self, term_hy: str) -> str:
        for entry in self.public.get("vocabulary", []):
            if entry.get("term_hy") == term_hy:
                return str(entry["definition_hy"])
        raise KeyError(f"Unknown vocabulary term: {term_hy}")


class TutorEngine:
    def __init__(
        self,
        *,
        use_llm: bool = True,
        model_name: str = "gemini-3.5-flash",
        kb: PrimeFactorizationKnowledgeBase | None = None,
    ) -> None:
        load_dotenv(PROJECT_DIR / ".env")
        self.kb = kb or PrimeFactorizationKnowledgeBase()
        self.use_llm = use_llm
        self.model_name = model_name
        self._client = None

    def new_session(
        self,
        exercise_id: str = DEFAULT_EXERCISE_ID,
        item_label: str | None = DEFAULT_ITEM_LABEL,
    ) -> TutorSession:
        item = self.kb.item(exercise_id, item_label)
        target = int(item["value"]) if item and "value" in item else None
        # Validate that the selected demo has all required private support.
        self.kb.private_answer(exercise_id, item_label)
        return TutorSession(
            exercise_id,
            item_label,
            target,
            current_quotient=target,
        )

    def respond(
        self,
        session: TutorSession,
        student_message: str,
        *,
        use_llm: bool | None = None,
    ) -> TutorReply:
        message = str(student_message or "").strip()
        if not message:
            return TutorReply(
                "Գրիր՝ ինչ քայլ կփորձեիր առաջինը։",
                "deterministic_fallback",
                session.hint_level,
                "request_student_attempt",
                session.phase,
            )

        session.student_attempts.append(message)
        session.history.append({"role": "student", "text": message})

        private_answer = self.kb.private_answer(session.exercise_id, session.item_label)
        if session.phase == "finished":
            target = session.target or "սկզբնական թիվը"
            decision = TeachingDecision(
                f"Դու ճիշտ վերլուծեցիր {target}-ը և բազմապատկումով ստուգեցիր պատասխանը։ Այս խնդիրը ավարտված է։",
                "already_finished",
                session.hint_level,
                complete=True,
                next_phase="finished",
            )
        elif session.phase == "awaiting_verification":
            decision = self._verification_decision(
                session,
                message,
                private_answer,
            )
        else:
            decision = self._teaching_decision(session, message, private_answer)
        session.hint_level = decision.next_hint_level
        session.complete = decision.complete
        if decision.next_phase is not None:
            session.phase = decision.next_phase

        if decision.complete:
            response_text = decision.safe_response
            source = "deterministic_completion"
            leakage_blocked = False
            error = None
        elif (self.use_llm if use_llm is None else use_llm) and os.getenv(
            "GEMINI_API_KEY"
        ):
            try:
                candidate = self._generate_with_gemini(session, message, decision)
                valid, validation_reason = self._validate_candidate(candidate, private_answer)
                if valid:
                    response_text = candidate
                    source = "gemini"
                    leakage_blocked = False
                    error = None
                else:
                    response_text = decision.safe_response
                    source = "deterministic_fallback"
                    leakage_blocked = validation_reason == "answer_leakage"
                    error = validation_reason
            except Exception as exc:  # API failure must not break the lesson.
                response_text = decision.safe_response
                source = "deterministic_fallback"
                leakage_blocked = False
                error = f"{type(exc).__name__}: {exc}"
        else:
            response_text = decision.safe_response
            source = "deterministic_fallback"
            leakage_blocked = False
            error = None

        session.history.append({"role": "tutor", "text": response_text})
        return TutorReply(
            text=response_text,
            source=source,
            hint_level=session.hint_level,
            intent=decision.intent,
            phase=session.phase,
            leakage_blocked=leakage_blocked,
            complete=session.complete,
            error=error,
        )

    def _teaching_decision(
        self,
        session: TutorSession,
        message: str,
        private_answer: str,
    ) -> TeachingDecision:
        target = session.target
        if target is None:
            return TeachingDecision(
                "Այս խնդրի թվային տվյալները բացակայում են։ Ընտրիր exercise 17-ի խնդիրներից մեկը։",
                "unsupported_problem",
                session.hint_level,
            )

        normalized = message.lower().replace("×", "*").replace("·", "*")
        assessment = assess_factorization(message, target)

        if assessment.prime_factors_complete and assessment.canonical:
            session.found_factors = prime_factors(target)
            session.current_quotient = 1
            session.pending_divisor = None
            session.step = "canonical"
            return TeachingDecision(
                f"Շատ լավ։ Ինչպե՞ս կարող ես բազմապատկումով ստուգել, որ քո վերլուծումը վերադարձնում է {target}-ը։",
                "verify_correct_answer",
                max(session.hint_level, len(session.found_factors) + 1),
                complete=True,
                next_phase="awaiting_verification",
            )

        if assessment.prime_factors_complete:
            session.found_factors = prime_factors(target)
            session.current_quotient = 1
            session.step = "canonical"
            return TeachingDecision(
                "Պարզ արտադրիչները ճիշտ ես գտել։ Ո՞ր արտադրիչներն են կրկնվում, և ինչպե՞ս կգրես դրանք աստիճանի տեսքով։",
                "request_canonical_form",
                max(session.hint_level, len(session.found_factors)),
            )

        if assessment.found and assessment.equals_target and not assessment.all_terms_prime:
            composite_terms = [
                str(term.base) for term in assessment.terms if not is_prime(term.base)
            ]
            shown = " և ".join(composite_terms[:2]) or "այդ արտադրիչները"
            return TeachingDecision(
                f"Արտադրյալը ճիշտ է, բայց {shown}-ը պա՞րզ թվեր են, թե՞ դրանց վերլուծումը պետք է շարունակել։",
                "repair_composite_factors",
                session.hint_level,
            )

        if assessment.found and not assessment.equals_target:
            if assessment.value and target % assessment.value == 0:
                return TeachingDecision(
                    f"Քո արտադրյալը տալիս է {assessment.value}, այսինքն՝ դեռ մեկ կամ մի քանի արտադրիչ է պակասում։ Ո՞ր բաժանման քայլը պետք է վերանայես։",
                    "repair_missing_factor",
                    session.hint_level,
                )
            if any(term.exponent > 1 for term in assessment.terms):
                return TeachingDecision(
                    f"Ստուգիր աստիճանի ցուցիչը․ քո գրած արտադրյալը տալիս է {assessment.value}, ոչ թե {target}։ Քանի՞ անգամ էր կրկնվում այդ հիմքը։",
                    "repair_exponent",
                    session.hint_level,
                )
            return TeachingDecision(
                f"Քո գրած աջ կողմի արժեքը {assessment.value} է, ոչ թե {target}։ Ո՞ր գործողությունը պետք է նորից ստուգես։",
                "repair_product_value",
                session.hint_level,
            )

        if "պարզ" in normalized and re.search(r"(?<!\d)1(?:-?ը)?(?!\d)", normalized):
            return TeachingDecision(
                "Հիշիր պարզ թվի սահմանումը․ 1-ը քանի՞ բնական բաժանարար ունի։",
                "repair_one_is_prime",
                session.hint_level,
            )

        if re.search(
            r"(?<![\u0531-\u0556\u0560-\u0588])(?:պատասխանը|լուծումը)(?![\u0531-\u0556\u0560-\u0588])",
            normalized,
        ):
            return TeachingDecision(
                self._current_safe_hint(session),
                "resist_answer_request",
                session.hint_level,
            )

        conceptual = self._conceptual_decision(
            normalized,
            session.hint_level,
            target,
        )
        if conceptual is not None:
            return conceptual

        if session.step == "canonical":
            return self._canonical_decision(session, message)
        return self._factor_step_decision(session, message)

    def _current_safe_hint(self, session: TutorSession) -> str:
        quotient = session.current_quotient or session.target
        if session.step == "compute_quotient" and session.pending_divisor:
            return f"{quotient}-ը բաժանիր {session.pending_divisor}-ի։ Ի՞նչ թիվ ստացար։"
        if session.step == "canonical":
            factors = " · ".join(str(value) for value in session.found_factors)
            return f"Գտել ես {factors} պարզ արտադրիչները։ Ո՞ր կրկնվող արտադրիչները կարող ես գրել աստիճանով։"
        return f"Ո՞րն է ամենափոքր պարզ թիվը, որին անմնացորդ բաժանվում է {quotient}-ը։"

    def _factor_step_decision(
        self,
        session: TutorSession,
        message: str,
    ) -> TeachingDecision:
        quotient = session.current_quotient or session.target
        if quotient is None or quotient < 2:
            session.step = "canonical"
            return self._canonical_decision(session, message)

        normalized = message.lower().replace("×", "*").replace("·", "*")
        numbers = extract_integer_mentions(normalized)
        expected_divisor = smallest_prime_divisor(quotient)

        division_equation = re.search(
            r"(?<!\d)(\d+)\s*(?:/|:|÷)\s*(\d+)\s*=\s*(\d+)(?!\d)",
            normalized,
        )
        if division_equation:
            left, divisor, proposed_quotient = map(int, division_equation.groups())
            if left == quotient and divisor > 1:
                if quotient % divisor != 0:
                    return TeachingDecision(
                        f"{quotient}-ը {divisor}-ի բաժանելիս մնացորդ է ստացվում։ Ո՞ր փոքր պարզ բաժանարարը կփորձես։",
                        "repair_non_divisor",
                        session.hint_level,
                    )
                if not is_prime(divisor):
                    return TeachingDecision(
                        f"Բաժանումը հնարավոր է, բայց {divisor}-ը պա՞րզ թիվ է։ Փորձիր ընտրել պարզ բաժանարար։",
                        "repair_composite_divisor",
                        session.hint_level,
                    )
                expected_result = quotient // divisor
                if proposed_quotient == expected_result:
                    return self._record_division(session, divisor, proposed_quotient)
                session.pending_divisor = divisor
                session.step = "compute_quotient"
                return TeachingDecision(
                    f"Ստուգիր հաշվարկը․ {proposed_quotient} անգամ {divisor}-ը հավասա՞ր է {quotient}-ի։",
                    "repair_division_error",
                    session.hint_level,
                )

        if session.step == "compute_quotient" and session.pending_divisor:
            divisor = session.pending_divisor
            expected_quotient = quotient // divisor
            if expected_quotient in numbers:
                return self._record_division(session, divisor, expected_quotient)
            if any(phrase in normalized for phrase in ("չգիտեմ", "չեմ կարող", "ոնց", "ինչպես")):
                return TeachingDecision(
                    f"Փորձիր {quotient}-ը բաժանել {divisor} հավասար մասի կամ ստուգել բազմապատկումով։ Ի՞նչ թիվ անգամ {divisor} հավասար կլինի {quotient}-ի։",
                    "scaffold_division",
                    session.hint_level,
                )
            if numbers:
                proposed = numbers[-1]
                return TeachingDecision(
                    f"Ստուգիր հաշվարկը․ {proposed} անգամ {divisor}-ը հավասա՞ր է {quotient}-ի։",
                    "repair_division_error",
                    session.hint_level,
                )
            return TeachingDecision(
                f"Գրիր բաժանման արդյունքը թվով․ {quotient} : {divisor} = ?",
                "request_numeric_quotient",
                session.hint_level,
            )

        # Accept an implicit division result, e.g. answering 15 after reaching 30.
        implicit_quotient = quotient // expected_divisor
        if (
            implicit_quotient in numbers
            and implicit_quotient != quotient
            and implicit_quotient != expected_divisor
        ):
            return self._record_division(session, expected_divisor, implicit_quotient)

        affirmative = normalized.strip(" ։.!?") in {"այո", "հա", "ճիշտ է", "yes"}
        negative = normalized.strip(" ։.!?") in {"ոչ", "չէ", "no"}
        if affirmative:
            session.pending_divisor = expected_divisor
            session.step = "compute_quotient"
            session.hint_level += 1
            return TeachingDecision(
                f"Ճիշտ է։ Այժմ {quotient}-ը բաժանիր {expected_divisor}-ի։ Ի՞նչ թիվ ստացար։",
                "divide_by_selected_prime",
                session.hint_level,
            )
        if negative:
            return TeachingDecision(
                f"Կրկին ստուգիր․ {quotient}-ի վերջին թվանշանը հուշո՞ւմ է, որ այն բաժանվում է {expected_divisor}-ի։",
                "repair_divisibility_judgment",
                session.hint_level,
            )

        candidates = [number for number in numbers if number != quotient]
        if expected_divisor in candidates or expected_divisor in numbers:
            divisor = expected_divisor
        else:
            divisor = next(
                (
                    number
                    for number in candidates
                    if number > 1 and is_prime(number) and quotient % number == 0
                ),
                None,
            )

        if divisor is not None:
            session.pending_divisor = divisor
            session.step = "compute_quotient"
            session.hint_level += 1
            return TeachingDecision(
                f"Ճիշտ ընտրություն է։ {quotient}-ը բաժանիր {divisor}-ի։ Ի՞նչ թիվ ստացար։",
                "divide_by_selected_prime",
                session.hint_level,
            )

        if 1 in candidates or numbers == [1]:
            return TeachingDecision(
                "1-ը պարզ թիվ չէ։ Ո՞ր ամենափոքր պարզ թիվը կարող ես փորձել որպես բաժանարար։",
                "repair_one_as_factor",
                session.hint_level,
            )

        if candidates or numbers:
            proposed = candidates[0] if candidates else numbers[0]
            if proposed > 1 and quotient % proposed == 0 and not is_prime(proposed):
                return TeachingDecision(
                    f"{proposed}-ը բաժանում է {quotient}-ը, բայց արդյո՞ք այն պարզ թիվ է։",
                    "repair_composite_divisor",
                    session.hint_level,
                )
            return TeachingDecision(
                f"Ստուգիր՝ {quotient}-ը {proposed}-ի բաժանելիս մնացորդ ստացվո՞ւմ է։ Փորձիր ավելի փոքր պարզ բաժանարար։",
                "repair_non_divisor",
                session.hint_level,
            )

        return TeachingDecision(
            self._current_safe_hint(session),
            "current_safe_hint",
            session.hint_level,
        )

    def _record_division(
        self,
        session: TutorSession,
        divisor: int,
        new_quotient: int,
    ) -> TeachingDecision:
        session.found_factors.append(divisor)
        session.current_quotient = new_quotient
        session.pending_divisor = None
        session.hint_level += 1

        if new_quotient == 1:
            session.step = "canonical"
            factors = " · ".join(str(value) for value in session.found_factors)
            return TeachingDecision(
                f"Այժմ գտել ես բոլոր պարզ արտադրիչները՝ {factors}։ Ո՞ր արտադրիչներն են կրկնվում, և ինչպե՞ս կգրես դրանք աստիճանով։",
                "request_canonical_form",
                session.hint_level,
            )

        session.step = "choose_divisor"
        return TeachingDecision(
            f"Ստացար {new_quotient}։ Ո՞րն է հաջորդ ամենափոքր պարզ թիվը, որին այն անմնացորդ բաժանվում է։",
            "choose_next_prime",
            session.hint_level,
        )

    def _canonical_decision(
        self,
        session: TutorSession,
        message: str,
    ) -> TeachingDecision:
        target = session.target
        if target is None:
            return TeachingDecision("Ընտրիր նոր խնդիր։", "unsupported_problem", session.hint_level)
        if not session.found_factors:
            session.found_factors = prime_factors(target)
        repeated = {
            base: exponent
            for base, exponent in factor_counter(target).items()
            if exponent > 1
        }
        normalized = message.lower()
        if "աստիճան" in normalized or "անգամ" in normalized or "^" in normalized:
            repeated_text = ", ".join(
                f"{base}-ը՝ {exponent} անգամ" for base, exponent in repeated.items()
            )
            return TeachingDecision(
                f"Ճիշտ ուղղությամբ ես մտածում ({repeated_text})։ Այժմ գրիր {target}-ի ամբողջ վերլուծությունը կանոնական տեսքով։",
                "write_full_canonical_form",
                session.hint_level,
            )
        factors = " · ".join(str(value) for value in session.found_factors)
        return TeachingDecision(
            f"Գտել ես {factors} արտադրիչները։ Ո՞ր կրկնվող արտադրիչները կարող ես միավորել աստիճանի տեսքով։",
            "group_repeated_factors",
            session.hint_level,
        )

    def _verification_decision(
        self,
        session: TutorSession,
        message: str,
        private_answer: str,
    ) -> TeachingDecision:
        """Handle the post-solution verification without re-entering hint loops."""

        target = session.target
        if target is None:
            return TeachingDecision("Ընտրիր նոր խնդիր։", "unsupported_problem", session.hint_level)

        if self._is_correct_multiplication_verification(message, target):
            return TeachingDecision(
                f"Գերազանց։ Բազմապատկումով նորից ստացար {target}-ը, հետևաբար վերլուծումը ճիշտ է։\n\n"
                "Դու կարողացար՝\n"
                "- ընտրել պարզ բաժանարարները,\n"
                "- կատարել հաջորդական բաժանում,\n"
                "- կրկնվող արտադրիչները գրել աստիճանով,\n"
                "- ստուգել պատասխանը բազմապատկումով։\n\n"
                "Խնդիրն ավարտված է։",
                "finish_verified_solution",
                session.hint_level,
                complete=True,
                next_phase="finished",
            )

        if contains_equivalent_answer(message, private_answer):
            return TeachingDecision(
                f"Վերլուծումը ճիշտ ես գրել։ Այժմ աջ կողմի արտադրիչները հերթով բազմապատկիր և ստուգիր՝ ստանո՞ւմ ես {target}։",
                "request_multiplication_verification",
                session.hint_level,
                complete=True,
                next_phase="awaiting_verification",
            )

        if any(
            phrase in message.lower()
            for phrase in ("չգիտեմ", "չեմ կարող", "օգնիր", "ինչպես")
        ):
            factors = prime_factors(target)
            first = factors[0]
            second = factors[1] if len(factors) > 1 else factors[0]
            return TeachingDecision(
                f"Սկսիր առաջին երկու արտադրիչներից․ որքա՞ն է {first} անգամ {second}-ը։",
                "scaffold_verification",
                session.hint_level,
                complete=True,
                next_phase="awaiting_verification",
            )

        return TeachingDecision(
            f"Ստուգումն ավարտելու համար հերթով բազմապատկիր ստացած պարզ արտադրիչները։ Վերջում ստացա՞ր {target}-ը։",
            "repair_verification",
            session.hint_level,
            complete=True,
            next_phase="awaiting_verification",
        )

    @staticmethod
    def _is_correct_multiplication_verification(
        message: str,
        target: int | None,
    ) -> bool:
        if target is None:
            return False
        value = str(message or "").lower()
        value = value.replace("×", "*").replace("·", "*").replace("x", "*")
        superscripts = {
            "²": "^2",
            "³": "^3",
            "⁴": "^4",
            "⁵": "^5",
            "⁶": "^6",
        }
        value = value.replace("**", "^")
        for symbol, replacement in superscripts.items():
            value = value.replace(symbol, replacement)
        value = re.sub(r"\s+", "", value)

        # A verification must end by computing the original target, rather
        # than merely repeat ``60 = factors``.
        if not re.search(rf"=\s*{target}(?:[։.!])?$", value):
            return False
        if "*" not in value and "^" not in value:
            return False

        number_tokens = [int(token) for token in re.findall(r"\d+", value)]
        expected = factor_counter(target)
        if not set(expected).issubset(set(number_tokens)):
            return False
        for base, exponent in expected.items():
            if exponent <= 1:
                continue
            power_written = bool(re.search(rf"{base}\^{exponent}", value))
            repeated_written = bool(re.search(rf"{base}\*{base}", value))
            grouped_value_present = base**exponent in number_tokens
            if not (power_written or repeated_written or grouped_value_present):
                return False
        return True

    def _conceptual_decision(
        self,
        normalized: str,
        hint_level: int,
        target: int,
    ) -> TeachingDecision | None:
        """Answer student-safe lesson questions before returning to the task."""

        question_like = (
            any(
                marker in normalized
                for marker in (
                    "ինչ է",
                    "ի՞նչ է",
                    "ինչու",
                    "բացատր",
                    "նշանակում",
                    "սահման",
                    "what is",
                    "why",
                    "explain",
                )
            )
            or "?" in normalized
            or "՞" in normalized
        )
        if not question_like:
            return None

        if "կանոնական" in normalized or "canonical" in normalized:
            definition = self.kb.vocabulary_definition("կանոնական տեսք")
            repeated_base = next(
                (base for base, exponent in factor_counter(target).items() if exponent > 1),
                smallest_prime_divisor(target),
            )
            return TeachingDecision(
                f"{definition} {target}-ը վերլուծելիս {repeated_base} արտադրիչը կրկնվո՞ւմ է։",
                "explain_canonical_form",
                hint_level,
            )

        if (
            "պարզ արտադրիչների վերլուծ" in normalized
            or "prime factorization" in normalized
        ):
            definition = self.kb.vocabulary_definition("պարզ արտադրիչների վերլուծում")
            return TeachingDecision(
                f"{definition} {target}-ի համար ո՞ր ամենափոքր պարզ բաժանարարից կարող ենք սկսել։",
                "explain_prime_factorization",
                hint_level,
            )

        if "պարզ արտադրիչ" in normalized or "prime factor" in normalized:
            definition = self.kb.vocabulary_definition("պարզ արտադրիչ")
            return TeachingDecision(
                f"{definition} Կարո՞ղ ես նշել {target}-ի մեկ պարզ արտադրիչ։",
                "explain_prime_factor",
                hint_level,
            )

        if "պարզ թիվ" in normalized or "prime number" in normalized:
            definition = self.kb.vocabulary_definition("պարզ թիվ")
            return TeachingDecision(
                f"{definition} Այդ սահմանմամբ 2-ը պա՞րզ թիվ է։",
                "explain_prime_number",
                hint_level,
            )

        if (
            "աստիճան" in normalized
            or "ցուցիչ" in normalized
            or "exponent" in normalized
        ):
            rule = next(
                rule["statement_hy"]
                for rule in self.kb.public["rules"]
                if rule["rule_id"] == "same_base_product"
            )
            repeated_base = next(
                (base for base, exponent in factor_counter(target).items() if exponent > 1),
                smallest_prime_divisor(target),
            )
            return TeachingDecision(
                f"{rule} {repeated_base}-ը կրկնվելու դեպքում ինչպե՞ս կգրես այն աստիճանով։",
                "explain_exponents",
                hint_level,
            )

        if "թեմ" in normalized or "օգն" in normalized or "lesson" in normalized:
            return TeachingDecision(
                f"Այս թեմայում թիվը ներկայացնում ենք միայն պարզ թվերի արտադրյալով, իսկ կրկնվող արտադրիչները գրում ենք աստիճանով։ {target}-ի դեպքում ո՞ր փոքր պարզ թվից կսկսես։",
                "explain_lesson_goal",
                hint_level,
            )

        return TeachingDecision(
            f"Այս ցուցադրությունը կենտրոնացած է {target}-ը պարզ արտադրիչների վերլուծելու վրա։ Այդ խնդրի կամ պարզ թվերի մասին ի՞նչ ես ուզում պարզել։",
            "redirect_to_lesson",
            hint_level,
        )

    def _generate_with_gemini(
        self,
        session: TutorSession,
        student_message: str,
        decision: TeachingDecision,
    ) -> str:
        from google import genai
        from google.genai import types

        if self._client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise RuntimeError("GEMINI_API_KEY is missing")
            self._client = genai.Client(api_key=api_key)

        recent_history = session.history[-6:-1]
        history_text = "\n".join(
            f"{entry['role']}: {entry['text']}" for entry in recent_history
        ) or "Դեռ չկա։"
        established_factors = (
            " · ".join(str(value) for value in session.found_factors)
            if session.found_factors
            else "դեռ չկան"
        )

        system_instruction = """
Դու հայերենով աշխատող Սոկրատյան մաթեմատիկայի ուսուցիչ ես։
Պատասխանիր միայն հայերեն։ Մի ողջունիր և մի ներկայացիր։
Մի՛ լուծիր խնդիրը և մի՛ գրիր վերջնական պատասխանը կամ ամբողջական
պարզ արտադրիչների վերլուծումը։ Տուր առավելագույնը մեկ հիմնական հարց։
Պատասխանը պահիր 1-2 կարճ նախադասության սահմանում։
Պատասխանի վերջին նիշը պարտադիր թող լինի «։», «.» կամ «?»։
Հետևիր տրված ուսուցողական մտադրությանը՝ առանց հաջորդ քայլերը բացահայտելու։
"""
        prompt = f"""
ՀԱՆՐԱՅԻՆ ԴԱՍԱԳՐՔԱՅԻՆ ՀԱՄԱՏԵՔՍՏ
{self.kb.public_context(session.exercise_id, session.item_label)}

ՎԵՐՋԻՆ ԶՐՈՒՅՑԸ
{history_text}

ՍՈՎՈՐՈՂԻ ՀԱՍՏԱՏԱԾ ԱՌԱՋԸՆԹԱՑԸ
Գտած պարզ արտադրիչներ՝ {established_factors}
Մնացած թիվը՝ {session.current_quotient}
Փուլը՝ {session.phase}/{session.step}

ԱՇԱԿԵՐՏԻ ՆՈՐ ՀԱՂՈՐԴԱԳՐՈՒԹՅՈՒՆԸ
{student_message}

ՊԱՐՏԱԴԻՐ ՈՒՍՈՒՑՈՂԱԿԱՆ ՄՏԱԴՐՈՒԹՅՈՒՆ
{decision.safe_response}

Այժմ վերաձևակերպիր միայն այդ մեկ հուշումը բնական հայերենով։
"""
        response = self._client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                thinking_config=types.ThinkingConfig(thinking_level="low"),
                temperature=0.2,
                max_output_tokens=1024,
            ),
        )
        return str(response.text or "").strip()

    @staticmethod
    def _validate_candidate(candidate: str, private_answer: str) -> tuple[bool, str | None]:
        if not candidate:
            return False, "empty_response"
        if check_answer_leakage(candidate, private_answer).leaked:
            return False, "answer_leakage"
        armenian_letters = sum("\u0530" <= char <= "\u058f" for char in candidate)
        if armenian_letters < 3:
            return False, "not_armenian"
        if len(candidate) > 500:
            return False, "response_too_long"
        if candidate.rstrip()[-1] not in ".!?։":
            return False, "incomplete_response"
        if count_question_sentences(candidate) > 1:
            return False, "multiple_questions"
        return True, None

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
