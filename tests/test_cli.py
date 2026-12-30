"""CLI smoke tests: every subcommand end to end via ``main()``."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from whatsapp_toolkit.cli import main

CONTACTS = (
    "name,phone,opt_in,city\n"
    "Ayesha Khan,+92 300 1234567,yes,Lahore\n"
    "Bilal Ahmed,0300-7654321,yes,Karachi\n"
    "No Consent,+92 321 5550100,no,Islamabad\n"
)
TEMPLATE = "Hello {{name}} from {{city}}! Reply STOP to opt out.\n"


def run_cli(argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class CliSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "contacts.csv").write_text(CONTACTS, encoding="utf-8")
        (self.dir / "template.txt").write_text(TEMPLATE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_validate_contacts(self):
        output = self.dir / "clean.csv"
        code, stdout, _ = run_cli(
            ["validate-contacts", str(self.dir / "contacts.csv"),
             "--country-code", "92", "--output", str(output)]
        )
        self.assertEqual(code, 0)
        self.assertIn("Clean contacts:      2", stdout)
        self.assertIn("Missing opt-in:      1", stdout)
        clean = output.read_text(encoding="utf-8")
        self.assertIn("+923001234567", clean)
        self.assertNotIn("No Consent", clean)

    def test_validate_contacts_json(self):
        code, stdout, _ = run_cli(
            ["validate-contacts", str(self.dir / "contacts.csv"),
             "--output", str(self.dir / "clean.csv"), "--json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["clean_contacts"], 2)

    def test_render_template_with_vars(self):
        vars_path = self.dir / "vars.json"
        vars_path.write_text(json.dumps({"name": "Ayesha", "city": "Lahore"}),
                             encoding="utf-8")
        code, stdout, _ = run_cli(
            ["render-template", str(self.dir / "template.txt"),
             "--vars", str(vars_path)]
        )
        self.assertEqual(code, 0)
        self.assertIn("Hello Ayesha from Lahore!", stdout)

    def test_render_template_missing_var_errors_cleanly(self):
        vars_path = self.dir / "vars.json"
        vars_path.write_text(json.dumps({"name": "Ayesha"}), encoding="utf-8")
        code, _, stderr = run_cli(
            ["render-template", str(self.dir / "template.txt"),
             "--vars", str(vars_path)]
        )
        self.assertEqual(code, 2)
        self.assertIn("city", stderr)
        self.assertNotIn("Traceback", stderr)

    def test_render_template_per_contact_outbox_is_dry_run(self):
        outbox = self.dir / "outbox.jsonl"
        code, stdout, stderr = run_cli(
            ["render-template", str(self.dir / "template.txt"),
             "--contacts", str(self.dir / "contacts.csv"),
             "--outbox", str(outbox)]
        )
        self.assertEqual(code, 0)
        self.assertIn("Dry run only", stdout)
        entries = [json.loads(line) for line in
                   outbox.read_text(encoding="utf-8").strip().splitlines()]
        self.assertEqual(len(entries), 2)  # no-consent row excluded
        self.assertTrue(all(e["status"] == "dry_run" for e in entries))
        self.assertIn("opt-in", stderr)

    def test_parse_webhook(self):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
                "contacts": [{"profile": {"name": "Ayesha Khan"},
                              "wa_id": "923001234567"}],
                "messages": [{"from": "923001234567", "id": "wamid.1",
                              "type": "text",
                              "text": {"body": "Price please?"}}],
                "statuses": [{"id": "wamid.2", "status": "read",
                              "recipient_id": "923001234567"}],
            }}]}],
        }
        payload_path = self.dir / "payload.json"
        payload_path.write_text(json.dumps(payload), encoding="utf-8")

        code, stdout, _ = run_cli(["parse-webhook", str(payload_path)])
        self.assertEqual(code, 0)
        self.assertIn("Price please?", stdout)
        self.assertIn("read", stdout)

        code, stdout, _ = run_cli(["parse-webhook", str(payload_path), "--json"])
        self.assertEqual(code, 0)
        events = json.loads(stdout)
        self.assertEqual([e["kind"] for e in events],
                         ["incoming_message", "message_status"])

    def test_parse_webhook_invalid_json_errors_cleanly(self):
        bad = self.dir / "bad.json"
        bad.write_text("{nope", encoding="utf-8")
        code, _, stderr = run_cli(["parse-webhook", str(bad)])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", stderr)

    def test_check_template_good_and_bad(self):
        code, stdout, _ = run_cli(
            ["check-template", str(self.dir / "template.txt")]
        )
        self.assertEqual(code, 0)
        self.assertIn("passed", stdout)

        bad = self.dir / "bad-template.txt"
        bad.write_text("YOU WON! Claim your prize at https://bit.ly/x\n",
                       encoding="utf-8")
        code, stdout, _ = run_cli(["check-template", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("missing-opt-out", stdout)
        self.assertIn("url-shortener", stdout)
        self.assertIn("deceptive-phrase", stdout)

    def test_missing_input_file_errors_cleanly(self):
        code, _, stderr = run_cli(
            ["validate-contacts", str(self.dir / "nope.csv")]
        )
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", stderr)


if __name__ == "__main__":
    unittest.main()
