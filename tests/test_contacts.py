"""Tests for phone normalization, de-duplication and opt-in filtering."""

import unittest

from whatsapp_toolkit.contacts import (
    ContactError,
    is_valid_phone,
    normalize_phone,
    parse_opt_in,
    validate_rows,
)

FIELDS = ["name", "phone", "opt_in"]


class NormalizePhoneTests(unittest.TestCase):
    def test_plus_prefix_with_spaces_and_dashes(self):
        self.assertEqual(normalize_phone("+92 300-123 4567"), "+923001234567")

    def test_double_zero_international_prefix(self):
        self.assertEqual(normalize_phone("0092 300 1234567"), "+923001234567")

    def test_local_number_uses_default_country_code(self):
        self.assertEqual(normalize_phone("0300 1234567", "92"), "+923001234567")

    def test_local_number_other_country_code(self):
        self.assertEqual(normalize_phone("07123 456789", "44"), "+447123456789")

    def test_bare_international_number_gets_plus(self):
        self.assertEqual(normalize_phone("923001234567", "92"), "+923001234567")

    def test_parentheses_and_dots(self):
        self.assertEqual(normalize_phone("(+92) 300.123.4567"), "+923001234567")

    def test_invalid_numbers_return_none(self):
        for raw in ("", None, "12345", "abc-def", "+0123456789", "+92 300", "++923001234567"):
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_phone(raw))
                self.assertFalse(is_valid_phone(raw))

    def test_too_long_number_is_invalid(self):
        self.assertIsNone(normalize_phone("+923001234567890123"))


class OptInTests(unittest.TestCase):
    def test_affirmative_values(self):
        for value in ("yes", "YES", "true", "1", "y", "opted_in"):
            with self.subTest(value=value):
                self.assertTrue(parse_opt_in(value))

    def test_missing_or_negative_values_are_not_opted_in(self):
        for value in ("", None, "no", "false", "0", "maybe", "pending"):
            with self.subTest(value=value):
                self.assertFalse(parse_opt_in(value))


class ValidateRowsTests(unittest.TestCase):
    def test_dedupe_opt_in_and_invalid_filtering(self):
        rows = [
            {"name": "Ayesha", "phone": "+92 300 1234567", "opt_in": "yes"},
            {"name": "Bilal", "phone": "0300-7654321", "opt_in": "true"},
            # Same number as row 2 in a different format -> duplicate.
            {"name": "Ayesha again", "phone": "00923001234567", "opt_in": "yes"},
            {"name": "No consent", "phone": "+92 321 5550100", "opt_in": "no"},
            {"name": "Blank consent", "phone": "+92 345 5550142", "opt_in": ""},
            {"name": "Bad number", "phone": "12345", "opt_in": "yes"},
        ]
        result = validate_rows(rows, FIELDS, country_code="92")
        self.assertEqual(
            result.summary,
            {
                "total_rows": 6,
                "clean_contacts": 2,
                "invalid_numbers": 1,
                "duplicates_removed": 1,
                "missing_opt_in": 2,
            },
        )
        self.assertEqual(
            [row["phone"] for row in result.clean],
            ["+923001234567", "+923007654321"],
        )
        self.assertTrue(all(row["opt_in"] == "yes" for row in result.clean))
        self.assertIn("Clean contacts:", result.summary_text())

    def test_missing_opt_in_column_excludes_everyone(self):
        rows = [{"name": "Ayesha", "phone": "+923001234567"}]
        result = validate_rows(rows, ["name", "phone"])
        self.assertEqual(result.clean, [])
        self.assertEqual(result.summary["missing_opt_in"], 1)

    def test_missing_phone_column_raises(self):
        with self.assertRaises(ContactError):
            validate_rows([{"name": "Ayesha"}], ["name"])

    def test_blank_rows_are_skipped(self):
        rows = [
            {"name": "", "phone": "", "opt_in": ""},
            {"name": "Ayesha", "phone": "+923001234567", "opt_in": "yes"},
        ]
        result = validate_rows(rows, FIELDS)
        self.assertEqual(result.summary["total_rows"], 1)
        self.assertEqual(len(result.clean), 1)


if __name__ == "__main__":
    unittest.main()
