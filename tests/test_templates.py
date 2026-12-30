"""Tests for template rendering and dry-run per-contact outbox building."""

import json
import tempfile
import unittest
from pathlib import Path

from whatsapp_toolkit.templates import (
    TemplateError,
    find_placeholders,
    render_for_contacts,
    render_template,
    template_warnings,
    write_outbox_jsonl,
)


class RenderTemplateTests(unittest.TestCase):
    def test_renders_named_placeholders(self):
        rendered = render_template(
            "Hello {{name}}, your offer is {{ offer }}.",
            {"name": "Ayesha", "offer": "20% off"},
        )
        self.assertEqual(rendered, "Hello Ayesha, your offer is 20% off.")

    def test_renders_positional_placeholders(self):
        self.assertEqual(
            render_template("Hi {{1}}, order {{2}} shipped", {"1": "Bilal", "2": "A-42"}),
            "Hi Bilal, order A-42 shipped",
        )

    def test_missing_variable_raises_and_names_it(self):
        with self.assertRaises(TemplateError) as ctx:
            render_template("Hello {{name}} from {{city}}", {"name": "Ayesha"})
        self.assertIn("city", str(ctx.exception))

    def test_find_placeholders_dedupes_in_order(self):
        self.assertEqual(
            find_placeholders("{{name}} {{city}} {{name}}"), ["name", "city"]
        )

    def test_warnings_for_long_template_and_many_placeholders(self):
        long_template = "x" * 1100
        self.assertTrue(any("1024" in w for w in template_warnings(long_template)))
        many = " ".join("{{v%d}}" % i for i in range(12))
        self.assertTrue(any("placeholders" in w for w in template_warnings(many)))
        self.assertEqual(template_warnings("Hello {{name}}"), [])


class RenderForContactsTests(unittest.TestCase):
    FIELDS = ["name", "phone", "opt_in", "city"]

    def test_only_opted_in_valid_contacts_are_rendered(self):
        rows = [
            {"name": "Ayesha", "phone": "0300 1234567", "opt_in": "yes", "city": "Lahore"},
            {"name": "No consent", "phone": "+923215550100", "opt_in": "no", "city": "Karachi"},
            {"name": "Bad phone", "phone": "123", "opt_in": "yes", "city": "Multan"},
            {"name": "Missing var", "phone": "+923335550199", "opt_in": "yes", "city": ""},
        ]
        entries, skipped = render_for_contacts(
            "Hello {{name}} from {{city}}", rows, self.FIELDS, country_code="92"
        )
        # The "Missing var" row has an empty city: it still renders (empty
        # string is a value), so only opt-out and bad-phone rows are skipped.
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["to"], "+923001234567")
        self.assertEqual(entries[0]["message"], "Hello Ayesha from Lahore")
        self.assertEqual(entries[0]["status"], "dry_run")
        self.assertEqual(len(skipped), 2)
        self.assertTrue(any("opt-in" in reason for reason in skipped))
        self.assertTrue(any("invalid phone" in reason for reason in skipped))

    def test_row_missing_variable_is_skipped_not_fatal(self):
        rows = [
            {"name": "Ayesha", "phone": "+923001234567", "opt_in": "yes", "city": "Lahore"},
        ]
        entries, skipped = render_for_contacts(
            "Hello {{name}}, code {{discount_code}}", rows, self.FIELDS
        )
        self.assertEqual(entries, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("discount_code", skipped[0])

    def test_write_outbox_jsonl(self):
        entries = [{"to": "+923001234567", "name": "Ayesha",
                    "message": "Hello Ayesha", "status": "dry_run"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = write_outbox_jsonl(entries, Path(tmp) / "outbox.jsonl")
            lines = path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0]), entries[0])


if __name__ == "__main__":
    unittest.main()
