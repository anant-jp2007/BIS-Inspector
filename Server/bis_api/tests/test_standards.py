import unittest

try:
    from bis_api.domain.standards import IS_REGEX, IS_REGEX_STRICT, _base_is, _year_of, classify_standard, normalize_is
except ModuleNotFoundError:
    from domain.standards import IS_REGEX, IS_REGEX_STRICT, _base_is, _year_of, classify_standard, normalize_is


class StandardsTests(unittest.TestCase):
    def test_normalizes_part_and_edition(self):
        self.assertEqual(normalize_is("is1356(part_1) : 1972"), "IS 1356 (Part 1):1972")
        self.assertEqual(_base_is("IS 1356 (Part 1):1972"), "IS 1356 (Part 1)")
        self.assertEqual(_year_of("IS 1356 (Part 1):1972"), 1972)

    def test_strict_extraction_ignores_lowercase_is(self):
        self.assertIsNotNone(IS_REGEX.search("is 100 mm"))
        self.assertIsNone(IS_REGEX_STRICT.search("is 100 mm"))
        self.assertIsNotNone(IS_REGEX_STRICT.search("Use IS 456:2000"))

    def test_classifies_a_test_method(self):
        self.assertEqual(classify_standard("Methods of test for concrete")["type"], "test_method")
