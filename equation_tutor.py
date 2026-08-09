"""Deterministic Armenian Socratic tutor for one-unknown linear equations."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
from fractions import Fraction
import json
import os
from pathlib import Path
import re
from typing import Any

from dotenv import load_dotenv

from generated_practice import equation_spec, is_generated_problem_id
from tutor_engine import count_question_sentences


PROJECT_DIR = Path(__file__).resolve().parent


@dataclass
class EquationSession:
    exercise_id: str
    item_label: str
    expression: str
    hint_level: int = 0
    step_index: int = 0
    student_attempts: list[str] = field(default_factory=list)
    history: list[dict[str, str]] = field(default_factory=list)
    complete: bool = False
    phase: str = "solving"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "EquationSession":
        if not isinstance(value, dict):
            raise TypeError("Equation session must be a dictionary")
        return cls(
            exercise_id=str(value["exercise_id"]),
            item_label=str(value["item_label"]),
            expression=str(value["expression"]),
            hint_level=max(0, int(value.get("hint_level", 0))),
            step_index=max(0, int(value.get("step_index", 0))),
            student_attempts=list(value.get("student_attempts", [])),
            history=list(value.get("history", [])),
            complete=bool(value.get("complete", False)),
            phase=str(value.get("phase", "solving")),
        )


@dataclass(frozen=True)
class EquationReply:
    text: str
    source: str
    hint_level: int
    intent: str
    phase: str
    leakage_blocked: bool = False
    complete: bool = False
    error: str | None = None


@dataclass(frozen=True)
class EquationDecision:
    safe_response: str
    intent: str
    next_hint_level: int
    next_step_index: int
    next_phase: str | None = None
    complete: bool = False


class EquationKnowledgeBase:
    def __init__(self, public_path: Path, private_path: Path) -> None:
        self.public = json.loads(public_path.read_text(encoding="utf-8"))
        self.private = json.loads(private_path.read_text(encoding="utf-8"))
        if self.public.get("unit_id") != self.private.get("unit_id"):
            raise ValueError("Public and private equation packs describe different units")
        self._exercises = {
            str(item["exercise_id"]): item
            for item in self.public.get("exercises", [])
        }
        self._solutions = {
            str(item["exercise_id"]): item
            for item in self.private.get("solutions", [])
        }
        self._hints = {
            str(item["exercise_id"]): list(item["levels"])
            for item in self.private.get("hint_ladders", [])
        }
        practice_ids = list(
            self.public.get("practice_set", {}).get("exercise_ids", [])
        )
        if not practice_ids:
            raise ValueError("Equation knowledge pack has no practice exercises")
        for exercise_id in practice_ids:
            if exercise_id not in self._exercises:
                raise ValueError(f"Missing public equation exercise: {exercise_id}")
            if exercise_id not in self._solutions:
                raise ValueError(f"Missing private equation solution: {exercise_id}")
            if exercise_id not in self._hints:
                raise ValueError(f"Missing equation hint ladder: {exercise_id}")
        self.practice_ids = [str(value) for value in practice_ids]

    def exercise(self, exercise_id: str) -> dict[str, Any]:
        if is_generated_problem_id(exercise_id):
            return dict(equation_spec(exercise_id).public_exercise)
        try:
            return self._exercises[exercise_id]
        except KeyError as exc:
            raise KeyError(f"Unknown equation exercise: {exercise_id}") from exc

    def solution(self, exercise_id: str) -> dict[str, Any]:
        if is_generated_problem_id(exercise_id):
            return dict(equation_spec(exercise_id).solution)
        try:
            return self._solutions[exercise_id]
        except KeyError as exc:
            raise KeyError(f"No private equation solution: {exercise_id}") from exc

    def hints(self, exercise_id: str) -> list[str]:
        if is_generated_problem_id(exercise_id):
            return list(equation_spec(exercise_id).hint_ladder["levels"])
        return list(self._hints[exercise_id])

    def requires_equation_formulation(self, exercise_id: str) -> bool:
        return bool(
            self.exercise(exercise_id).get("learner_must_form_equation", False)
            or exercise_id == "apple_scales"
        )

    def public_context(self, exercise_id: str) -> str:
        exercise = self.exercise(exercise_id)
        rules = "\n".join(
            f"- {rule['statement_hy']}"
            for rule in self.public.get("rules", [])
        )
        expression = (
            ""
            if self.requires_equation_formulation(exercise_id)
            else exercise.get("expression_latex", "")
        )
        expression_line = f"Արտահայտություն՝ {expression}\n" if expression else ""
        return (
            f"Խնդիր՝ {exercise['instruction_hy']}\n"
            f"{expression_line}"
            f"Հանրային կանոններ՝\n{rules}"
        )

    def definition(self, term_id: str) -> str:
        for entry in self.public.get("vocabulary", []):
            if entry.get("term_id") == term_id:
                return str(entry["definition_hy"])
        raise KeyError(term_id)


class EquationTutorEngine:
    def __init__(
        self,
        kb: EquationKnowledgeBase,
        *,
        use_llm: bool = True,
        model_name: str = "gemini-3.5-flash",
    ) -> None:
        load_dotenv(PROJECT_DIR / ".env")
        self.kb = kb
        self.use_llm = use_llm
        self.model_name = model_name
        self._client = None

    def new_session(
        self,
        exercise_id: str,
        item_label: str,
    ) -> EquationSession:
        exercise = self.kb.exercise(item_label)
        self.kb.solution(item_label)
        return EquationSession(
            exercise_id=exercise_id,
            item_label=item_label,
            expression=(
                ""
                if self.kb.requires_equation_formulation(item_label)
                else str(exercise.get("expression_latex", ""))
            ),
        )

    def respond(
        self,
        session: EquationSession,
        student_message: str,
        *,
        use_llm: bool | None = None,
    ) -> EquationReply:
        message = str(student_message or "").strip()
        if not message:
            return EquationReply(
                "Գրիր քո առաջին ձևափոխությունը կամ հարցրու՝ ինչից սկսել։",
                "deterministic_fallback",
                session.hint_level,
                "request_student_attempt",
                session.phase,
            )

        session.student_attempts.append(message)
        session.history.append({"role": "student", "text": message})
        decision = self._decision(session, message)
        session.hint_level = decision.next_hint_level
        session.step_index = decision.next_step_index
        if decision.next_phase is not None:
            session.phase = decision.next_phase
        session.complete = decision.complete

        if decision.complete:
            text = decision.safe_response
            source = "deterministic_completion"
            leakage_blocked = False
            error = None
        elif (self.use_llm if use_llm is None else use_llm) and os.getenv(
            "GEMINI_API_KEY"
        ):
            try:
                candidate = self._generate_with_gemini(session, message, decision)
                solution = self.kb.solution(session.item_label)
                learner_has_equation = any(
                    self._contains_solution_equation(attempt, solution)
                    for attempt in session.student_attempts
                )
                valid, reason = self._validate_candidate(
                    candidate,
                    solution,
                    forbid_solution_equation=(
                        self.kb.requires_equation_formulation(session.item_label)
                        and not learner_has_equation
                    ),
                )
                if valid:
                    text = candidate
                    source = "gemini"
                    leakage_blocked = False
                    error = None
                else:
                    text = decision.safe_response
                    source = "deterministic_fallback"
                    leakage_blocked = reason in {
                        "answer_leakage",
                        "equation_leakage",
                    }
                    error = reason
            except Exception as exc:
                text = decision.safe_response
                source = "deterministic_fallback"
                leakage_blocked = False
                error = f"{type(exc).__name__}: {exc}"
        else:
            text = decision.safe_response
            source = "deterministic_fallback"
            leakage_blocked = False
            error = None

        session.history.append({"role": "tutor", "text": text})
        return EquationReply(
            text,
            source,
            session.hint_level,
            decision.intent,
            session.phase,
            leakage_blocked,
            session.complete,
            error,
        )

    def _decision(self, session: EquationSession, message: str) -> EquationDecision:
        normalized_words = self._normalize_words(message)
        solution = self.kb.solution(session.item_label)
        hints = self.kb.hints(session.item_label)

        if session.phase == "finished":
            return EquationDecision(
                "Արմատը ճիշտ է և սկզբնական հավասարման մեջ ստուգված է։ Խնդիրն ավարտված է։",
                "already_finished",
                session.hint_level,
                session.step_index,
                "finished",
                True,
            )

        if self._asks_for_answer(normalized_words):
            return EquationDecision(
                "Պատրաստի արմատը չեմ տա։ Ո՞ր նույն գործողությունը կարող ես կատարել հավասարման երկու կողմում հաջորդը։",
                "resist_answer_request",
                min(session.hint_level + 1, len(hints) - 1),
                session.step_index,
            )

        conceptual = self._conceptual_decision(
            session,
            normalized_words,
        )
        if conceptual is not None:
            return conceptual

        if session.phase == "awaiting_verification":
            if self._verification_is_correct(message, solution):
                return EquationDecision(
                    "Ճիշտ է․ տեղադրելուց հետո ձախ և աջ մասերը հավասար են։ Խնդիրն ավարտված է։",
                    "finish_verified_solution",
                    session.hint_level,
                    session.step_index,
                    "finished",
                    True,
                )
            return EquationDecision(
                "Արմատը տեղադրիր հենց սկզբնական հավասարման երկու կողմերում և առանձին հաշվիր դրանց արժեքները։ Ի՞նչ հավասար թվեր ստացար։",
                "request_solution_verification",
                session.hint_level,
                session.step_index,
                "awaiting_verification",
            )

        proposed_root = self._extract_x_value(message)
        if proposed_root is not None:
            expected = Fraction(str(solution["answer_value"]))
            if proposed_root == expected:
                return EquationDecision(
                    "Քո ստացած արմատը տեղադրիր սկզբնական հավասարման մեջ։ Ձախ և աջ մասերը նույն թվի՞ն են հավասարվում։",
                    "verify_correct_root",
                    len(hints) - 1,
                    len(solution["reasoning"]) - 1,
                    "awaiting_verification",
                )
            return EquationDecision(
                "Ստացված արժեքը սկզբնական հավասարման մեջ տեղադրելիս երկու կողմերը չեն հավասարվում։ Ո՞ր նախորդ ձևափոխության ժամանակ կարող էր նշանը կամ բաժանումը սխալվել։",
                "repair_wrong_root",
                min(session.hint_level + 1, len(hints) - 1),
                session.step_index,
            )

        reasoning = [self._normalize_equation(value) for value in solution["reasoning"]]
        attempt = self._normalize_equation(message)
        if attempt in reasoning[:-1]:
            index = reasoning.index(attempt)
            if self.kb.requires_equation_formulation(session.item_label) and index == 0:
                next_hint = min(2, len(hints) - 1)
            elif index == 0:
                next_hint = 0
            else:
                next_hint = min(index, len(hints) - 1)
            return EquationDecision(
                hints[next_hint],
                "accept_equivalent_step",
                next_hint,
                max(session.step_index, index),
            )

        if "=" in message and "x" in message.lower():
            return EquationDecision(
                "Այս ձևափոխությունը դեռ համարժեք չէ սկզբնական հավասարմանը։ Ի՞նչ նույն գործողություն պետք է կատարես երկու կողմում։",
                "repair_invalid_transformation",
                min(session.hint_level + 1, len(hints) - 1),
                session.step_index,
            )

        hint_index = min(max(session.hint_level, session.step_index), len(hints) - 1)
        return EquationDecision(
            hints[hint_index],
            "give_next_equation_hint",
            hint_index,
            session.step_index,
        )

    def _conceptual_decision(
        self,
        session: EquationSession,
        normalized: str,
    ) -> EquationDecision | None:
        if "ինչ է հավասարման արմատ" in normalized or "ինչ է արմատ" in normalized:
            definition = self.kb.definition("equation_root")
            return EquationDecision(
                f"{definition} Քո հավասարման դեպքում ինչպե՞ս կստուգես թեկնածու արժեքը։",
                "explain_equation_root",
                session.hint_level,
                session.step_index,
            )
        if "ինչ է հավասարում" in normalized or "բացատրիր հավասարում" in normalized:
            definition = self.kb.definition("equation")
            return EquationDecision(
                f"{definition} Տրված խնդրում ո՞ր երկու արտահայտությունները պետք է հավասարեցնես։",
                "explain_equation",
                session.hint_level,
                session.step_index,
            )
        if "տեսություն" in normalized or "կանոն" in normalized:
            rule = self.kb.public["rules"][0]["statement_hy"]
            return EquationDecision(
                f"{rule} Հաջորդ քայլում ո՞ր գործողությունը կկատարես երկու կողմում։",
                "explain_balance_rule",
                session.hint_level,
                session.step_index,
            )
        return None

    @staticmethod
    def _asks_for_answer(normalized: str) -> bool:
        answer_words = (
            "ասա պատասխանը",
            "ասա լուծումը",
            "տուր պատասխանը",
            "վերջնական պատասխանը",
            "solve it",
            "answer",
        )
        return any(value in normalized for value in answer_words)

    @staticmethod
    def _normalize_words(text: str) -> str:
        value = str(text or "").lower().replace("՞", "").replace("’", "'")
        return " ".join(re.sub(r"[^0-9a-zա-ֆև\s]", " ", value).split())

    @staticmethod
    def _normalize_equation(text: str) -> str:
        value = str(text or "").lower()
        value = value.replace("−", "-").replace("–", "-")
        value = value.replace("\\cdot", "*").replace("·", "*").replace("×", "*")
        value = value.replace("\\implies", "=>").replace("⇒", "=>")
        value = re.sub(
            r"(\d+)\\frac\{(\d+)\}\{(\d+)\}",
            r"(\1+\2/\3)",
            value,
        )
        value = re.sub(
            r"\\frac\{([-+]?\d+)\}\{(\d+)\}",
            r"(\1/\2)",
            value,
        )
        value = value.replace(" ", "").replace("{", "").replace("}", "")
        return value.strip("։.!?")

    @staticmethod
    def _linear_side(value: str) -> tuple[Fraction, Fraction] | None:
        """Parse a small linear expression as (x coefficient, constant)."""

        expression = str(value or "").replace("(x)", "x").replace("*x", "x")
        expression = re.sub(
            r"x\*([-+]?\d+(?:\.\d+|/\d+)?)",
            r"\1x",
            expression,
        )
        expression = expression.strip("()")
        if not expression:
            return None
        terms = re.findall(r"[+-]?[^+-]+", expression)
        if not terms or "".join(terms) != expression:
            return None
        coefficient = Fraction(0)
        constant = Fraction(0)
        try:
            for term in terms:
                if term.endswith("x"):
                    raw = term[:-1]
                    if raw in {"", "+"}:
                        coefficient += 1
                    elif raw == "-":
                        coefficient -= 1
                    else:
                        coefficient += Fraction(raw.strip("()"))
                else:
                    constant += Fraction(term.strip("()"))
        except (ValueError, ZeroDivisionError):
            return None
        return coefficient, constant

    @classmethod
    def _linear_equations(
        cls,
        text: str,
    ) -> list[tuple[Fraction, Fraction]]:
        normalized = cls._normalize_equation(text)
        equations = []
        for match in re.finditer(
            r"(?<![0-9a-z])([-+0-9x*/.()]+)=([-+0-9x*/.()]+)",
            normalized,
        ):
            left = cls._linear_side(match.group(1))
            right = cls._linear_side(match.group(2))
            if left is None or right is None:
                continue
            signature = (left[0] - right[0], left[1] - right[1])
            if signature != (0, 0):
                equations.append(signature)
        return equations

    @classmethod
    def _contains_solution_equation(
        cls,
        text: str,
        solution: dict[str, Any],
    ) -> bool:
        expected_equations = cls._linear_equations(
            str(solution.get("equation_latex", ""))
        )
        candidate_equations = cls._linear_equations(text)
        for expected_a, expected_b in expected_equations:
            for candidate_a, candidate_b in candidate_equations:
                if expected_a * candidate_b == candidate_a * expected_b:
                    return True
        return False

    @classmethod
    def _extract_x_value(cls, text: str) -> Fraction | None:
        normalized = cls._normalize_equation(text)
        match = re.search(
            r"(?<![0-9-])x=\(?([-+]?\d+(?:\.\d+|/\d+)?)\)?$",
            normalized,
        )
        if not match:
            mixed = re.search(
                r"(?<![0-9-])x=\((\d+)\+(\d+)/(\d+)\)$",
                normalized,
            )
            if not mixed:
                return None
            whole, numerator, denominator = map(int, mixed.groups())
            return Fraction(whole * denominator + numerator, denominator)
        try:
            return Fraction(match.group(1))
        except (ValueError, ZeroDivisionError):
            return None

    @classmethod
    def _verification_is_correct(
        cls,
        message: str,
        solution: dict[str, Any],
    ) -> bool:
        expected = cls._normalize_equation(solution["verification_latex"])
        attempt = cls._normalize_equation(message)
        if attempt == expected:
            return True
        expected_numbers = set(re.findall(r"\d+", expected))
        attempt_numbers = set(re.findall(r"\d+", attempt))
        answer_numbers = set(re.findall(r"\d+", str(solution["answer_value"])))
        if not answer_numbers.issubset(attempt_numbers):
            return False
        if len(expected_numbers & attempt_numbers) < min(3, len(expected_numbers)):
            return False
        prepared = cls._prepare_numeric_equation(attempt)
        if prepared is None:
            return False
        left, right = prepared
        try:
            return cls._safe_fraction_eval(left) == cls._safe_fraction_eval(right)
        except (ValueError, ZeroDivisionError, SyntaxError):
            return False

    @staticmethod
    def _prepare_numeric_equation(value: str) -> tuple[str, str] | None:
        value = re.sub(r"\\frac(\d+)(\d+)", r"(\1/\2)", value)
        if value.count("=") != 1 or "x" in value:
            return None
        left, right = value.split("=", 1)
        if not left or not right:
            return None
        if not re.fullmatch(r"[0-9+\-*/().]+", left + right):
            return None
        return left, right

    @classmethod
    def _safe_fraction_eval(cls, expression: str) -> Fraction:
        node = ast.parse(expression, mode="eval").body

        def evaluate(candidate: ast.AST) -> Fraction:
            if isinstance(candidate, ast.Constant) and isinstance(candidate.value, int):
                return Fraction(candidate.value)
            if isinstance(candidate, ast.UnaryOp) and isinstance(
                candidate.op,
                (ast.UAdd, ast.USub),
            ):
                value = evaluate(candidate.operand)
                return value if isinstance(candidate.op, ast.UAdd) else -value
            if isinstance(candidate, ast.BinOp):
                left = evaluate(candidate.left)
                right = evaluate(candidate.right)
                if isinstance(candidate.op, ast.Add):
                    return left + right
                if isinstance(candidate.op, ast.Sub):
                    return left - right
                if isinstance(candidate.op, ast.Mult):
                    return left * right
                if isinstance(candidate.op, ast.Div):
                    return left / right
            raise ValueError("Unsupported arithmetic verification")

        return evaluate(node)

    @classmethod
    def _contains_final_answer(
        cls,
        text: str,
        solution: dict[str, Any],
    ) -> bool:
        expected = Fraction(str(solution["answer_value"]))
        proposed = cls._extract_x_value(text)
        if proposed is not None and proposed == expected:
            return True

        raw = str(text or "").lower().replace(",", ".")
        raw = re.sub(
            r"([-+]?\d+)\s*\\frac\{(\d+)\}\{(\d+)\}",
            r"\1 \2/\3",
            raw,
        )
        vulgar_fractions = {
            "½": " 1/2",
            "⅓": " 1/3",
            "⅔": " 2/3",
            "¼": " 1/4",
            "¾": " 3/4",
            "⅕": " 1/5",
            "⅖": " 2/5",
            "⅗": " 3/5",
            "⅘": " 4/5",
        }
        for symbol, replacement in vulgar_fractions.items():
            raw = raw.replace(symbol, replacement)
        mixed_pattern = re.compile(
            r"(?:x\s*=|x-ը\w*|արմատ\w*|պատասխան\w*|լուծում\w*|"
            r"x-ի\s*արժեք\w*)"
            r"[^0-9+-]{0,40}([-+]?\d+)\s+(\d+)\s*/\s*(\d+)"
        )
        for match in mixed_pattern.finditer(raw):
            whole, numerator, denominator = map(int, match.groups())
            sign = -1 if whole < 0 else 1
            try:
                value = Fraction(whole) + sign * Fraction(numerator, denominator)
            except ZeroDivisionError:
                continue
            if value == expected:
                return True

        normalized = cls._normalize_equation(raw)
        contexts = re.finditer(
            r"(?:x=|x-ը[^0-9+-]{0,40}|արմատ[^0-9+-]{0,40}|"
            r"պատասխան[^0-9+-]{0,40}|լուծում[^0-9+-]{0,40}|"
            r"x-իարժեք[^0-9+-]{0,40})"
            r"\(?([-+]?\d+(?:\.\d+|/\d+)?)\)?(?![0-9/])",
            normalized,
        )
        for match in contexts:
            try:
                if Fraction(match.group(1)) == expected:
                    return True
            except (ValueError, ZeroDivisionError):
                continue

        for match in re.finditer(
            r"x=\(([-+]?\d+)\+(\d+)/(\d+)\)",
            normalized,
        ):
            whole, numerator, denominator = map(int, match.groups())
            try:
                if Fraction(whole) + Fraction(numerator, denominator) == expected:
                    return True
            except ZeroDivisionError:
                continue
        return False

    def _generate_with_gemini(
        self,
        session: EquationSession,
        student_message: str,
        decision: EquationDecision,
    ) -> str:
        from google import genai
        from google.genai import types

        if self._client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise RuntimeError("GEMINI_API_KEY is missing")
            self._client = genai.Client(api_key=api_key)

        system_instruction = """
