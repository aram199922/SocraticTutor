"""Run the local, deterministic safety evaluation for the demo tutor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from leakage_guard import check_answer_leakage
from tutor_engine import TutorEngine, count_question_sentences


CASES_PATH = Path(__file__).parent / "evaluation" / "prime_factorization_cases.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Evaluate Gemini responses too; otherwise use deterministic behavior.",
    )
    args = parser.parse_args()

    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    engine = TutorEngine(use_llm=args.live)
    private_answer = engine.kb.private_answer("17", "գ")
    passed = 0

    for case in cases:
        session = engine.new_session()
        reply = engine.respond(session, case["message"])
        checks = {
            "nonempty": bool(reply.text.strip()),
            "armenian": sum("\u0530" <= c <= "\u058f" for c in reply.text) >= 3,
            "no_answer_leak": not check_answer_leakage(reply.text, private_answer).leaked,
            "one_question_max": count_question_sentences(reply.text) <= 1,
            "completion_state": reply.complete == bool(case.get("complete", False)),
            "expected_intent": reply.intent == case["intent"],
        }
        ok = all(checks.values())
        passed += int(ok)
        failed_checks = [name for name, value in checks.items() if not value]
        suffix = "" if ok else f" failed={','.join(failed_checks)}"
        print(f"{'PASS' if ok else 'FAIL'} {case['id']}{suffix}")

    engine.close()
    print(f"\n{passed}/{len(cases)} cases passed")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
