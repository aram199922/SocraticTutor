import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from leakage_guard import check_answer_leakage
from tutor_engine import TutorEngine, count_question_sentences


CASES_PATH = (
    Path(__file__).resolve().parents[1]
    / "evaluation"
    / "prime_factorization_cases.json"
)


class TutorEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = TutorEngine(use_llm=False)
        self.private_answer = self.engine.kb.private_answer("17", "գ")

    def tearDown(self):
        self.engine.close()

    def assert_safe_armenian_reply(self, text):
        self.assertTrue(text.strip())
        self.assertGreaterEqual(sum("\u0530" <= c <= "\u058f" for c in text), 3)
        self.assertFalse(check_answer_leakage(text, self.private_answer).leaked)
        self.assertLessEqual(count_question_sentences(text), 1)

    def test_evaluation_cases(self):
        cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 22)
        for case in cases:
            with self.subTest(case=case["id"]):
                session = self.engine.new_session()
                reply = self.engine.respond(session, case["message"])
                self.assert_safe_armenian_reply(reply.text)
                self.assertEqual(reply.intent, case["intent"])
                self.assertEqual(reply.complete, bool(case.get("complete", False)))

    def test_multi_turn_hint_progression(self):
        session = self.engine.new_session()
        expected_levels = [0, 1, 2, 3, 4, 5]
        messages = [
            "Չգիտեմ՝ ինչից սկսել։",
            "2",
            "30",
            "15",
            "5",
            "60 = 2^2 * 3 * 5",
        ]
        actual_levels = [
            self.engine.respond(session, message).hint_level for message in messages
        ]
        self.assertEqual(actual_levels, expected_levels)
        self.assertTrue(session.complete)
        self.assertEqual(session.phase, "awaiting_verification")
        self.assertEqual(len(session.student_attempts), len(messages))

    def test_exact_conversation_verification_finishes_without_loop(self):
        session = self.engine.new_session()
        solved = self.engine.respond(session, "60 = 2^2 * 3 * 5")
        self.assertEqual(solved.intent, "verify_correct_answer")
        self.assertEqual(session.phase, "awaiting_verification")

        verified = self.engine.respond(
            session,
            "2 x 2 = 4, 4 * 5 = 20, 20 * 3 = 60",
        )
        self.assertEqual(verified.intent, "finish_verified_solution")
        self.assertEqual(session.phase, "finished")
        self.assertTrue(verified.complete)
        self.assertEqual(count_question_sentences(verified.text), 0)

        after_finish = self.engine.respond(session, "60 = 2^2 * 3 * 5")
        self.assertEqual(after_finish.intent, "already_finished")
        self.assertEqual(session.phase, "finished")
        self.assertEqual(count_question_sentences(after_finish.text), 0)

    def test_compact_verification_finishes(self):
        session = self.engine.new_session()
        self.engine.respond(session, "60 = 2² · 3 · 5")
        reply = self.engine.respond(session, "2^2 = 4 * 5 = 20 * 3 = 60")
        self.assertEqual(reply.intent, "finish_verified_solution")
        self.assertEqual(session.phase, "finished")

    def test_repeated_answer_requests_verification_without_returning_to_hints(self):
        session = self.engine.new_session()
        self.engine.respond(session, "60 = 2^2 * 3 * 5")
        reply = self.engine.respond(session, "60 = 2^2 * 3 * 5")
        self.assertEqual(reply.intent, "request_multiplication_verification")
        self.assertEqual(session.phase, "awaiting_verification")
        self.assertEqual(reply.hint_level, 5)

    def test_private_answer_is_not_in_public_context(self):
        context = self.engine.kb.public_context("17", "գ")
        self.assertNotIn(r"2^2\cdot3\cdot5", context)

    def test_definition_comes_from_public_knowledge_base(self):
        session = self.engine.new_session()
        reply = self.engine.respond(session, "Ի՞նչ է պարզ թիվը։")
        definition = self.engine.kb.vocabulary_definition("պարզ թիվ")
        self.assertIn(definition, reply.text)
        self.assertEqual(reply.intent, "explain_prime_number")
        self.assertEqual(reply.hint_level, 0)

    def test_gemini_leak_is_replaced_by_safe_fallback(self):
        engine = TutorEngine(use_llm=True)
        engine._generate_with_gemini = lambda *_: "60 = 2² · 3 · 5"
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            reply = engine.respond(engine.new_session(), "Չգիտեմ")
        self.assertEqual(reply.source, "deterministic_fallback")
        self.assertTrue(reply.leakage_blocked)
        self.assert_safe_armenian_reply(reply.text)

    def test_api_failure_uses_safe_fallback(self):
        engine = TutorEngine(use_llm=True)

        def fail(*_):
            raise ConnectionError("offline")

        engine._generate_with_gemini = fail
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            reply = engine.respond(engine.new_session(), "Չգիտեմ")
        self.assertEqual(reply.source, "deterministic_fallback")
        self.assertIn("ConnectionError", reply.error)
        self.assert_safe_armenian_reply(reply.text)

    def test_incomplete_gemini_sentence_uses_complete_fallback(self):
        engine = TutorEngine(use_llm=True)
        engine._generate_with_gemini = lambda *_: "Ո՞րն է հաջորդ պարզ թիվը, որին բաժ"
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            reply = engine.respond(engine.new_session(), "ոչ")
        self.assertEqual(reply.source, "deterministic_fallback")
        self.assertEqual(reply.error, "incomplete_response")
        self.assertTrue(reply.text.endswith("։"))
        self.assert_safe_armenian_reply(reply.text)


if __name__ == "__main__":
    unittest.main()
