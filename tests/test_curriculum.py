import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
from curriculum import (
    CurriculumCatalog,
    TheoryLessonEngine,
    build_practice_adapter,
    build_practice_engine,
)
from leakage_guard import check_answer_leakage
from practice_adapters import PracticeAdapter


class CurriculumTests(unittest.TestCase):
    def setUp(self):
        self.catalog = CurriculumCatalog()
        self.engine = TheoryLessonEngine(
            self.catalog,
            self.catalog.default_subject_id,
            use_llm=False,
        )

    def tearDown(self):
        self.engine.close()

    def test_catalog_builds_registered_practice_adapter(self):
        subjects = self.catalog.subjects()
        self.assertEqual(
            [subject.subject_id for subject in subjects],
            ["prime_factorization", "linear_equations_one_unknown"],
        )
        adapter = build_practice_adapter(subjects[0], use_llm=False)
        try:
            self.assertIsInstance(adapter, PracticeAdapter)
            self.assertEqual(adapter.item_labels, ["ա", "բ", "գ", "դ", "ե", "զ"])
            session = adapter.new_session("ե")
            restored = adapter.session_from_dict(adapter.session_to_dict(session))
            self.assertTrue(adapter.session_matches(restored, "ե"))
            self.assertEqual(restored.target, 126)
        finally:
            adapter.close()

        practice = build_practice_engine(subjects[0], use_llm=False)
        try:
            self.assertEqual(practice.new_session("17", "ե").target, 126)
        finally:
            practice.close()

    def test_theory_has_four_valid_data_driven_sections(self):
        self.assertEqual(self.engine.section_count, 4)
        self.assertEqual(
            [section["section_id"] for section in self.engine.sections],
            [
                "prime_numbers",
                "factorization_meaning",
                "repeated_division",
                "canonical_and_verify",
            ],
        )

    def test_theory_requires_checkpoint_before_next_section(self):
        session = self.engine.new_session()
        self.assertFalse(self.engine.next_section(session))
        wrong = self.engine.check_checkpoint(session, "one")
        self.assertFalse(wrong.correct)
        self.assertFalse(self.engine.next_section(session))
        correct = self.engine.check_checkpoint(session, "eleven")
        self.assertTrue(correct.correct)
        self.assertTrue(self.engine.next_section(session))
        self.assertEqual(session.section_index, 1)

    def test_complete_theory_path_unlocks_practice_transition(self):
        session = self.engine.new_session()
        answers = self.engine.private["checkpoint_answers"]
        for index, section in enumerate(self.engine.sections):
            checkpoint_id = section["checkpoint"]["checkpoint_id"]
            result = self.engine.check_checkpoint(
                session,
                answers[checkpoint_id]["correct_option_id"],
            )
            self.assertTrue(result.correct)
            if index < self.engine.section_count - 1:
                self.assertTrue(self.engine.next_section(session))
        self.assertTrue(session.complete)
        view = app._theory_view_updates(session)
        start_button_update = view[7]
        self.assertTrue(start_button_update["visible"])
        self.assertTrue(start_button_update["interactive"])

    def test_completed_theory_can_move_forward_while_reviewing(self):
        session = self.engine.new_session()
        answers = self.engine.private["checkpoint_answers"]
        for index, section in enumerate(self.engine.sections):
            checkpoint_id = section["checkpoint"]["checkpoint_id"]
            self.engine.check_checkpoint(
                session,
                answers[checkpoint_id]["correct_option_id"],
            )
            if index < self.engine.section_count - 1:
                self.engine.next_section(session)
        self.assertTrue(session.complete)
        self.assertTrue(self.engine.previous_section(session))
        view = app._theory_view_updates(session)
        self.assertTrue(view[6]["interactive"])
        self.assertIn("Տեսական մասը ավարտված է", view[-1])

    def test_practice_stage_is_directly_available_for_presenter_scenarios(self):
        session = self.engine.new_session()
        stage, theory_panel, practice_panel, feedback = app.switch_learning_stage(
            "practice",
            session.to_dict(),
        )
        self.assertEqual(stage["value"], "practice")
        self.assertFalse(theory_panel["visible"])
        self.assertTrue(practice_panel["visible"])
        self.assertEqual(feedback, "")

    def test_completed_checkpoint_disables_rechecking(self):
        session = self.engine.new_session()
        result = self.engine.check_checkpoint(session, "eleven")
        self.assertTrue(result.correct)
        view = app._theory_view_updates(session)
        self.assertFalse(view[-2]["interactive"])

    def test_stale_theory_state_is_normalized(self):
        session = self.engine.new_session()
        session.section_index = 999
        session.completed_sections = [
            "prime_numbers",
            "prime_numbers",
            "not_a_section",
        ]
        session.attempts = {"prime_numbers_check": "2", "unknown": 7}
        session.complete = True
        self.engine.section(session)
        self.assertEqual(session.section_index, self.engine.section_count - 1)
        self.assertEqual(session.completed_sections, ["prime_numbers"])
        self.assertEqual(session.attempts, {"prime_numbers_check": 2})
        self.assertFalse(session.complete)

    def test_duplicate_checkpoint_ids_are_rejected(self):
        first_id = self.engine.sections[0]["checkpoint"]["checkpoint_id"]
        self.engine.sections[1]["checkpoint"]["checkpoint_id"] = first_id
        with self.assertRaisesRegex(ValueError, "Duplicate theory checkpoint"):
            self.engine._validate()

    def test_unknown_catalog_schema_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": "99.0",
                        "default_subject_id": "anything",
                        "subjects": [],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Unsupported curriculum schema"):
                CurriculumCatalog(path)

    def test_explain_again_has_authored_offline_fallback(self):
        session = self.engine.new_session()
        with patch.dict(os.environ, {}, clear=True):
            explanation = self.engine.explain_again(session, use_llm=True)
        self.assertEqual(explanation.source, "deterministic_fallback")
        self.assertGreaterEqual(
            sum("\u0530" <= char <= "\u058f" for char in explanation.text),
            8,
        )
        self.assertEqual(session.section_index, 0)

    def test_gemini_theory_failure_uses_authored_fallback(self):
        session = self.engine.new_session()
        self.engine.use_llm = True
        self.engine._generate_explanation = lambda *_: (_ for _ in ()).throw(
            ConnectionError("offline")
        )
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            explanation = self.engine.explain_again(session, use_llm=True)
        self.assertEqual(explanation.source, "deterministic_fallback")
        self.assertIn("ConnectionError", explanation.error)

    def test_public_theory_does_not_contain_private_practice_answers(self):
        public_theory = json.dumps(self.engine.lesson, ensure_ascii=False)
        private_path = self.catalog.subject("prime_factorization").private_path
        private = json.loads(private_path.read_text(encoding="utf-8"))
        checked = 0
        for solution in private["solutions"]:
            answers = [solution.get("answer_latex")]
            answers.extend(item.get("answer_latex") for item in solution.get("items", []))
            for answer in (value for value in answers if value):
                checked += 1
                self.assertFalse(check_answer_leakage(public_theory, answer).leaked)
        self.assertGreaterEqual(checked, 6)

    def test_gemini_theory_prompt_contains_no_private_checkpoint_support(self):
        prompt, system_instruction = self.engine._explanation_prompt(
            self.engine.sections[0]
        )
        model_context = f"{prompt}\n{system_instruction}"
        for support in self.engine.private["checkpoint_answers"].values():
            self.assertNotIn(str(support["correct_option_id"]), model_context)
            self.assertNotIn(str(support["success_hy"]), model_context)
            self.assertNotIn(str(support["retry_hy"]), model_context)

    def test_problem_state_keys_include_subject_and_exercise(self):
        self.assertEqual(
            app._problem_store_key("ե"),
            "prime_factorization:17:ե",
        )

    def test_app_practice_shell_has_no_concrete_session_dependency(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("TutorSession", source)
        self.assertIn("build_practice_adapter", source)

    def test_catalog_discovers_subject_metadata_and_rejects_missing_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("public.json", "private.json", "theory.json", "theory_tutor.json"):
                (root / name).write_text("{}", encoding="utf-8")
            catalog_data = {
                "schema_version": "1.0",
                "default_subject_id": "mock",
                "subjects": [
                    {
                        "subject_id": "mock",
                        "title_hy": "Փորձնական թեմա",
                        "description_hy": "Թեստ",
                        "grade": 7,
                        "practice_adapter": "future_adapter",
                        "public_path": "public.json",
                        "private_path": "private.json",
                        "theory_path": "theory.json",
                        "theory_tutor_path": "theory_tutor.json",
                        "default_exercise_id": "1",
                        "default_item_label": "ա",
                    }
                ],
            }
            path = root / "catalog.json"
            path.write_text(json.dumps(catalog_data), encoding="utf-8")
            catalog = CurriculumCatalog(path)
            self.assertEqual(catalog.subjects()[0].title_hy, "Փորձնական թեմա")
            with self.assertRaisesRegex(KeyError, "No practice adapter"):
                build_practice_engine(catalog.subject("mock"), use_llm=False)


if __name__ == "__main__":
    unittest.main()
