"""Tests for marketing-template compliance lint rules."""

import unittest

from whatsapp_toolkit.lint import check_template, format_findings

GOOD = (
    "Assalam-o-Alaikum {{name}}! This week you get 20% off selected items. "
    "Order here: https://example.com/shop\n\nReply STOP to opt out."
)


def rules(findings):
    return {finding.rule for finding in findings}


class CheckTemplateTests(unittest.TestCase):
    def test_clean_template_passes(self):
        self.assertEqual(check_template(GOOD), [])
        self.assertIn("passed", format_findings([]))

    def test_missing_opt_out_is_error(self):
        findings = check_template("Hello {{name}}, 20% off this week only.")
        self.assertIn("missing-opt-out", rules(findings))
        self.assertTrue(any(f.severity == "error" for f in findings))

    def test_all_caps_shouting(self):
        findings = check_template(
            "BUY NOW BIG SALE TODAY ONLY HURRY UP EVERYONE. Reply STOP to opt out."
        )
        self.assertIn("all-caps-shouting", rules(findings))

    def test_excessive_emojis_and_links(self):
        findings = check_template(
            "Sale " + "🔥" * 8 + " https://a.example.com https://b.example.com "
            "https://c.example.com Reply STOP to opt out."
        )
        self.assertIn("excessive-emojis", rules(findings))
        self.assertIn("excessive-links", rules(findings))

    def test_url_shortener_is_error(self):
        findings = check_template(
            "Get the deal: https://bit.ly/abc123 Reply STOP to opt out."
        )
        self.assertIn("url-shortener", rules(findings))

    def test_deceptive_phrases(self):
        for text in (
            "Congratulations, you won a free phone! Reply STOP to opt out.",
            "Claim your prize now. Reply STOP to opt out.",
            "Guaranteed income from home. Reply STOP to opt out.",
        ):
            with self.subTest(text=text):
                self.assertIn("deceptive-phrase", rules(check_template(text)))

    def test_excessive_exclamation(self):
        findings = check_template("Sale!!! Today!!! Hurry!!! Reply STOP to opt out.")
        self.assertIn("excessive-exclamation", rules(findings))

    def test_empty_and_too_long_templates(self):
        self.assertIn("empty-template", rules(check_template("   ")))
        long_text = ("Hello. " * 200) + "Reply STOP to opt out."
        self.assertIn("template-too-long", rules(check_template(long_text)))


if __name__ == "__main__":
    unittest.main()
