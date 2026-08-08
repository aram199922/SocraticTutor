import unittest

from factorization_math import (
    assess_factorization,
    canonical_expression,
    extract_integer_mentions,
    is_prime,
    prime_factors,
    smallest_prime_divisor,
)


class FactorizationMathTests(unittest.TestCase):
    def test_prime_factorizations_for_all_exercise_17_values(self):
        expected = {
            16: [2, 2, 2, 2],
            36: [2, 2, 3, 3],
            60: [2, 2, 3, 5],
            96: [2, 2, 2, 2, 2, 3],
            126: [2, 3, 3, 7],
            75: [3, 5, 5],
        }
        for value, factors in expected.items():
            with self.subTest(value=value):
                self.assertEqual(prime_factors(value), factors)
                self.assertEqual(smallest_prime_divisor(value), factors[0])

    def test_prime_detection(self):
        self.assertTrue(all(is_prime(value) for value in (2, 3, 5, 7)))
        self.assertFalse(any(is_prime(value) for value in (1, 4, 6, 9, 15)))

    def test_canonical_rendering(self):
        self.assertEqual(canonical_expression(60), "2^2 · 3 · 5")
        self.assertEqual(canonical_expression(96), "2^5 · 3")

    def test_equivalent_prime_answers(self):
        for text in (
            "60 = 2^2 * 3 * 5",
            "2 × 2 × 3 × 5",
            "5 * 3 * 2²",
        ):
            with self.subTest(text=text):
                result = assess_factorization(text, 60)
                self.assertTrue(result.prime_factors_complete)

    def test_composite_product_is_correct_but_not_prime_factorization(self):
        result = assess_factorization("60 = 6 * 10", 60)
        self.assertTrue(result.equals_target)
        self.assertFalse(result.all_terms_prime)
        self.assertFalse(result.prime_factors_complete)

    def test_wrong_product(self):
        result = assess_factorization("60 = 2 * 2 * 3 * 7", 60)
        self.assertTrue(result.found)
        self.assertEqual(result.value, 84)
        self.assertFalse(result.equals_target)

    def test_extracts_armenian_number_words(self):
        self.assertIn(30, extract_integer_mentions("Ստացա երեսուն։"))
        self.assertIn(15, extract_integer_mentions("Պատասխանը տասնհինգն է։"))
        self.assertIn(2, extract_integer_mentions("Փորձեմ երկուով։"))


if __name__ == "__main__":
    unittest.main()