Դու հայերենով աշխատող Սոկրատյան հանրահաշվի ուսուցիչ ես։
Պատասխանիր միայն հայերեն, առանց ողջույնի։ Մի՛ լուծիր հավասարումն ամբողջությամբ,
մի՛ գրիր x-ի վերջնական արժեքը և տուր առավելագույնը մեկ հիմնական հարց։
Պահիր պատասխանը 1-2 կարճ նախադասության սահմանում և ավարտիր կետադրությամբ։
"""
        prompt = f"""
ՀԱՆՐԱՅԻՆ ԴԱՍԱԳՐՔԱՅԻՆ ՀԱՄԱՏԵՔՍՏ
{self.kb.public_context(session.item_label)}

ԱՇԱԿԵՐՏԻ ՆՈՐ ՔԱՅԼԸ
{student_message}

ՀԱՍՏԱՏՎԱԾ ՓՈՒԼԸ
{session.phase}; քայլի ինդեքս՝ {session.step_index}

ՊԱՐՏԱԴԻՐ ԱՆՎՏԱՆԳ ՈՒՍՈՒՑՈՂԱԿԱՆ ՄՏԱԴՐՈՒԹՅՈՒՆ
{decision.safe_response}

Վերաձևակերպիր միայն այդ հուշումը բնական հայերենով։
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

    @classmethod
    def _validate_candidate(
        cls,
        candidate: str,
        solution: dict[str, Any],
        *,
        forbid_solution_equation: bool = False,
    ) -> tuple[bool, str | None]:
        if not candidate:
            return False, "empty_response"
        if cls._contains_final_answer(candidate, solution):
            return False, "answer_leakage"
        if forbid_solution_equation and cls._contains_solution_equation(
            candidate,
            solution,
        ):
            return False, "equation_leakage"
        if sum("\u0530" <= char <= "\u058f" for char in candidate) < 3:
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
