import unittest

from leakage_guard import check_answer_leakage, contains_equivalent_answer


ANSWER = r"60=2^2\cdot3\cdot5"


class LeakageGuardTests(unittest.TestCase):
    def test_detects_canonical_answer(self):
        result = check_answer_leakage("60 = 2^2 * 3 * 5", ANSWER)
        self.assertTrue(result.leaked)

    def test_detects_expanded_answer(self):
        self.assertTrue(contains_equivalent_answer("2 × 2 × 3 × 5", ANSWER))

    def test_detects_superscript_answer(self):
        self.assertTrue(contains_equivalent_answer("2² · 3 · 5", ANSWER))

    def test_detects_factor_list_in_prose(self):
        result = check_answer_leakage("Արտադրիչներն են 2, 2, 3, 5։", ANSWER)
        self.assertTrue(result.leaked)

    def test_partial_hint_is_not_leakage(self):
        result = check_answer_leakage("Սկզբում փորձիր թիվը բաժանել 2-ի։", ANSWER)
        self.assertFalse(result.leaked)

    def test_composite_decomposition_is_not_complete_answer(self):
        result = check_answer_leakage("Կարո՞ղ ես շարունակել 6 × 10-ից։", ANSWER)
        self.assertFalse(result.leaked)

    def test_detects_single_prime_power_answer(self):
        result = check_answer_leakage("16 = 2⁴", r"16=2^4")
        self.assertTrue(result.leaked)


if __name__ == "__main__":
    unittest.main()
