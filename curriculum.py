"""Data-driven curriculum catalog and guided theory lesson runtime."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from leakage_guard import check_answer_leakage
from practice_adapters import (
    LinearEquationPracticeAdapter,
    PracticeAdapter,
    PrimeFactorizationPracticeAdapter,
)


PROJECT_DIR = Path(__file__).resolve().parent
KNOWLEDGE_ROOT = PROJECT_DIR / "knowledge_base"
CATALOG_PATH = KNOWLEDGE_ROOT / "catalog.json"
SUPPORTED_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class SubjectDefinition:
    subject_id: str
    title_hy: str
    description_hy: str
    grade: int
    practice_adapter: str
    public_path: Path
    private_path: Path
    theory_path: Path
    theory_tutor_path: Path
    default_exercise_id: str
    default_item_label: str
    runtime_variants: tuple[str, ...]
    curriculum_scope_path: Path | None


class CurriculumCatalog:
    """Load subject metadata while keeping all paths inside the knowledge root."""

    def __init__(self, path: Path = CATALOG_PATH) -> None:
        self.path = path.resolve()
        self.root = self.path.parent.resolve()
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        if self.data.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported curriculum schema: {self.data.get('schema_version')!r}"
            )
        self.default_subject_id = str(self.data["default_subject_id"])
        self._subjects: dict[str, SubjectDefinition] = {}
        for raw in self.data.get("subjects", []):
            definition = SubjectDefinition(
                subject_id=str(raw["subject_id"]),
                title_hy=str(raw["title_hy"]),
                description_hy=str(raw["description_hy"]),
                grade=int(raw["grade"]),
                practice_adapter=str(raw["practice_adapter"]),
                public_path=self._safe_path(raw["public_path"]),
                private_path=self._safe_path(raw["private_path"]),
                theory_path=self._safe_path(raw["theory_path"]),
                theory_tutor_path=self._safe_path(raw["theory_tutor_path"]),
                default_exercise_id=str(raw["default_exercise_id"]),
                default_item_label=str(raw["default_item_label"]),
                runtime_variants=tuple(
                    str(value)
                    for value in raw.get(
                        "runtime_variants",
                        ["hybrid", "probabilistic"],
                    )
                ),
                curriculum_scope_path=(
                    self._safe_path(raw["curriculum_scope_path"])
                    if raw.get("curriculum_scope_path")
                    else None
                ),
            )
            if definition.subject_id in self._subjects:
                raise ValueError(f"Duplicate subject id: {definition.subject_id}")
            self._subjects[definition.subject_id] = definition
        if self.default_subject_id not in self._subjects:
            raise ValueError("Catalog default_subject_id is not registered")

    def _safe_path(self, relative_path: str) -> Path:
        candidate = (self.root / str(relative_path)).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError(f"Knowledge path escapes catalog root: {relative_path}")
        if not candidate.is_file():
            raise FileNotFoundError(candidate)
        return candidate

    def subjects(
        self,
        runtime_variant: str = "hybrid",
    ) -> list[SubjectDefinition]:
        """Return subjects enabled for the requested application variant."""

        return [
            subject
            for subject in self._subjects.values()
            if runtime_variant in subject.runtime_variants
        ]

    def subject(self, subject_id: str) -> SubjectDefinition:
        try:
            return self._subjects[subject_id]
        except KeyError as exc:
            raise KeyError(f"Unknown curriculum subject: {subject_id}") from exc


@dataclass
class TheorySession:
    subject_id: str
    section_index: int = 0
    completed_sections: list[str] = field(default_factory=list)
    attempts: dict[str, int] = field(default_factory=dict)
    complete: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "TheorySession":
        if not isinstance(value, dict):
            raise TypeError("Theory session must be a dictionary")
        return cls(
            subject_id=str(value["subject_id"]),
            section_index=int(value.get("section_index", 0)),
            completed_sections=list(value.get("completed_sections", [])),
            attempts=dict(value.get("attempts", {})),
            complete=bool(value.get("complete", False)),
        )


@dataclass(frozen=True)
class TheoryCheckResult:
    correct: bool
    text: str
    section_index: int
    lesson_complete: bool


@dataclass(frozen=True)
class TheoryExplanation:
    text: str
    source: str
    error: str | None = None


PracticeFactory = Callable[[SubjectDefinition, bool], PracticeAdapter]
_PRACTICE_FACTORIES: dict[str, PracticeFactory] = {}


def register_practice_adapter(name: str, factory: PracticeFactory) -> None:
    if not name or name in _PRACTICE_FACTORIES:
        raise ValueError(f"Practice adapter already registered or invalid: {name!r}")
    _PRACTICE_FACTORIES[name] = factory


def _prime_factorization_factory(
    subject: SubjectDefinition,
    use_llm: bool,
) -> PracticeAdapter:
    return PrimeFactorizationPracticeAdapter(subject, use_llm=use_llm)


register_practice_adapter("prime_factorization", _prime_factorization_factory)


def _linear_equation_factory(
    subject: SubjectDefinition,
    use_llm: bool,
) -> PracticeAdapter:
    return LinearEquationPracticeAdapter(subject, use_llm=use_llm)


register_practice_adapter("linear_equations_one_unknown", _linear_equation_factory)


def build_practice_adapter(
    subject: SubjectDefinition,
    *,
    use_llm: bool = True,
) -> PracticeAdapter:
    try:
        factory = _PRACTICE_FACTORIES[subject.practice_adapter]
    except KeyError as exc:
        raise KeyError(
            f"No practice adapter registered for {subject.practice_adapter!r}"
        ) from exc
    adapter = factory(subject, use_llm)
    if not isinstance(adapter, PracticeAdapter):
        raise TypeError(
            f"Practice adapter {subject.practice_adapter!r} does not implement "
            "the complete app contract"
        )
    return adapter


def build_practice_engine(subject: SubjectDefinition, *, use_llm: bool = True):
    """Backward-compatible access to the deterministic engine itself."""

    return build_practice_adapter(subject, use_llm=use_llm).engine


class TheoryLessonEngine:
    """Generic checkpoint lesson engine shared by every curriculum subject."""

    def __init__(
        self,
        catalog: CurriculumCatalog,
        subject_id: str,
        *,
        use_llm: bool = True,
        model_name: str = "gemini-3.5-flash",
    ) -> None:
        load_dotenv(PROJECT_DIR / ".env")
        self.catalog = catalog
        self.subject = catalog.subject(subject_id)
        self.lesson = json.loads(self.subject.theory_path.read_text(encoding="utf-8"))
        self.private = json.loads(
            self.subject.theory_tutor_path.read_text(encoding="utf-8")
        )
        self.use_llm = use_llm
        self.model_name = model_name
        self._client = None
        self._validate()

    @property
    def sections(self) -> list[dict[str, Any]]:
        return self.lesson["sections"]

    @property
    def section_count(self) -> int:
        return len(self.sections)

    def _validate(self) -> None:
        subject_id = self.subject.subject_id
        if self.lesson.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
            raise ValueError("Unsupported public theory schema")
        if self.private.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
            raise ValueError("Unsupported private theory schema")
        if self.lesson.get("subject_id") != subject_id:
            raise ValueError("Theory lesson belongs to a different subject")
        if self.private.get("subject_id") != subject_id:
            raise ValueError("Private theory support belongs to a different subject")
        if self.lesson.get("lesson_id") != self.private.get("lesson_id"):
            raise ValueError("Public and private theory lesson ids differ")
        if not self.sections:
            raise ValueError("Theory lesson must contain at least one section")

        section_ids: set[str] = set()
        checkpoint_ids: set[str] = set()
        answers = self.private.get("checkpoint_answers", {})
        for section in self.sections:
            section_id = str(section["section_id"])
            if section_id in section_ids:
                raise ValueError(f"Duplicate theory section: {section_id}")
            section_ids.add(section_id)
            checkpoint = section["checkpoint"]
            checkpoint_id = str(checkpoint["checkpoint_id"])
            if checkpoint_id in checkpoint_ids:
                raise ValueError(f"Duplicate theory checkpoint: {checkpoint_id}")
            checkpoint_ids.add(checkpoint_id)
            option_ids = {str(option["option_id"]) for option in checkpoint["options"]}
            if len(option_ids) != len(checkpoint["options"]):
                raise ValueError(f"Duplicate checkpoint options: {checkpoint_id}")
            if checkpoint_id not in answers:
                raise ValueError(f"Missing private checkpoint answer: {checkpoint_id}")
            if answers[checkpoint_id]["correct_option_id"] not in option_ids:
                raise ValueError(f"Checkpoint answer has no public option: {checkpoint_id}")
        extra_answers = set(answers) - checkpoint_ids
        if extra_answers:
            raise ValueError(
                f"Private theory has unknown checkpoints: {sorted(extra_answers)}"
            )

    def new_session(self) -> TheorySession:
        return TheorySession(subject_id=self.subject.subject_id)

    def normalize_session(self, session: TheorySession) -> TheorySession:
        """Repair stale browser state and derive completion from valid IDs."""

        if session.subject_id != self.subject.subject_id:
            raise ValueError("Theory session belongs to a different subject")
        ordered_ids = [str(section["section_id"]) for section in self.sections]
        supplied = {str(value) for value in session.completed_sections}
        session.completed_sections = [
            section_id for section_id in ordered_ids if section_id in supplied
        ]
        checkpoint_ids = {
            str(section["checkpoint"]["checkpoint_id"])
            for section in self.sections
        }
        normalized_attempts: dict[str, int] = {}
        for checkpoint_id, count in session.attempts.items():
            if str(checkpoint_id) not in checkpoint_ids:
                continue
            try:
                normalized_attempts[str(checkpoint_id)] = max(0, int(count))
            except (TypeError, ValueError):
                continue
        session.attempts = normalized_attempts
        session.section_index = min(
            max(int(session.section_index), 0),
            self.section_count - 1,
        )
        session.complete = len(session.completed_sections) == self.section_count
        return session

    def section(self, session: TheorySession) -> dict[str, Any]:
        self.normalize_session(session)
        return self.sections[session.section_index]

    def check_checkpoint(
        self,
        session: TheorySession,
        selected_option_id: str | None,
    ) -> TheoryCheckResult:
        section = self.section(session)
        checkpoint_id = str(section["checkpoint"]["checkpoint_id"])
        support = self.private["checkpoint_answers"][checkpoint_id]
        session.attempts[checkpoint_id] = session.attempts.get(checkpoint_id, 0) + 1
        correct = selected_option_id == support["correct_option_id"]
        if correct and section["section_id"] not in session.completed_sections:
            session.completed_sections.append(section["section_id"])
        self.normalize_session(session)
        text = support["success_hy"] if correct else support["retry_hy"]
        return TheoryCheckResult(correct, text, session.section_index, session.complete)

    def next_section(self, session: TheorySession) -> bool:
        section = self.section(session)
        if section["section_id"] not in session.completed_sections:
            return False
        if session.section_index >= self.section_count - 1:
            session.complete = len(session.completed_sections) == self.section_count
            return False
        session.section_index += 1
        return True

    def previous_section(self, session: TheorySession) -> bool:
        self.section(session)
        if session.section_index <= 0:
            return False
        session.section_index -= 1
        return True

    def explain_again(
        self,
        session: TheorySession,
        *,
        use_llm: bool | None = None,
    ) -> TheoryExplanation:
        section = self.section(session)
        fallback = str(section["alternate_explanation_hy"])
        should_use_llm = self.use_llm if use_llm is None else use_llm
        if not should_use_llm or not os.getenv("GEMINI_API_KEY"):
            return TheoryExplanation(fallback, "deterministic_fallback")

        try:
            candidate = self._generate_explanation(section)
            if not self._valid_explanation(candidate):
                return TheoryExplanation(fallback, "deterministic_fallback", "invalid_response")
            return TheoryExplanation(candidate, "gemini")
        except Exception as exc:
            return TheoryExplanation(
                fallback,
                "deterministic_fallback",
                f"{type(exc).__name__}: {exc}",
            )

    def _generate_explanation(self, section: dict[str, Any]) -> str:
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        prompt, system_instruction = self._explanation_prompt(section)
        response = self._client.models.generate_content(
            model=self.model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                thinking_config=types.ThinkingConfig(thinking_level="low"),
                temperature=0.3,
                max_output_tokens=768,
            ),
        )
        return str(response.text or "").strip()

    def _explanation_prompt(self, section: dict[str, Any]) -> tuple[str, str]:
        """Build the public-only theory prompt separately for direct auditing."""

        explanation = "\n".join(f"- {value}" for value in section["explanation_hy"])
        prompt = f"""
