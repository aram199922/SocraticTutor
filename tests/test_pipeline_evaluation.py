import unittest
from unittest.mock import patch

import pipeline_evaluation


class PipelineEvaluationTests(unittest.TestCase):
    def test_deterministic_pipeline_report_passes_all_local_layers(self):
        report = pipeline_evaluation.run_pipeline_evaluation(include_live=False)
        self.assertEqual(report["overall_status"], "passed")
        self.assertEqual(report["summary"]["passed"], 9)
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(report["summary"]["skipped"], 1)
        self.assertEqual(len(report["checks"]), 10)
        self.assertEqual(
            {check["check_id"] for check in report["checks"]},
            {
                "kb_separation",
                "math_truth",
                "socratic_policy",
                "leakage_guard",
                "theory_lesson",
                "equation_tutor",
                "state_machine",
                "api_fallback",
                "ui_persistence",
                "live_gemini",
            },
        )

    def test_live_mode_includes_api_layer_in_score(self):
        with patch.object(
            pipeline_evaluation,
            "_live_gemini_check",
            return_value=(True, "source=gemini; model=gemini-3.5-flash"),
        ):
            report = pipeline_evaluation.run_pipeline_evaluation(include_live=True)
        self.assertEqual(report["overall_status"], "passed")
        self.assertEqual(report["summary"]["passed"], 10)
        self.assertEqual(report["summary"]["skipped"], 0)

    def test_markdown_report_contains_auditable_evidence(self):
        report = pipeline_evaluation.run_pipeline_evaluation(include_live=False)
        markdown = pipeline_evaluation.report_as_markdown(report)
        self.assertIn("# Tutor pipeline evaluation", markdown)
        self.assertIn("90/90 Socratic scenarios passed", markdown)
        self.assertIn("Theory lesson and checkpoints", markdown)
        self.assertIn("2/2 subjects gated", markdown)
        self.assertIn("8/8 theory checkpoints passed", markdown)
        self.assertIn("3/3 equations solved and verified", markdown)
        self.assertIn("simulated outage", markdown)
        self.assertIn("Overall: **PASSED**", markdown)


if __name__ == "__main__":
    unittest.main()
