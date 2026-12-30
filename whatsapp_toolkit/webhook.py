"""Parsing of WhatsApp Cloud API webhook payloads into readable events.

The Cloud API delivers webhooks shaped like::

    {"object": "whatsapp_business_account",
     "entry": [{"id": "...", "changes": [{"field": "messages", "value": {
         "metadata": {...}, "contacts": [...],
         "messages": [...],          # incoming customer messages
         "statuses": [...]}}]}]}     # sent/delivered/read/failed updates

Parsing is defensive: missing or malformed pieces become ``unknown`` events
or are skipped with the rest of the payload still processed, instead of
raising and losing the whole delivery.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


class WebhookError(ValueError):
    """Raised when a payload file cannot be read as JSON at all."""


@dataclass
class WebhookEvent:
    """One readable event extracted from a webhook payload."""

    kind: str  # "incoming_message", "message_status" or "unknown"
    summary: str
    message_id: str = ""
    from_number: str = ""
    recipient_id: str = ""
    contact_name: str = ""
    message_type: str = ""
    text: str = ""
    status: str = ""
    timestamp: str = ""
    errors: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, include_raw: bool = False) -> Dict[str, Any]:
        """Dict form for JSON output; empty fields are dropped."""
        data = asdict(self)
        if not include_raw:
            data.pop("raw", None)
        return {key: value for key, value in data.items() if value not in ("", [], None)}


def _message_text(message: Dict[str, Any]) -> str:
    """Best-effort human-readable body for an incoming message."""
    msg_type = str(message.get("type") or "")
    body = message.get(msg_type) if isinstance(message.get(msg_type), dict) else {}
    if msg_type == "text":
        return str(body.get("body") or "")
    if msg_type in ("image", "video", "document", "audio", "sticker"):
        caption = str(body.get("caption") or "")
        return f"[{msg_type}]" + (f" {caption}" if caption else "")
    if msg_type == "location":
        return f"[location] {body.get('latitude', '?')}, {body.get('longitude', '?')}"
    if msg_type == "button":
        return str(body.get("text") or "[button]")
    if msg_type == "interactive":
        reply = body.get("button_reply") or body.get("list_reply") or {}
        return str(reply.get("title") or "[interactive]")
    if msg_type == "reaction":
        return f"[reaction] {body.get('emoji') or ''}".strip()
    return f"[{msg_type or 'unknown'}]"


def _parse_message(
    message: Any, contact_names: Dict[str, str]
) -> WebhookEvent:
    if not isinstance(message, dict):
        return WebhookEvent("unknown", f"Malformed message entry: {message!r}")
    sender = str(message.get("from") or "")
    text = _message_text(message)
    name = contact_names.get(sender, "")
    who = f"{name} ({sender})" if name else (sender or "unknown sender")
    return WebhookEvent(
        kind="incoming_message",
        summary=f"Incoming {message.get('type') or 'message'} from {who}: {text}",
        message_id=str(message.get("id") or ""),
        from_number=sender,
        contact_name=name,
        message_type=str(message.get("type") or ""),
        text=text,
        timestamp=str(message.get("timestamp") or ""),
        raw=message,
    )


def _parse_status(status: Any) -> WebhookEvent:
    if not isinstance(status, dict):
        return WebhookEvent("unknown", f"Malformed status entry: {status!r}")
    state = str(status.get("status") or "unknown")
    recipient = str(status.get("recipient_id") or "")
    errors: List[str] = []
    for error in status.get("errors") or []:
        if isinstance(error, dict):
            detail = error.get("title") or error.get("message") or ""
            code = error.get("code")
            errors.append(f"{code}: {detail}".strip(": ") if code else str(detail))
        else:
            errors.append(str(error))
    summary = f"Message {status.get('id') or '?'} to {recipient or '?'}: {state}"
    if errors:
        summary += " (" + "; ".join(errors) + ")"
    return WebhookEvent(
        kind="message_status",
        summary=summary,
        message_id=str(status.get("id") or ""),
        recipient_id=recipient,
        status=state,
        timestamp=str(status.get("timestamp") or ""),
        errors=errors,
        raw=status,
    )


def parse_webhook_payload(payload: Any) -> List[WebhookEvent]:
    """Parse a decoded WhatsApp Cloud API webhook payload into events.

    Never raises on structural surprises: anything unrecognized becomes an
    ``unknown`` event so it stays visible in logs.
    """
    if not isinstance(payload, dict):
        return [WebhookEvent("unknown", f"Payload is not a JSON object: {payload!r}")]
    entries = payload.get("entry")
    if not isinstance(entries, list) or not entries:
        return [WebhookEvent("unknown", "Payload has no 'entry' list; nothing to parse")]

    events: List[WebhookEvent] = []
    for entry in entries:
        if not isinstance(entry, dict):
            events.append(WebhookEvent("unknown", f"Malformed entry: {entry!r}"))
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            events.append(WebhookEvent("unknown", "Entry has no 'changes' list"))
            continue
        for change in changes:
            if not isinstance(change, dict) or not isinstance(change.get("value"), dict):
                events.append(WebhookEvent("unknown", f"Malformed change: {change!r}"))
                continue
            value = change["value"]
            contact_names: Dict[str, str] = {}
            for contact in value.get("contacts") or []:
                if isinstance(contact, dict):
                    profile = contact.get("profile") or {}
                    if isinstance(profile, dict) and contact.get("wa_id"):
                        contact_names[str(contact["wa_id"])] = str(
                            profile.get("name") or ""
                        )
            messages = value.get("messages") or []
            statuses = value.get("statuses") or []
            if isinstance(messages, list):
                events.extend(_parse_message(m, contact_names) for m in messages)
            if isinstance(statuses, list):
                events.extend(_parse_status(s) for s in statuses)
            if not messages and not statuses:
                field_name = change.get("field") or "unknown"
                events.append(
                    WebhookEvent(
                        "unknown",
                        f"Change for field {field_name!r} contained no "
                        "messages or statuses",
                    )
                )
    return events


def parse_webhook_file(path: str | Path) -> List[WebhookEvent]:
    """Read a webhook JSON file and parse it. Invalid JSON raises cleanly."""
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise WebhookError(f"Cannot read webhook payload {file_path}: {exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WebhookError(f"{file_path} is not valid JSON: {exc}") from exc
    return parse_webhook_payload(payload)


def format_events(events: List[WebhookEvent]) -> str:
    """One readable line per event."""
    if not events:
        return "No events found in payload."
    return "\n".join(f"- {event.summary}" for event in events)
