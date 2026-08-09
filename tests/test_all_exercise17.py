import unittest
from unittest.mock import patch

import app
from evaluate_exercise17 import run_evaluation
from factorization_math import (
    canonical_expression,
    expanded_expression,
    prime_factors,
    smallest_prime_divisor,
)
from tutor_engine import TutorEngine


class AllExercise17Tests(unittest.TestCase):
    def setUp(self):
        self.engine = TutorEngine(use_llm=False)
        self.previous_app_use_llm = app.engine.use_llm
        app.engine.use_llm = False

    def tearDown(self):
        self.engine.close()
        app.engine.use_llm = self.previous_app_use_llm

    def test_all_six_items_have_working_guided_paths(self):
        for item in self.engine.kb.exercise("17")["items"]:
            label = item["label"]
            target = int(item["value"])
            session = self.engine.new_session("17", label)

            while session.current_quotient and session.current_quotient > 1:
                current = session.current_quotient
                divisor = smallest_prime_divisor(current)
                choose = self.engine.respond(session, str(divisor))
                self.assertEqual(choose.intent, "divide_by_selected_prime")
                quotient = current // divisor
                divide = self.engine.respond(session, str(quotient))
                self.assertIn(divide.intent, {"choose_next_prime", "request_canonical_form"})

            self.assertEqual(session.found_factors, prime_factors(target))
            self.assertEqual(session.step, "canonical")

            canonical = canonical_expression(target, " * ")
            solved = self.engine.respond(session, f"{target} = {canonical}")
            self.assertEqual(solved.intent, "verify_correct_answer")
            self.assertEqual(session.phase, "awaiting_verification")

            expanded = expanded_expression(target, " * ")
            verified = self.engine.respond(session, f"{expanded} = {target}")
            self.assertEqual(verified.intent, "finish_verified_solution")
            self.assertEqual(session.phase, "finished")

    def test_ninety_scenario_evaluation(self):
        results = run_evaluation(verbose=False)
        self.assertEqual(len(results), 90)
        failed = [result for result in results if not result.passed]
        self.assertEqual(failed, [])

    def test_ui_exposes_all_six_items(self):
        self.assertEqual(len(app.SELECTOR_CHOICES), 7)
        self.assertEqual(
            [choice[0] for choice in app.SELECTOR_CHOICES[:-1]],
            [f"Խնդիր {index}" for index in range(1, 7)],
        )
        self.assertEqual(app.SELECTOR_CHOICES[-1][0], "Ստանալ նոր խնդիր")
        self.assertEqual(app.ITEM_LABELS, ["ա", "բ", "գ", "դ", "ե", "զ"])

    def test_initial_chat_message_matches_selected_problem(self):
        first = app._initial_message("ա")
        fourth = app._initial_message("դ")

        self.assertIn("Խնդիր 1", first)
        self.assertIn("16 թիվը", first)
        self.assertIn("Խնդիր 4", fourth)
        self.assertIn("96 թիվը", fourth)
        self.assertNotEqual(first, fourth)

    def test_problem_change_resets_state_and_content(self):
        (
            problem,
            history,
            state,
            status,
            progress,
            source,
            factor_path,
            brain,
            celebration,
            _,
        ) = app.change_problem("դ")
        self.assertIn("96", problem)
        self.assertIn("96", history[0]["content"])
        self.assertEqual(state["target"], 96)
        self.assertEqual(state["found_factors"], [])
        self.assertIn("դեռ չկան", progress)
        self.assertIn("17դ", source)
        self.assertIn("պատրաստ", status)
        self.assertIn("factor-node current", factor_path)
        self.assertEqual(brain, "")
        self.assertEqual(celebration, "")

    def test_next_problem_resets_progress(self):
        session = self.engine.new_session("17", "գ")
        self.engine.respond(session, "2")
        result = app.next_problem(session.to_dict())
        selector_update, problem, _, state, _, progress, _, _, _, _, _ = result
        self.assertEqual(selector_update["value"], "դ")
        self.assertIn("96", problem)
        self.assertEqual(state["found_factors"], [])
        self.assertIn("դեռ չկան", progress)

    def test_solved_problem_is_restored_after_switching_away_and_back(self):
        session = self.engine.new_session("17", "ե")
        self.engine.respond(session, "126 = 2 * 3^2 * 7")
        self.engine.respond(session, "2 * 3 * 3 * 7 = 126")
        self.assertEqual(session.phase, "finished")
        solved_history = [
            {"role": "assistant", "content": "126"},
            {"role": "user", "content": "126 = 2 * 3^2 * 7"},
            {"role": "assistant", "content": "Խնդիրն ավարտված է։"},
        ]

        _, other_history, other_state, _, _, _, _, _, _, store = app.change_problem(
            "զ", session.to_dict(), solved_history, {}
        )
        self.assertEqual(other_state["phase"], "solving")

        _, history, returned_state, _, progress, _, factor_path, _, celebration, _ = app.change_problem(
            "ե", other_state, other_history, store
        )
        self.assertEqual(returned_state["target"], 126)
        self.assertEqual(returned_state["phase"], "finished")
        self.assertEqual(returned_state["found_factors"], [2, 3, 3, 7])
        self.assertIn("ավարտված", progress)
        self.assertEqual(history, solved_history)
        self.assertIn("÷ 7", factor_path)
        self.assertIn("ավարտված է", celebration)

    def test_reset_discards_only_selected_problem_progress(self):
        session = self.engine.new_session("17", "ե")
        self.engine.respond(session, "126 = 2 * 3^2 * 7")
        self.engine.respond(session, "2 * 3 * 3 * 7 = 126")
        _, _, _, _, _, _, _, _, _, store = app.change_problem(
            "զ", session.to_dict(), [{"role": "assistant", "content": "done"}], {}
        )

        _, history, state, status, progress, _, _, _, celebration, store, selector_update = app.reset_problem("ե", store)
        self.assertEqual(state["phase"], "solving")
        self.assertEqual(state["found_factors"], [])
        self.assertIn("դեռ չկան", progress)
        self.assertIn("պատրաստ", status)
        self.assertIn("126", history[0]["content"])
        self.assertEqual(celebration, "")
        self.assertNotIn("✓ Խնդիր 5", str(selector_update["choices"]))

        _, _, other_state, _, _, _, _, _, _, _ = app.change_problem(
            "զ", state, history, store
        )
        self.assertEqual(other_state["target"], 75)

    def test_submit_discards_state_from_different_selected_problem(self):
        stale = self.engine.new_session("17", "ե")
        self.engine.respond(stale, "126 = 2 * 3^2 * 7")
        self.engine.respond(stale, "2 * 3 * 3 * 7 = 126")
        self.assertEqual(stale.phase, "finished")

        _, history, state, _, progress, _, _, _, _, _ = app.submit_message(
            "2",
            [{"role": "assistant", "content": "old"}],
            stale.to_dict(),
            "ա",
        )
        self.assertEqual(state["target"], 16)
        self.assertEqual(state["phase"], "solving")
        self.assertEqual(state["step"], "compute_quotient")
        self.assertIn("16", history[0]["content"])
        self.assertNotIn("ավարտված", progress)

    def test_factor_path_reveals_only_established_steps(self):
        session = self.engine.new_session("17", "ե")
        initial = app._factor_path_html(session)
        self.assertIn(">126<", initial)
        self.assertNotIn("÷ 2", initial)
        self.assertNotIn("63", initial)

        self.engine.respond(session, "2")
        pending = app._factor_path_html(session)
        self.assertIn("÷ 2", pending)
        self.assertIn(">?<", pending)
        self.assertNotIn("63", pending)

        self.engine.respond(session, "63")
        discovered = app._factor_path_html(session)
        self.assertIn("÷ 2", discovered)
        self.assertIn(">63<", discovered)

    def test_completion_adds_selector_badge_and_celebration(self):
        session = self.engine.new_session("17", "ե")
        history = app._initial_history("ե")
        _, history, state, _, _, _, _, _, store, _ = app.submit_message(
            "126 = 2 * 3^2 * 7", history, session.to_dict(), "ե", {}, "offline"
        )
        result = app.submit_message(
            "2 * 3 * 3 * 7 = 126", history, state, "ե", store, "offline"
        )
        _, _, state, _, _, factor_path, brain, celebration, store, selector_update = result
        self.assertEqual(state["phase"], "finished")
        self.assertIn("Ամբողջ ուղին", factor_path)
        self.assertEqual(brain, "")
        self.assertIn("ավարտված է", celebration)
        self.assertIn("✓ Խնդիր 5", str(selector_update["choices"]))
        self.assertEqual(
            store[app._problem_store_key("ե")]["session"]["phase"],
            "finished",
        )

    def test_offline_presenter_mode_never_calls_gemini(self):
        session = self.engine.new_session("17", "ե")
        with patch.object(
            app.engine,
            "_generate_with_gemini",
            side_effect=AssertionError("Gemini must not be called in offline mode"),
        ) as generate:
            result = app.submit_message(
                "Չգիտեմ", app._initial_history("ե"), session.to_dict(), "ե", {}, "offline"
            )
        generate.assert_not_called()
        self.assertIn("deterministic_fallback", result[3])

if __name__ == "__main__":
    unittest.main()