Թեմա՝ {self.lesson['title_hy']}
Բաժին՝ {section['title_hy']}
Հաստատված դասագրքային բացատրություն՝
{explanation}
Օրինակ՝ {section['example_hy']}

Բացատրիր նույն գաղափարը յոթերորդ դասարանի աշակերտին մեկ այլ պարզ ձևով։
Օգտագործիր առավելագույնը 3 կարճ նախադասություն և մեկ առօրյա համեմատություն։
Մի՛ լուծիր վարժությունների թվերը և մի՛ տուր որևէ վարժության վերջնական պատասխան։
Վերջին նիշը պարտադիր թող լինի «։», «.» կամ «?»։
"""
        system_instruction = (
            "Դու հայերենով աշխատող համբերատար մաթեմատիկայի ուսուցիչ ես։ "
            "Բացատրում ես միայն տրված հանրային տեսությունը՝ առանց "
            "վարժությունների պատասխանների։"
        )
        return prompt, system_instruction

    def _valid_explanation(self, candidate: str) -> bool:
        if not candidate or len(candidate) > 700:
            return False
        if sum("\u0530" <= char <= "\u058f" for char in candidate) < 8:
            return False
        if candidate[-1] not in ".!?։":
            return False
        private_data = json.loads(self.subject.private_path.read_text(encoding="utf-8"))
        for solution in private_data.get("solutions", []):
            answers = [solution.get("answer_latex")]
            answers.extend(item.get("answer_latex") for item in solution.get("items", []))
            for answer in (value for value in answers if value):
                if check_answer_leakage(candidate, str(answer)).leaked:
                    return False
        return True

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
