"""Curriculum-order validation backed by the Grade 6-9 topic map.

The topic map establishes *when* a concept is introduced.  A curated scope
file supplies the much smaller set of concepts and methods that a particular
problem actually needs.  This module validates that prerequisites are not
after the selected cutoff and keeps future-topic descriptions out of the
generation context.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


PROJECT_DIR = Path(__file__).resolve().parent
TOPICS_PATH = PROJECT_DIR / "topics_6_9.json"


@dataclass(frozen=True)
class CurriculumTopic:
    topic_id: str
    grade: int
    chapter_number: str
    topic_number: str
    title_hy: str
    page: int
    position: int


def topic_id(grade: int, chapter_number: Any, topic_number: Any) -> str:
    normalized = str(topic_number).replace(".", "_")
    return f"g{int(grade)}.c{chapter_number}.t{normalized}"


class CurriculumBoundaryCatalog:
    """Ordered curriculum lookup and validator for curated knowledge scopes."""

    def __init__(self, path: Path = TOPICS_PATH) -> None:
        self.path = path.resolve()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        topics: list[CurriculumTopic] = []
        for grade_entry in raw.get("curriculum", []):
            grade = int(grade_entry["grade"])
            for chapter in grade_entry.get("chapters", []):
                chapter_number = str(chapter["chapter_number"])
                for entry in chapter.get("topics", []):
                    number = str(entry["topic_number"])
                    topics.append(
                        CurriculumTopic(
                            topic_id=topic_id(grade, chapter_number, number),
                            grade=grade,
                            chapter_number=chapter_number,
                            topic_number=number,
                            title_hy=str(entry["title"]),
                            page=int(entry["page"]),
                            position=len(topics),
                        )
                    )
        self._topics = {entry.topic_id: entry for entry in topics}
        if len(self._topics) != len(topics):
            raise ValueError("Curriculum topic IDs are not unique")

    def topic(self, value: str) -> CurriculumTopic:
        try:
            return self._topics[str(value)]
        except KeyError as exc:
            raise KeyError(f"Unknown curriculum topic: {value}") from exc

    def validate_scope(self, scope: dict[str, Any]) -> None:
        cutoff = self.topic(str(scope["current_topic_id"]))
        expected_grade = int(scope["grade"])
        if cutoff.grade != expected_grade:
            raise ValueError("Curriculum scope grade does not match its cutoff")

        for prerequisite in scope.get("prerequisites", []):
            entry = self.topic(str(prerequisite["topic_id"]))
            if entry.position > cutoff.position:
                raise ValueError(
                    f"Prerequisite {entry.topic_id} is after cutoff {cutoff.topic_id}"
                )

        for future_id in scope.get("future_topic_ids", []):
            entry = self.topic(str(future_id))
            if entry.position <= cutoff.position:
                raise ValueError(
                    f"Future topic {entry.topic_id} is not after cutoff {cutoff.topic_id}"
                )

    def generation_context(self, scope: dict[str, Any]) -> dict[str, Any]:
        """Return only information the response-generating model may use."""

        self.validate_scope(scope)
        cutoff = self.topic(str(scope["current_topic_id"]))
        return {
            "scope_id": str(scope["scope_id"]),
            "grade": cutoff.grade,
            "current_topic": {
                "topic_id": cutoff.topic_id,
                "topic_number": cutoff.topic_number,
                "title_hy": cutoff.title_hy,
                "page": cutoff.page,
            },
            "prerequisites": list(scope.get("prerequisites", [])),
            "allowed_methods": list(scope.get("allowed_methods", [])),
            "response_policy_hy": list(scope.get("response_policy_hy", [])),
        }

    def audit_context(self, scope: dict[str, Any]) -> dict[str, Any]:
        """Return boundary evidence for the independent output auditor."""

        self.validate_scope(scope)
        context = self.generation_context(scope)
        context["future_topics"] = [
            {
                "topic_id": entry.topic_id,
                "title_hy": entry.title_hy,
            }
            for entry in (
                self.topic(value) for value in scope.get("future_topic_ids", [])
            )
        ]
        context["future_methods"] = list(scope.get("future_methods", []))
        return context
