from fractions import Fraction
import unittest
from unittest.mock import patch

import app
from curriculum import CurriculumCatalog, build_practice_adapter
from factorization_math import canonical_expression, expanded_expression, prime_factors
from generated_practice import (
    GENERATE_PROBLEM_ID,
    generated_problem_id,
    generated_spec,
    parse_generated_problem_id,
)
import probabilistic_app


class GeneratedProblemTests(unittest.TestCase):
    def setUp(self):
        self.catalog = CurriculumCatalog()
        local_id = lambda kind, difficulty, sequence: generated_problem_id(
            kind,
            difficulty,
            sequence,
        )
        self.adapter_generator = patch(
            "practice_adapters.gemini_generated_problem_id",
            side_effect=local_id,
        )
        self.probabilistic_generator = patch(
            "probabilistic_app.gemini_generated_problem_id",
            side_effect=local_id,
        )
        self.adapter_generator.start()
        self.probabilistic_generator.start()
        self.addCleanup(self.adapter_generator.stop)
        self.addCleanup(self.probabilistic_generator.stop)

    def test_generated_specs_have_verified_private_support(self):
        prime_id = generated_problem_id("prime", 2, 1)
        prime = generated_spec("prime_factorization", prime_id)
        target = int(prime.public_exercise["value"])
        self.assertEqual(
            prime.solution["answer_latex"],
            f"{target}={canonical_expression(target, r'\cdot')}",
        )
        product = 1
        for factor in prime_factors(target):
            product *= factor
        self.assertEqual(product, target)

        for problem_id in (
            generated_problem_id("word", 1, 1),
            generated_problem_id("equation", 3, 1),
        ):
            equation = generated_spec(
                "linear_equations_one_unknown",
                problem_id,
            )
            root = Fraction(str(equation.solution["answer_value"]))
            self.assertGreater(root, 0)
            self.assertGreaterEqual(len(equation.solution["reasoning"]), 3)
            self.assertGreaterEqual(len(equation.hint_ladder["levels"]), 4)

        expansion = generated_spec(
            "polynomial_multiplication",
            generated_problem_id("polynomial", 2, 1),
        )
        equation = generated_spec(
            "polynomial_multiplication",
            generated_problem_id("polyeq", 3, 1),
        )
        self.assertEqual(expansion.solution["answer_latex"], "2x^2-11x-21")
        self.assertEqual(equation.solution["answer_latex"], "x=2")
        self.assertEqual(
            equation.public_exercise["problem_kind"],
            "polynomial_equation",
        )

    def test_deterministic_dropdown_generates_and_isolates_problem(self):
        for subject_id in (
            "prime_factorization",
            "linear_equations_one_unknown",
        ):
            with self.subTest(subject_id=subject_id):
                adapter = app._practice(subject_id)
                current = adapter.default_item_label
                session = adapter.new_session(current)
                history = app._initial_history(current, subject_id)
                initial_choices = app._selector_choices({}, subject_id)
                self.assertEqual(initial_choices[-1][1], GENERATE_PROBLEM_ID)
                self.assertEqual(
                    sum(value == GENERATE_PROBLEM_ID for _, value in initial_choices),
                    1,
                )

                result = app.select_or_generate_problem(
                    GENERATE_PROBLEM_ID,
                    adapter.session_to_dict(session),
                    history,
                    {},
                    subject_id,
                )
                generated_id = result[0]["value"]
                self.assertNotEqual(generated_id, GENERATE_PROBLEM_ID)
                self.assertTrue(adapter.is_generated_item(generated_id))
                self.assertIn("Նոր խնդիր 1", result[1])
                self.assertEqual(result[0]["choices"][-1][1], GENERATE_PROBLEM_ID)
                self.assertNotIn(
                    generated_id,
                    [value for _, value in app._selector_choices({}, subject_id)],
                )

    def test_generated_deterministic_problems_complete_offline(self):
        prime = build_practice_adapter(
            self.catalog.subject("prime_factorization"),
            use_llm=False,
        )
        equation = build_practice_adapter(
            self.catalog.subject("linear_equations_one_unknown"),
            use_llm=False,
        )
        try:
            prime_id = prime.generate_item("գ", 1)
            prime_session = prime.new_session(prime_id)
            target = prime_session.target
            prime.respond(
                prime_session,
                f"{target} = {canonical_expression(target, ' * ')}",
                use_llm=False,
            )
            prime.respond(
                prime_session,
                f"{expanded_expression(target, ' * ')} = {target}",
                use_llm=False,
            )
            self.assertEqual(prime_session.phase, "finished")

            equation_id = equation.generate_item("ex_2", 1)
            equation_session = equation.new_session(equation_id)
            solution = equation.engine.kb.solution(equation_id)
            for step in solution["reasoning"][1:]:
                equation.respond(equation_session, step, use_llm=False)
            equation.respond(
                equation_session,
                solution["verification_latex"],
                use_llm=False,
            )
            self.assertEqual(equation_session.phase, "finished")
        finally:
            prime.close()
            equation.close()

    def test_generated_word_equation_hides_equation_and_answer(self):
        adapter = build_practice_adapter(
            self.catalog.subject("linear_equations_one_unknown"),
            use_llm=False,
        )
        try:
            problem_id = adapter.generate_item("apple_scales", 1)
            solution = adapter.engine.kb.solution(problem_id)
            visible = " ".join(
                [
                    adapter.selector_label(problem_id),
                    adapter.problem_markdown(problem_id),
                    adapter.initial_message(problem_id),
                    adapter.source_markdown(problem_id),
                    str(adapter.demo_prompts(problem_id)),
                ]
            )
            self.assertNotIn(solution["equation_latex"], visible)
            self.assertNotIn(solution["answer_latex"], visible)
            self.assertIn("Կազմե՛ք հավասարումը", visible)
            self.assertNotIn(
                "expression_latex",
                adapter.engine.kb.exercise(problem_id),
            )
            self.assertEqual(adapter.new_session(problem_id).expression, "")
            for equation_text in (
                solution["equation_latex"],
                "85=3x+10",
                "3*x+10=85",
                "x*3+10=85",
                "10+3x=85",
                "6x+20=170",
            ):
                with self.subTest(equation_text=equation_text):
                    valid, reason = adapter.engine._validate_candidate(
                        f"Հավասարումը {equation_text} է։",
                        solution,
                        forbid_solution_equation=True,
                    )
                    self.assertFalse(valid)
                    self.assertEqual(reason, "equation_leakage")
            for candidate in (
                f"Պատասխանը {solution['answer_latex']} է։",
                f"Արմատը {solution['answer_value']} է։",
            ):
                with self.subTest(candidate=candidate):
                    self.assertFalse(
                        adapter.engine._validate_candidate(candidate, solution)[0]
                    )

            fractional_id = adapter.generate_item("ex_2", 1)
            fractional_solution = adapter.engine.kb.solution(fractional_id)
            self.assertEqual(fractional_solution["answer_value"], "7/2")
            for candidate in (
                "Պատասխանը x=3.5 է։",
                "Արմատը 3.5 է։",
                "Արմատը 3 1/2 է։",
                "Լուծումը 3.5 է։",
                r"Լուծումը $3\frac{1}{2}$ է։",
                "Լուծումը 3½ է։",
            ):
                with self.subTest(candidate=candidate):
                    self.assertFalse(
                        adapter.engine._validate_candidate(
                            candidate,
                            fractional_solution,
                        )[0]
                    )
        finally:
            adapter.close()

    def test_difficulty_is_same_or_one_level_harder(self):
        for subject_id in (
            "prime_factorization",
            "linear_equations_one_unknown",
        ):
            adapter = app._practice(subject_id)
            current = adapter.default_item_label
            generated = adapter.generate_item(current, 2)
            parsed = parse_generated_problem_id(generated)
            self.assertIsNotNone(parsed)
            self.assertIn(parsed[1], {adapter.difficulty(current), min(3, adapter.difficulty(current) + 1)})

    def test_probabilistic_dropdown_generates_for_every_subject(self):
        for subject_id in probabilistic_app.ENGINE.subjects:
            with self.subTest(subject_id=subject_id):
                choices = probabilistic_app._problem_choices(subject_id, {})
                self.assertEqual(choices[-1][1], GENERATE_PROBLEM_ID)
                self.assertEqual(
                    sum(value == GENERATE_PROBLEM_ID for _, value in choices),
                    1,
                )
                current = probabilistic_app.ENGINE.default_problem_id(subject_id)
                session = probabilistic_app.ENGINE.new_session(subject_id, current)
                result = probabilistic_app.select_or_generate_problem(
                    subject_id,
                    GENERATE_PROBLEM_ID,
                    session.to_dict(),
                    {},
                )
                selected = result[0].value
                self.assertTrue(parse_generated_problem_id(selected))
                self.assertIn("Նոր խնդիր 1", result[3])
                self.assertEqual(result[0].choices[-1][1], GENERATE_PROBLEM_ID)
                self.assertNotIn(
                    selected,
                    [
                        value
                        for _, value in probabilistic_app._problem_choices(
                            subject_id,
                            {},
                        )
                    ],
                )

    def test_probabilistic_generated_prompt_keeps_answer_private(self):
        engine = probabilistic_app.ProbabilisticTutor()
        try:
            problem_id = engine.generate_problem_id(
                "polynomial_multiplication",
                "exercise_188_e",
                1,
            )
            problem = engine.problem("polynomial_multiplication", problem_id)
            session = engine.new_session("polynomial_multiplication", problem_id)
            visible = " ".join(
                [
                    problem.selector_label,
                    problem.prompt_hy,
                    session.history[0]["content"],
                    str(probabilistic_app._demo_prompts(
                        "polynomial_multiplication",
                        problem_id,
                    )),
                ]
            )
            answer = str(problem.private_context["solution"]["answer_latex"])
            self.assertNotIn(answer, visible)
            prompt = engine._prompt(problem, session, "Չգիտեմ՝ ինչից սկսել։")
            self.assertIn(answer, prompt)
        finally:
            engine.close()

    def test_probabilistic_privacy_guard_replaces_generated_answer(self):
        engine = probabilistic_app.ProbabilisticTutor()
        try:
            cases = (
                ("prime_factorization", "17:գ", "answer"),
                ("linear_equations_one_unknown", "apple_scales", "equation"),
                ("linear_equations_one_unknown", "apple_scales", "answer"),
                ("polynomial_multiplication", "exercise_188_e", "answer"),
            )
            for subject_id, current_id, leak_kind in cases:
                with self.subTest(subject_id=subject_id, leak_kind=leak_kind):
                    problem_id = engine.generate_problem_id(
                        subject_id,
                        current_id,
                        1,
                    )
                    problem = engine.problem(subject_id, problem_id)
                    solution = problem.private_context["solution"]
                    leaked_value = str(
                        solution[
                            "equation_latex"
                            if leak_kind == "equation"
                            else "answer_latex"
                        ]
                    )
                    decision = probabilistic_app.ProbabilisticDecision(
                        reply_hy=f"Ահա՝ {leaked_value}։",
                        intent="leaked_candidate",
                        assessment="unclear",
                        phase="solving",
                        complete=False,
                        progress_summary_hy="Դեռ լուծում է։",
                        assessment_summary_hy="Թեկնածու պատասխան։",
                        confidence=0.5,
                    )
                    guarded = engine._guard_generated_decision(
                        problem,
                        engine.new_session(subject_id, problem_id),
                        "Չգիտեմ՝ ինչից սկսել։",
                        decision,
                    )
                    self.assertEqual(guarded.intent, "privacy_safe_fallback")
                    self.assertNotEqual(guarded.reply_hy, decision.reply_hy)

            polynomial_id = engine.generate_problem_id(
                "polynomial_multiplication",
                "exercise_188_e",
                2,
            )
            polynomial = engine.problem(
                "polynomial_multiplication",
                polynomial_id,
            )
            expected = engine._polynomial_coefficients(
                polynomial.private_context["solution"]["answer_latex"]
            )
            self.assertTrue(expected)
            quadratic, linear, constant = next(iter(expected))
            reordered = f"{constant:+d}{linear:+d}x{quadratic:+d}x^2"
            self.assertTrue(engine._contains_private_answer(polynomial, reordered))

            word_id = engine.generate_problem_id(
                "linear_equations_one_unknown",
                "apple_scales",
                1,
            )
            word = engine.problem("linear_equations_one_unknown", word_id)
            root_text = str(word.private_context["solution"]["answer_value"])
            root_leak = probabilistic_app.ProbabilisticDecision(
                reply_hy=f"Արմատը {root_text} է։",
                intent="leaked_root",
                assessment="unclear",
                phase="solving",
                complete=False,
                progress_summary_hy="Դեռ լուծում է։",
                assessment_summary_hy="Թեկնածու պատասխան։",
                confidence=0.5,
            )
            guarded_root = engine._guard_generated_decision(
                word,
                engine.new_session("linear_equations_one_unknown", word_id),
                "Տուր մեկ հուշում։",
                root_leak,
            )
            self.assertEqual(guarded_root.intent, "privacy_safe_fallback")
            for equation_text in (
                "85=3x+10",
                "3*x+10=85",
                "x*3+10=85",
                "10+3x=85",
            ):
                with self.subTest(equation_text=equation_text):
                    equation_leak = root_leak.model_copy(
                        update={"reply_hy": f"Հավասարումը {equation_text} է։"}
                    )
                    guarded_equation = engine._guard_generated_decision(
                        word,
                        engine.new_session(
                            "linear_equations_one_unknown",
                            word_id,
                        ),
                        "Տուր մեկ հուշում։",
                        equation_leak,
                    )
                    self.assertEqual(
                        guarded_equation.intent,
                        "privacy_safe_fallback",
                    )

            fractional_id = engine.generate_problem_id(
                "linear_equations_one_unknown",
                "ex_2",
                1,
            )
            fractional = engine.problem(
                "linear_equations_one_unknown",
                fractional_id,
            )
            for leaked_root_text in (
                "Արմատը 3.5 է։",
                "Արմատը 3 1/2 է։",
                "Լուծումը 3.5 է։",
                r"Լուծումը $3\frac{1}{2}$ է։",
                "Լուծումը 3½ է։",
            ):
                with self.subTest(leaked_root_text=leaked_root_text):
                    fractional_leak = root_leak.model_copy(
                        update={"reply_hy": leaked_root_text}
                    )
                    guarded_fraction = engine._guard_generated_decision(
                        fractional,
                        engine.new_session(
                            "linear_equations_one_unknown",
                            fractional_id,
                        ),
                        "Տուր մեկ հուշում։",
                        fractional_leak,
                    )
                    self.assertEqual(
                        guarded_fraction.intent,
                        "privacy_safe_fallback",
                    )
            for field_name in ("assessment_summary_hy", "progress_summary_hy"):
                with self.subTest(field_name=field_name):
                    summary_leak = root_leak.model_copy(
                        update={
                            "reply_hy": "Փորձիր գրել միայն առաջին քայլը։",
                            field_name: f"Արմատը {root_text} է։",
                        }
                    )
                    guarded_summary = engine._guard_generated_decision(
                        word,
                        engine.new_session(
                            "linear_equations_one_unknown",
                            word_id,
                        ),
                        "Տուր մեկ հուշում։",
                        summary_leak,
                    )
                    self.assertEqual(
                        guarded_summary.intent,
                        "privacy_safe_fallback",
                    )
        finally:
            engine.close()

    def test_curriculum_regeneration_is_also_privacy_guarded(self):
        engine = probabilistic_app.ProbabilisticTutor()
        try:
            problem_id = engine.generate_problem_id(
                "polynomial_multiplication",
                "exercise_188_e",
                1,
            )
            problem = engine.problem("polynomial_multiplication", problem_id)
            unsafe = probabilistic_app.ProbabilisticDecision(
                reply_hy="Փորձիր տվյալ դասից դուրս կարճ եղանակ։",
                intent="unsafe_method",
                assessment="question",
                phase="solving",
                complete=False,
                progress_summary_hy="Դեռ լուծում է։",
                assessment_summary_hy="Սահմանից դուրս փորձ։",
                confidence=0.5,
            )
            leaked = probabilistic_app.ProbabilisticDecision(
                reply_hy=(
                    "Պատասխանը՝ "
                    f"{problem.private_context['solution']['answer_latex']}։"
                ),
                intent="leaked_after_regeneration",
                assessment="unclear",
                phase="solving",
                complete=False,
                progress_summary_hy="Դեռ լուծում է։",
                assessment_summary_hy="Արտահոսող փորձ։",
                confidence=0.5,
                methods_used=["polynomial_term_by_term"],
                source_topic_ids=["g7.c2.t2_8"],
            )
            rejected = probabilistic_app.CurriculumAuditDecision(
                safe=False,
                offending_concepts_hy=["սահմանից դուրս եղանակ"],
                methods_detected=[],
                evidence_summary_hy="Մերժված է։",
                confidence=1.0,
            )
            approved = probabilistic_app.CurriculumAuditDecision(
                safe=True,
                offending_concepts_hy=[],
                methods_detected=["polynomial_term_by_term"],
                evidence_summary_hy="Թույլատրելի հուշում է։",
                confidence=1.0,
            )
            session = engine.new_session("polynomial_multiplication", problem_id)
            with patch.object(
                engine,
                "_generate_decision",
                side_effect=[unsafe, leaked],
            ), patch.object(
                engine,
                "_audit_curriculum_response",
                side_effect=[rejected, approved],
            ):
                result = engine.respond(session, "Տուր մեկ հուշում։")
            self.assertEqual(result.intent, "privacy_safe_fallback")
            self.assertNotIn(
                problem.private_context["solution"]["answer_latex"],
                result.reply_hy,
            )
            self.assertEqual(session.curriculum_regenerations, 1)
        finally:
            engine.close()


if __name__ == "__main__":
    unittest.main()
