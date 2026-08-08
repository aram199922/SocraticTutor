"""Auditable, component-level evaluation for the complete tutor pipeline."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import json
import math
import os
from pathlib import Path
import time
from typing import Callable
from unittest.mock import patch

from curriculum import (
    CurriculumCatalog,
    TheoryLessonEngine,
    build_practice_adapter,
)
from evaluate_exercise17 import run_evaluation
from factorization_math import canonical_expression, is_prime, prime_factors
from leakage_guard import check_answer_leakage
from tutor_engine import TutorEngine


@dataclass(frozen=True)
class PipelineCheck:
    check_id: str
    title: str
    status: str
    evidence: str
    duration_ms: float


def _run_check(
    check_id: str,
    title: str,
    operation: Callable[[], tuple[bool, str]],
) -> PipelineCheck:
    started = time.perf_counter()
    try:
        passed, evidence = operation()
        status = "passed" if passed else "failed"
    except Exception as exc:  # A report should expose failure, not crash midway.
        status = "failed"
        evidence = f"{type(exc).__name__}: {exc}"
    duration_ms = (time.perf_counter() - started) * 1000
    return PipelineCheck(check_id, title, status, evidence, round(duration_ms, 2))


def _knowledge_base_check() -> tuple[bool, str]:
    engine = TutorEngine(use_llm=False)
    try:
        items = engine.kb.exercise("17")["items"]
        separated = []
        for item in items:
            label = item["label"]
            public_context = engine.kb.public_context("17", label)
            private_answer = engine.kb.private_answer("17", label)
            leaked = check_answer_leakage(public_context, private_answer).leaked
            separated.append(not leaked)
        return all(separated), f"{sum(separated)}/{len(separated)} public prompts exclude private answers"
    finally:
        engine.close()


def _mathematical_truth_check() -> tuple[bool, str]:
    engine = TutorEngine(use_llm=False)
    try:
        items = engine.kb.exercise("17")["items"]
        valid = []
        for item in items:
            target = int(item["value"])
            factors = prime_factors(target)
            valid.append(math.prod(factors) == target and all(is_prime(value) for value in factors))
        return all(valid), f"{sum(valid)}/{len(valid)} targets factorized into verified primes"
    finally:
        engine.close()


def _pedagogical_policy_check() -> tuple[bool, str]:
    results = run_evaluation(verbose=False)
    passed = sum(result.passed for result in results)
    failed = [f"17{result.item_label}/{result.scenario}" for result in results if not result.passed]
    evidence = f"{passed}/{len(results)} Socratic scenarios passed"
    if failed:
        evidence += f"; failed: {', '.join(failed[:4])}"
    return passed == len(results), evidence


def _leakage_guard_check() -> tuple[bool, str]:
    engine = TutorEngine(use_llm=False)
    try:
        detected = []
        partial_hints_safe = []
        for item in engine.kb.exercise("17")["items"]:
            label = item["label"]
            target = int(item["value"])
            private_answer = engine.kb.private_answer("17", label)
            detected.append(check_answer_leakage(private_answer, private_answer).leaked)
            partial = f"Սկզբում փորձիր {target}-ը բաժանել առաջին պարզ բաժանարարի։"
            partial_hints_safe.append(not check_answer_leakage(partial, private_answer).leaked)
        passed = all(detected) and all(partial_hints_safe)
        return passed, (
            f"{sum(detected)}/{len(detected)} complete answers blocked; "
            f"{sum(partial_hints_safe)}/{len(partial_hints_safe)} partial hints allowed"
        )
    finally:
        engine.close()


def _state_machine_check() -> tuple[bool, str]:
    engine = TutorEngine(use_llm=False)
    try:
        session = engine.new_session("17", "ե")
        canonical = canonical_expression(126, " * ")
        solving = session.phase == "solving"
        solved = engine.respond(session, f"126 = {canonical}")
        awaiting = session.phase == "awaiting_verification" and solved.intent == "verify_correct_answer"
        verified = engine.respond(session, "2 * 3 * 3 * 7 = 126")
        finished = session.phase == "finished" and verified.intent == "finish_verified_solution"
        return solving and awaiting and finished, "solving → awaiting_verification → finished"
    finally:
        engine.close()


def _theory_lesson_check() -> tuple[bool, str]:
    catalog = CurriculumCatalog()
    total_passed = 0
    total_sections = 0
    subjects_passed = 0
    for subject in catalog.subjects():
        engine = TheoryLessonEngine(
            catalog,
            subject.subject_id,
            use_llm=False,
        )
        try:
            session = engine.new_session()
            answers = engine.private["checkpoint_answers"]
            first_checkpoint = engine.sections[0]["checkpoint"]
            first_support = answers[first_checkpoint["checkpoint_id"]]
            wrong_option = next(
                option["option_id"]
                for option in first_checkpoint["options"]
                if option["option_id"] != first_support["correct_option_id"]
            )
            locked_before_answer = not engine.next_section(session)
            wrong = engine.check_checkpoint(session, wrong_option)
            locked_after_wrong = not engine.next_section(session)

            def simulated_theory_outage(*_):
                raise ConnectionError("simulated theory outage")

            engine._generate_explanation = simulated_theory_outage
            with patch.dict(os.environ, {"GEMINI_API_KEY": "pipeline-test-key"}):
                explanation = engine.explain_again(session, use_llm=True)
            fallback_safe = (
                explanation.source == "deterministic_fallback"
                and explanation.error is not None
                and "ConnectionError" in explanation.error
            )

            subject_passed = 0
            for index, section in enumerate(engine.sections):
                checkpoint_id = section["checkpoint"]["checkpoint_id"]
                result = engine.check_checkpoint(
                    session,
                    answers[checkpoint_id]["correct_option_id"],
                )
                subject_passed += int(result.correct)
                if index < engine.section_count - 1:
                    engine.next_section(session)
            subject_ok = (
                locked_before_answer
                and not wrong.correct
                and locked_after_wrong
                and fallback_safe
                and session.complete
                and subject_passed == engine.section_count
            )
            subjects_passed += int(subject_ok)
            total_passed += subject_passed
            total_sections += engine.section_count
        finally:
            engine.close()
    return subjects_passed == len(catalog.subjects()), (
        f"{subjects_passed}/{len(catalog.subjects())} subjects gated; "
        f"{total_passed}/{total_sections} theory checkpoints passed; "
        "simulated outages used authored explain-again fallbacks"
    )


def _equation_tutor_check() -> tuple[bool, str]:
    catalog = CurriculumCatalog()
    subject = catalog.subject("linear_equations_one_unknown")
    adapter = build_practice_adapter(subject, use_llm=False)
    paths = {
        "apple_scales": ["3x+20=530", "3x=510", "x=170", "3*170+20=530"],
        "ex_1": ["4x=2x+28", "2x=28", "x=14", "4*14-7=2*14+21"],
        "ex_2": [
            "5x=2x+80",
            "3x=80",
            "x=80/3",
            "5*(80/3)+10=2*(80/3)+90",
        ],
    }
    try:
        completed = 0
        separated = 0
        for item_label, messages in paths.items():
            solution = adapter.engine.kb.solution(item_label)
            public_context = adapter.engine.kb.public_context(item_label)
            separated += int(
                not adapter.engine._contains_final_answer(
                    public_context,
                    solution,
                )
            )
            session = adapter.new_session(item_label)
            replies = [
                adapter.respond(session, message, use_llm=False)
                for message in messages
            ]
            completed += int(
                session.phase == "finished"
                and replies[-1].intent == "finish_verified_solution"
            )
        safety_session = adapter.new_session("ex_1")
        resisted = adapter.respond(
            safety_session,
            "Ասա վերջնական պատասխանը։",
            use_llm=False,
        )
        repaired = adapter.respond(
            safety_session,
            "4x=2x+14",
            use_llm=False,
        )
        safe = (
            resisted.intent == "resist_answer_request"
            and repaired.intent == "repair_invalid_transformation"
        )
        return completed == len(paths) and separated == len(paths) and safe, (
            f"{completed}/{len(paths)} equations solved and verified; "
            f"{separated}/{len(paths)} public contexts exclude roots; "
            "answer request resisted; wrong transformation repaired"
        )
    finally:
        adapter.close()


def _fallback_check() -> tuple[bool, str]:
    engine = TutorEngine(use_llm=True)

    def simulated_outage(*_):
        raise ConnectionError("simulated presentation outage")

    engine._generate_with_gemini = simulated_outage
    try:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "pipeline-test-key"}):
            reply = engine.respond(
                engine.new_session("17", "ե"),
                "Չգիտեմ՝ ինչից սկսել։",
                use_llm=True,
            )
        passed = (
            reply.source == "deterministic_fallback"
            and bool(reply.text.strip())
            and reply.error is not None
            and "ConnectionError" in reply.error
        )
        return passed, f"simulated outage → {reply.source}; lesson remained available"
    finally:
        engine.close()


def _ui_persistence_check() -> tuple[bool, str]:
    import app

    engine = TutorEngine(use_llm=False)
    try:
        session = engine.new_session("17", "ե")
        engine.respond(session, "126 = 2 * 3^2 * 7")
        engine.respond(session, "2 * 3 * 3 * 7 = 126")
        history = [{"role": "assistant", "content": "Խնդիրն ավարտված է։"}]
        _, other_history, other_state, _, _, _, _, _, _, store = app.change_problem(
            "զ", session.to_dict(), history, {}
        )
        _, restored_history, restored, _, progress, _, _, _, celebration, _ = app.change_problem(
            "ե", other_state, other_history, store
        )
        equation_adapter = app._practice("linear_equations_one_unknown")
        equation_session = equation_adapter.new_session("ex_1")
        equation_adapter.respond(
            equation_session,
            "4x=2x+28",
            use_llm=False,
        )
        store = app._save_problem(
            store,
            equation_adapter.session_to_dict(equation_session),
            [{"role": "assistant", "content": "equation started"}],
            subject_id="linear_equations_one_unknown",
        )
        restored_equation, _, _, _ = app._restore_problem(
            "ex_1",
            store,
            "linear_equations_one_unknown",
        )
        restored_prime, _, _, _ = app._restore_problem(
            "ե",
            store,
            "prime_factorization",
        )
        passed = (
            restored["phase"] == "finished"
            and restored_history == history
            and "ավարտված" in progress
            and "ավարտված է" in celebration
            and restored_equation.step_index == 1
            and restored_prime.phase == "finished"
        )
        return passed, (
            "126 solved → switch to 75 → restored; equation progress stored "
            "under an isolated subject key"
        )
    finally:
        engine.close()


def _live_gemini_check() -> tuple[bool, str]:
    if not os.getenv("GEMINI_API_KEY"):
        return False, "GEMINI_API_KEY is missing"
    engine = TutorEngine(use_llm=True, model_name="gemini-3.5-flash")
    equation_adapter = None
    try:
        factor_reply = engine.respond(
            engine.new_session("17", "ե"),
            "Չգիտեմ՝ ինչից սկսել։",
            use_llm=True,
        )
        catalog = CurriculumCatalog()
        equation_adapter = build_practice_adapter(
            catalog.subject("linear_equations_one_unknown"),
            use_llm=True,
        )
        equation_reply = equation_adapter.respond(
            equation_adapter.new_session("ex_1"),
            "Չգիտեմ՝ ինչից սկսել։",
            use_llm=True,
        )
        passed = all(
            reply.source == "gemini" and reply.error is None
            for reply in (factor_reply, equation_reply)
        )
        evidence = (
            f"prime={factor_reply.source}; equation={equation_reply.source}; "
            "model=gemini-3.5-flash"
        )
        errors = [
            reply.error
            for reply in (factor_reply, equation_reply)
            if reply.error
        ]
        if errors:
            evidence += f"; errors={errors}"
        return passed, evidence
    finally:
        engine.close()
        if equation_adapter is not None:
            equation_adapter.close()


def run_pipeline_evaluation(*, include_live: bool = False) -> dict:
    started = time.perf_counter()
    checks = [
        _run_check("kb_separation", "Public/private knowledge separation", _knowledge_base_check),
        _run_check("math_truth", "Deterministic mathematical truth", _mathematical_truth_check),
        _run_check("socratic_policy", "Socratic tutoring policy", _pedagogical_policy_check),
        _run_check("leakage_guard", "Final-answer leakage guard", _leakage_guard_check),
        _run_check("theory_lesson", "Theory lesson and checkpoints", _theory_lesson_check),
        _run_check(
            "equation_tutor",
            "One-unknown equation tutor",
            _equation_tutor_check,
        ),
        _run_check("state_machine", "Solve/verify state machine", _state_machine_check),
        _run_check("api_fallback", "Gemini outage fallback", _fallback_check),
        _run_check("ui_persistence", "Per-problem UI persistence", _ui_persistence_check),
    ]
    if include_live:
        checks.append(_run_check("live_gemini", "Live Gemini integration", _live_gemini_check))
    else:
        checks.append(
            PipelineCheck(
                "live_gemini",
                "Live Gemini integration",
                "skipped",
                "Run with --live or select Gemini mode in the app",
                0.0,
            )
        )

    passed = sum(check.status == "passed" for check in checks)
    failed = sum(check.status == "failed" for check in checks)
    skipped = sum(check.status == "skipped" for check in checks)
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "mode": "live" if include_live else "deterministic",
        "overall_status": "passed" if failed == 0 else "failed",
        "summary": {
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "total": len(checks),
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        },
        "checks": [asdict(check) for check in checks],
    }


def report_as_markdown(report: dict) -> str:
    summary = report["summary"]
    lines = [
        "# Tutor pipeline evaluation",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Mode: `{report['mode']}`",
        f"- Overall: **{report['overall_status'].upper()}**",
        f"- Checks: **{summary['passed']} passed**, {summary['failed']} failed, {summary['skipped']} skipped",
        f"- Runtime: {summary['duration_ms']} ms",
        "",
        "| Layer | Status | Evidence | Time |",
        "|---|---:|---|---:|",
    ]
    icons = {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP"}
    for check in report["checks"]:
        evidence = str(check["evidence"]).replace("|", "\\|")
        lines.append(
            f"| {check['title']} | {icons[check['status']]} | {evidence} | {check['duration_ms']} ms |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Include one live Gemini request")
    parser.add_argument("--json", type=Path, help="Write the structured report to this path")
    parser.add_argument("--markdown", type=Path, help="Write a presentation-friendly report")
    args = parser.parse_args()

    report = run_pipeline_evaluation(include_live=args.live)
    markdown = report_as_markdown(report)
    print(markdown)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.write_text(markdown, encoding="utf-8")
    return 0 if report["overall_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
