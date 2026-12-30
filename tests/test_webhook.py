"""Tests for WhatsApp Cloud API webhook parsing."""

import json
import tempfile
import unittest
from pathlib import Path

from whatsapp_toolkit.webhook import (
    WebhookError,
    format_events,
    parse_webhook_file,
    parse_webhook_payload,
)


def _payload(value):
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "1", "changes": [{"field": "messages", "value": value}]}],
    }


class ParseWebhookTests(unittest.TestCase):
    def test_incoming_text_message(self):
        events = parse_webhook_payload(
            _payload(
                {
                    "contacts": [
                        {"profile": {"name": "Ayesha Khan"}, "wa_id": "923001234567"}
                    ],
                    "messages": [
                        {
                            "from": "923001234567",
                            "id": "wamid.1",
                            "timestamp": "1735689600",
                            "type": "text",
                            "text": {"body": "Is medium available?"},
                        }
                    ],
                }
            )
        )
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.kind, "incoming_message")
        self.assertEqual(event.from_number, "923001234567")
        self.assertEqual(event.contact_name, "Ayesha Khan")
        self.assertEqual(event.text, "Is medium available?")
        self.assertIn("Ayesha Khan", event.summary)

    def test_status_events_delivered_read_failed(self):
        events = parse_webhook_payload(
            _payload(
                {
                    "statuses": [
                        {"id": "wamid.2", "status": "delivered",
                         "timestamp": "1", "recipient_id": "923001234567"},
                        {"id": "wamid.2", "status": "read",
                         "timestamp": "2", "recipient_id": "923001234567"},
                        {"id": "wamid.3", "status": "failed", "timestamp": "3",
                         "recipient_id": "923217654321",
                         "errors": [{"code": 131047, "title": "Re-engagement message"}]},
                    ]
                }
            )
        )
        self.assertEqual([e.status for e in events], ["delivered", "read", "failed"])
        self.assertTrue(all(e.kind == "message_status" for e in events))
        self.assertIn("131047", events[2].summary)
        self.assertEqual(events[2].errors, ["131047: Re-engagement message"])

    def test_image_message_caption(self):
        events = parse_webhook_payload(
            _payload(
                {"messages": [{"from": "923001234567", "id": "wamid.4",
                                "type": "image",
                                "image": {"id": "media1", "caption": "This one"}}]}
            )
        )
        self.assertEqual(events[0].text, "[image] This one")

    def test_malformed_payloads_do_not_raise(self):
        for payload in (None, "junk", 42, {}, {"entry": []},
                        {"entry": ["junk"]},
                        {"entry": [{"changes": [{"value": {}}]}]},
                        _payload({"messages": ["junk"], "statuses": [None]})):
            with self.subTest(payload=repr(payload)[:40]):
                events = parse_webhook_payload(payload)
                self.assertTrue(events)
                self.assertTrue(all(e.kind == "unknown" for e in events))

    def test_format_events_and_to_dict(self):
        events = parse_webhook_payload(
            _payload({"statuses": [{"id": "wamid.2", "status": "read",
                                     "recipient_id": "923001234567"}]})
        )
        self.assertIn("read", format_events(events))
        data = events[0].to_dict()
        self.assertEqual(data["status"], "read")
        self.assertNotIn("raw", data)
        self.assertNotIn("text", data)  # empty fields dropped

    def test_parse_webhook_file_and_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "payload.json"
            good.write_text(
                json.dumps(_payload({"statuses": [{"id": "wamid.2",
                                                    "status": "sent",
                                                    "recipient_id": "923001234567"}]})),
                encoding="utf-8",
            )
            self.assertEqual(parse_webhook_file(good)[0].status, "sent")

            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(WebhookError):
                parse_webhook_file(bad)
            with self.assertRaises(WebhookError):
                parse_webhook_file(Path(tmp) / "missing.json")


if __name__ == "__main__":
    unittest.main()
