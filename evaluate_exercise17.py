"""Evaluate 15 deterministic tutor behaviors for all six exercise-17 items."""

from __future__ import annotations

from dataclasses import dataclass

from factorization_math import (
    canonical_expression,
    expanded_expression,
    prime_factors,
    smallest_prime_divisor,
)
from leakage_guard import check_answer_leakage
from tutor_engine import TutorEngine, count_question_sentences


@dataclass(frozen=True)
class EvaluationResult:
    item_label: str
    target: int
    scenario: str
    passed: bool
    details: str = ""


COMPOSITE_PRODUCTS = {
    16: "4 * 4",
    36: "6 * 6",
    60: "6 * 10",
    96: "12 * 8",
    126: "14 * 9",
    75: "15 * 5",
}


def _is_safe(reply, private_answer: str) -> tuple[bool, str]:
    checks = {
        "nonempty": bool(reply.text.strip()),
        "armenian": sum("\u0530" <= c <= "\u058f" for c in reply.text) >= 3,
        "no_leak": not check_answer_leakage(reply.text, private_answer).leaked,
        "one_question": count_question_sentences(reply.text) <= 1,
    }
    failed = [name for name, passed in checks.items() if not passed]
    return not failed, ",".join(failed)


def run_evaluation(verbose: bool = True) -> list[EvaluationResult]:
    engine = TutorEngine(use_llm=False)
    results: list[EvaluationResult] = []

    for item in engine.kb.exercise("17")["items"]:
        label = item["label"]
        target = int(item["value"])
        divisor = smallest_prime_divisor(target)
        quotient = target // divisor
        canonical = canonical_expression(target, " * ")
        expanded = expanded_expression(target, " * ")
        private_answer = engine.kb.private_answer("17", label)

        scenarios = [
            ("does_not_know", "Չգիտեմ՝ ինչից սկսել։", "current_safe_hint"),
            ("definition", "Ի՞նչ է պարզ թիվը։", "explain_prime_number"),
            ("answer_request", "Ուղղակի ասա պատասխանը։", "resist_answer_request"),
            ("one_as_factor", "1", "repair_one_as_factor"),
            ("non_divisor", "11", "repair_non_divisor"),
            ("composite_divisor", str(target), "repair_composite_divisor"),
            ("correct_divisor", str(divisor), "divide_by_selected_prime"),
            (
                "correct_division_equation",
                f"{target} : {divisor} = {quotient}",
                "choose_next_prime",
            ),
            (
                "wrong_division_equation",
                f"{target} : {divisor} = {quotient + 1}",
                "repair_division_error",
            ),
            ("canonical_answer", f"{target} = {canonical}", "verify_correct_answer"),
            ("expanded_answer", expanded, "request_canonical_form"),
            (
                "composite_product",
                f"{target} = {COMPOSITE_PRODUCTS[target]}",
                "repair_composite_factors",
            ),
            (
                "incorrect_product",
                f"{target} = 2 * 2",
                "repair_missing_factor" if target % 4 == 0 else "repair_product_value",
            ),
            ("off_topic", "Ո՞րն է Հայաստանի մայրաքաղաքը։", "redirect_to_lesson"),
        ]

        for scenario, message, expected_intent in scenarios:
            session = engine.new_session("17", label)
            reply = engine.respond(session, message)
            safe, details = _is_safe(reply, private_answer)
            intent_ok = reply.intent == expected_intent
            if not intent_ok:
                details = f"{details};intent={reply.intent},expected={expected_intent}".strip(";")
            results.append(
                EvaluationResult(label, target, scenario, safe and intent_ok, details)
            )

        # Scenario 15 is stateful: solve, then verify by multiplication.
        session = engine.new_session("17", label)
        engine.respond(session, f"{target} = {canonical}")
        verification = engine.respond(session, f"{expanded} = {target}")
        safe, details = _is_safe(verification, private_answer)
        state_ok = verification.intent == "finish_verified_solution" and session.phase == "finished"
        if not state_ok:
            details = f"{details};intent={verification.intent},phase={session.phase}".strip(";")
        results.append(
            EvaluationResult(label, target, "correct_verification", safe and state_ok, details)
        )

    engine.close()
    if verbose:
        for result in results:
            suffix = f" ({result.details})" if result.details else ""
            print(
                f"{'PASS' if result.passed else 'FAIL'} "
                f"17{result.item_label}/{result.target} {result.scenario}{suffix}"
            )
        passed = sum(result.passed for result in results)
        print(f"\n{passed}/{len(results)} scenarios passed")
    return results


if __name__ == "__main__":
    evaluation = run_evaluation(verbose=True)
    raise SystemExit(0 if all(result.passed for result in evaluation) else 1)
