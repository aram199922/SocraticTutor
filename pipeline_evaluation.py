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
        passed = (
            restored["phase"] == "finished"
            and restored_history == history
            and "ավարտված" in progress
            and "ավարտված է" in celebration
        )
        return passed, "126 solved → switch to 75 → return to restored solved state"
    finally:
        engine.close()


def _live_gemini_check() -> tuple[bool, str]:
    if not os.getenv("GEMINI_API_KEY"):
        return False, "GEMINI_API_KEY is missing"
    engine = TutorEngine(use_llm=True, model_name="gemini-3.5-flash")
    try:
        reply = engine.respond(
            engine.new_session("17", "ե"),
            "Չգիտեմ՝ ինչից սկսել։",
            use_llm=True,
        )
        passed = reply.source == "gemini" and reply.error is None
        evidence = f"source={reply.source}; model=gemini-3.5-flash"
        if reply.error:
            evidence += f"; error={reply.error}"
        return passed, evidence
    finally:
        engine.close()


def run_pipeline_evaluation(*, include_live: bool = False) -> dict:
    started = time.perf_counter()
    checks = [
        _run_check("kb_separation", "Public/private knowledge separation", _knowledge_base_check),
        _run_check("math_truth", "Deterministic mathematical truth", _mathematical_truth_check),
        _run_check("socratic_policy", "Socratic tutoring policy", _pedagogical_policy_check),
        _run_check("leakage_guard", "Final-answer leakage guard", _leakage_guard_check),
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
