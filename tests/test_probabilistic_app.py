import os
import unittest
from unittest.mock import patch

from probabilistic_app import (
    CurriculumAuditDecision,
    ProbabilisticDecision,
    ProbabilisticTutor,
    TheoryCheckDecision,
    _learning_path_html,
    _new_practice_view,
    _save_current_session,
    _status_markdown,
)


class _FakeResponse:
    def __init__(self, decision):
        self.parsed = decision
        self.text = decision.model_dump_json()


class _FakeModels:
    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeResponse(self.decision)


class _FakeClient:
    def __init__(self, decision):
        self.models = _FakeModels(decision)

    def close(self):
        pass


class _SequenceModels:
    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if not self.decisions:
            raise AssertionError("Unexpected extra Gemini call")
        return _FakeResponse(self.decisions.pop(0))


class _SequenceClient:
    def __init__(self, decisions):
        self.models = _SequenceModels(decisions)

    def close(self):
        pass


class ProbabilisticTutorTests(unittest.TestCase):
    def test_catalog_exposes_all_nine_practice_problems(self):
        engine = ProbabilisticTutor()
        try:
            self.assertEqual(len(engine.problems_for("prime_factorization")), 6)
            self.assertEqual(
                len(engine.problems_for("linear_equations_one_unknown")),
                3,
            )
            self.assertEqual(
                len(engine.problems_for("polynomial_multiplication")),
                3,
            )
        finally:
            engine.close()

    def test_prime_problem_names_use_numbered_labels(self):
        engine = ProbabilisticTutor()
        try:
            self.assertEqual(
                [
                    problem.selector_label
                    for problem in engine.problems_for("prime_factorization")
                ],
                [f"Խնդիր {index}" for index in range(1, 7)],
            )
        finally:
            engine.close()

    def test_polynomial_problem_names_use_numbered_labels(self):
        engine = ProbabilisticTutor()
        try:
            self.assertEqual(
                [
                    problem.selector_label
                    for problem in engine.problems_for("polynomial_multiplication")
                ],
                ["Խնդիր 1", "Խնդիր 2", "Խնդիր 3"],
            )
        finally:
            engine.close()

    def test_new_practice_sessions_have_task_specific_openings(self):
        engine = ProbabilisticTutor()
        try:
            prime = engine.new_session("prime_factorization", "17:գ")
            equation = engine.new_session(
                "linear_equations_one_unknown",
                "ex_1",
            )
            self.assertIn("60", prime.history[0]["content"])
            self.assertIn("4x-7=2x+21", equation.history[0]["content"])
            self.assertNotEqual(
                prime.history[0]["content"],
                equation.history[0]["content"],
            )
        finally:
            engine.close()

    def test_apple_problem_hides_equation_from_learner_views(self):
        engine = ProbabilisticTutor()
        try:
            problem = engine.problem(
                "linear_equations_one_unknown",
                "apple_scales",
            )
            session = engine.new_session(
                "linear_equations_one_unknown",
                "apple_scales",
            )
            visible = " ".join(
                [
                    problem.selector_label,
                    problem.prompt_hy,
                    session.history[0]["content"],
                ]
            )
            self.assertIn("Կշեռքի ձախ նժարին", visible)
            self.assertNotIn("3x+20=530", visible)
        finally:
            engine.close()

    def test_equation_subject_has_no_learning_path_panel(self):
        engine = ProbabilisticTutor()
        try:
            equation = engine.new_session(
                "linear_equations_one_unknown",
                "ex_1",
            )
            prime = engine.new_session("prime_factorization", "17:գ")
            self.assertEqual(_learning_path_html(equation), "")
            self.assertIn("learning-path", _learning_path_html(prime))
        finally:
            engine.close()

    def test_both_subjects_expose_four_theory_sections(self):
        engine = ProbabilisticTutor()
        try:
            self.assertEqual(len(engine.theory_public["prime_factorization"]["sections"]), 4)
            self.assertEqual(
                len(engine.theory_public["linear_equations_one_unknown"]["sections"]),
                4,
            )
            self.assertEqual(
                len(engine.theory_public["polynomial_multiplication"]["sections"]),
                4,
            )
        finally:
            engine.close()

    def test_prompt_contains_only_selected_problem_solution(self):
        engine = ProbabilisticTutor()
        try:
            problem = engine.problem("prime_factorization", "17:ե")
            session = engine.new_session("prime_factorization", "17:ե")
            prompt = engine._prompt(problem, session, "Չգիտեմ՝ ինչից սկսել։")
            # JSON serialization escapes the LaTeX backslashes sent to Gemini.
            self.assertIn(r"126=2\\cdot3^2\\cdot7", prompt)
            self.assertNotIn(r"60=2^2\\cdot3\\cdot5", prompt)
            self.assertIn("ՉԲԱՑԱՀԱՅՏԵԼ ՍՈՎՈՐՈՂԻՆ", prompt)
        finally:
            engine.close()

    def test_model_decision_controls_session_without_math_checker(self):
        engine = ProbabilisticTutor()
        decision = ProbabilisticDecision(
            reply_hy="Քո քայլը ստուգելու համար ի՞նչ կփորձես հաջորդը։",
            intent="model_selected_intent",
            assessment="correct",
            phase="awaiting_verification",
            complete=False,
            progress_summary_hy="Մոդելը քայլը ճիշտ է համարել։",
            assessment_summary_hy="Գնահատումը կատարել է միայն մոդելը։",
            confidence=0.72,
        )
        fake_client = _FakeClient(decision)
        engine._client = fake_client
        session = engine.new_session("prime_factorization", "17:ե")
        try:
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
                result = engine.respond(session, "126 = սխալ արտահայտություն")
            self.assertIs(result, decision)
            self.assertEqual(session.phase, "awaiting_verification")
            self.assertEqual(session.last_intent, "model_selected_intent")
            self.assertEqual(session.last_confidence, 0.72)
            self.assertEqual(len(fake_client.models.calls), 1)
        finally:
            engine.close()

    def test_api_key_is_required_without_offline_fallback(self):
        engine = ProbabilisticTutor()
        session = engine.new_session("prime_factorization", "17:ե")
        try:
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                    engine.respond(session, "2")
        finally:
            engine.close()

    def test_model_controls_theory_checkpoint_result(self):
        engine = ProbabilisticTutor()
        decision = TheoryCheckDecision(
            correct=True,
            feedback_hy="Ճիշտ է։",
            assessment_summary_hy="Ընտրությունը ճիշտ է գնահատվել։",
            confidence=0.91,
        )
        engine._client = _FakeClient(decision)
        session = engine.new_theory_session("prime_factorization")
        try:
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
                result = engine.check_theory_answer(session, "one")
            self.assertTrue(result.correct)
            # The app deliberately trusts the model even though "one" is wrong.
            self.assertEqual(session.completed_sections, ["prime_numbers"])
        finally:
            engine.close()

    def test_learner_status_uses_armenian_labels(self):
        engine = ProbabilisticTutor()
        try:
            session = engine.new_session("prime_factorization", "17:ե")
            status = _status_markdown(session)
            self.assertIn("Քո առաջընթացը", status)
            self.assertNotIn("Gemini-ի որոշում", status)
            self.assertNotIn("Intent", status)
            self.assertNotIn("Assessment", status)
            self.assertNotIn("Confidence", status)
        finally:
            engine.close()

    def test_practice_session_is_restored_after_problem_navigation(self):
        engine = ProbabilisticTutor()
        try:
            session = engine.new_session("prime_factorization", "17:ե")
            session.turn_count = 2
            session.phase = "awaiting_verification"
            session.history = [
                {"role": "user", "content": "Իմ լուծումը պատրաստ է։"},
                {"role": "assistant", "content": "Այժմ ստուգիր այն։"},
            ]
            store = _save_current_session({}, session.to_dict())
            view = _new_practice_view("prime_factorization", "17:ե", store)
            restored_history, restored_session = view[0], view[1]
            self.assertEqual(restored_history, session.history)
            self.assertEqual(restored_session["turn_count"], 2)
            self.assertEqual(restored_session["phase"], "awaiting_verification")
        finally:
            engine.close()

    def test_polynomial_prompt_contains_allowed_scope_but_no_future_methods(self):
        engine = ProbabilisticTutor()
        try:
            problem = engine.problem(
                "polynomial_multiplication",
                "exercise_192_a",
            )
            session = engine.new_session(
                "polynomial_multiplication",
                "exercise_192_a",
            )
            prompt = engine._prompt(problem, session, "Չգիտեմ՝ ինչից սկսել։")
            self.assertIn("g7.c2.t2_8", prompt)
            self.assertIn("polynomial_term_by_term", prompt)
            self.assertNotIn("difference_of_squares", prompt)
            self.assertNotIn("Վիետի թեորեմ", prompt)
            self.assertNotIn("future_methods", prompt)
        finally:
            engine.close()

    def test_unsafe_polynomial_reply_is_audited_and_regenerated(self):
        unsafe = ProbabilisticDecision(
            reply_hy="Կիրառիր քառակուսիների տարբերության բանաձևը։",
            intent="future_shortcut",
            assessment="question",
            phase="solving",
            complete=False,
            progress_summary_hy="Սովորողը հարցրել է կարճ եղանակի մասին։",
            assessment_summary_hy="Առաջարկվել է հետագա եղանակ։",
            confidence=0.8,
            methods_used=["difference_of_squares"],
            source_topic_ids=["g7.c6.t6_4"],
        )
        rejected = CurriculumAuditDecision(
            safe=False,
            offending_concepts_hy=["քառակուսիների տարբերության բանաձև"],
            methods_detected=["difference_of_squares"],
            evidence_summary_hy="Պատասխանը օգտագործում է §2.8-ից հետո ուսուցանվող եղանակ։",
            confidence=0.99,
        )
        safe = ProbabilisticDecision(
            reply_hy=(
                "Հիմնավորենք անդամ առ անդամ․ a-ն երկրորդ փակագծի ո՞ր "
                "անդամներով պետք է բազմապատկես։"
            ),
            intent="redirect_to_allowed_method",
            assessment="question",
            phase="solving",
            complete=False,
            progress_summary_hy="Սովորողը վերադարձվել է §2.8-ի եղանակին։",
            assessment_summary_hy="Տրվել է մեկ թույլատրելի հարց։",
            confidence=0.95,
            methods_used=["polynomial_term_by_term"],
            source_topic_ids=["g7.c2.t2_8"],
        )
        approved = CurriculumAuditDecision(
            safe=True,
            offending_concepts_hy=[],
            methods_detected=["polynomial_term_by_term"],
            evidence_summary_hy="Պատասխանը հիմնվում է միայն §2.8-ի կանոնի վրա։",
            confidence=0.99,
        )
        engine = ProbabilisticTutor()
        fake_client = _SequenceClient([unsafe, rejected, safe, approved])
        engine._client = fake_client
        session = engine.new_session(
            "polynomial_multiplication",
            "exercise_188_e",
        )
        try:
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
                result = engine.respond(
                    session,
                    "Կարո՞ղ եմ կիրառել ավելի ուշ սովորած կարճ բանաձևը։",
                )
            self.assertIs(result, safe)
            self.assertEqual(len(fake_client.models.calls), 4)
            self.assertTrue(session.last_curriculum_safe)
            self.assertEqual(session.curriculum_regenerations, 1)
            self.assertEqual(session.last_methods_used, ["polynomial_term_by_term"])
            self.assertNotIn("քառակուսիների տարբերության", session.history[-1]["content"])
        finally:
            engine.close()

    def test_learner_status_never_displays_auditor_future_concept_names(self):
        engine = ProbabilisticTutor()
        try:
            session = engine.new_session(
                "polynomial_multiplication",
                "exercise_188_e",
            )
            session.last_curriculum_safe = True
            session.last_curriculum_audit_hy = (
                "Ներքին աուդիտը համեմատել է Վիետի թեորեմի հետ։"
            )
            session.last_methods_used = ["polynomial_term_by_term"]
            status = _status_markdown(session)
            self.assertIn("§2.8", status)
            self.assertIn("անդամ առ անդամ բազմապատկում", status)
            self.assertNotIn("Վիետի", status)
        finally:
            engine.close()


if __name__ == "__main__":
    unittest.main()
