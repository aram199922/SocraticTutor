import copy
import json
import unittest

from curriculum import CurriculumCatalog
from curriculum_boundary import CurriculumBoundaryCatalog


class CurriculumBoundaryTests(unittest.TestCase):
    def setUp(self):
        catalog = CurriculumCatalog()
        subject = catalog.subject("polynomial_multiplication")
        self.scope = json.loads(
            subject.curriculum_scope_path.read_text(encoding="utf-8")
        )
        self.boundary = CurriculumBoundaryCatalog()

    def test_hybrid_and_probabilistic_subject_sets_are_separate(self):
        catalog = CurriculumCatalog()
        hybrid_ids = {subject.subject_id for subject in catalog.subjects()}
        probabilistic_ids = {
            subject.subject_id
            for subject in catalog.subjects("probabilistic")
        }
        self.assertNotIn("polynomial_multiplication", hybrid_ids)
        self.assertIn("polynomial_multiplication", probabilistic_ids)

    def test_scope_is_anchored_to_grade_7_section_2_8(self):
        self.boundary.validate_scope(self.scope)
        cutoff = self.boundary.topic(self.scope["current_topic_id"])
        self.assertEqual(cutoff.grade, 7)
        self.assertEqual(cutoff.topic_number, "2.8")
        self.assertEqual(cutoff.title_hy, "Բազմանդամների արտադրյալը")

    def test_every_prerequisite_is_at_or_before_cutoff(self):
        cutoff = self.boundary.topic(self.scope["current_topic_id"])
        for prerequisite in self.scope["prerequisites"]:
            topic = self.boundary.topic(prerequisite["topic_id"])
            self.assertLessEqual(topic.position, cutoff.position)

    def test_every_declared_future_topic_is_after_cutoff(self):
        cutoff = self.boundary.topic(self.scope["current_topic_id"])
        for topic_id in self.scope["future_topic_ids"]:
            topic = self.boundary.topic(topic_id)
            self.assertGreater(topic.position, cutoff.position)

    def test_future_topic_cannot_be_declared_as_prerequisite(self):
        invalid = copy.deepcopy(self.scope)
        invalid["prerequisites"].append(
            {
                "topic_id": "g8.c2.t2_3",
                "knowledge_hy": ["Քառակուսային հավասարում"],
            }
        )
        with self.assertRaisesRegex(ValueError, "after cutoff"):
            self.boundary.validate_scope(invalid)

    def test_generation_context_does_not_contain_future_knowledge(self):
        context = self.boundary.generation_context(self.scope)
        serialized = json.dumps(context, ensure_ascii=False)
        self.assertIn("անդամ առ անդամ բազմապատկում", serialized)
        self.assertNotIn("քառակուսիների տարբերության բանաձև", serialized)
        self.assertNotIn("Վիետի թեորեմ", serialized)
        self.assertNotIn("future_methods", context)


if __name__ == "__main__":
    unittest.main()
