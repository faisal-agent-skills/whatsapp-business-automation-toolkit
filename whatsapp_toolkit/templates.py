"""Message-template rendering (dry-run only -- nothing is ever sent).

Supports ``{{name}}``-style named placeholders as well as WhatsApp's
positional ``{{1}}``, ``{{2}}`` style. Rendering fails loudly on missing
variables so a half-personalized message can never slip into an outbox.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Tuple

from .contacts import (
    OPT_IN_COLUMNS,
    PHONE_COLUMNS,
    _find_column,
    normalize_phone,
    parse_opt_in,
)

# WhatsApp template-message body limit (characters).
TEMPLATE_BODY_LIMIT = 1024
# Above this many placeholders a template is usually a sign of over-stuffing.
PLACEHOLDER_SOFT_LIMIT = 10

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


class TemplateError(ValueError):
    """Raised when a template cannot be rendered."""


def find_placeholders(template: str) -> List[str]:
    """Return placeholder names in order of first appearance, de-duplicated."""
    seen: List[str] = []
    for name in _PLACEHOLDER_RE.findall(template):
        if name not in seen:
            seen.append(name)
    return seen


def template_warnings(template: str) -> List[str]:
    """Warnings about WhatsApp template limits for ``template``."""
    warnings: List[str] = []
    placeholders = find_placeholders(template)
    # Length is measured with placeholders collapsed to a short token, since
    # the rendered length depends on the values; the raw template length is
    # still the best pre-flight signal available.
    if len(template) > TEMPLATE_BODY_LIMIT:
        warnings.append(
            f"Template is {len(template)} characters, over the WhatsApp "
            f"template body limit of {TEMPLATE_BODY_LIMIT}."
        )
    if len(placeholders) > PLACEHOLDER_SOFT_LIMIT:
        warnings.append(
            f"Template has {len(placeholders)} placeholders "
            f"(soft limit {PLACEHOLDER_SOFT_LIMIT}); consider simplifying."
        )
    if re.search(r"\}\}\s*\{\{", template):
        warnings.append(
            "Template has adjacent placeholders with no text between them, "
            "which WhatsApp may reject."
        )
    return warnings


def render_template(template: str, variables: Mapping[str, object]) -> str:
    """Render ``template`` with ``variables``.

    Raises :class:`TemplateError` listing every missing variable; extra
    variables are ignored. Values are stringified.
    """
    placeholders = find_placeholders(template)
    missing = [name for name in placeholders if name not in variables]
    if missing:
        raise TemplateError(
            "Missing template variable(s): " + ", ".join(sorted(missing))
        )
    return _PLACEHOLDER_RE.sub(
        lambda match: str(variables[match.group(1)]), template
    )


def render_for_contacts(
    template: str,
    rows: Sequence[Mapping[str, str]],
    fieldnames: Sequence[str],
    country_code: str = "92",
) -> Tuple[List[Dict[str, str]], List[str]]:
    """Render one dry-run outbox entry per opted-in contact.

    Returns ``(entries, skipped)`` where each entry is
    ``{"to": ..., "name": ..., "message": ..., "status": "dry_run"}`` and
    ``skipped`` explains every excluded row. Rows without a recorded opt-in
    (when an opt-in column exists) and rows with an invalid phone number are
    skipped -- never messaged. A row missing a template variable is skipped
    with the reason recorded, so one bad row cannot abort the whole batch.

    This builds an outbox file for review. It does not send anything.
    """
    phone_col = _find_column(fieldnames, PHONE_COLUMNS)
    opt_in_col = _find_column(fieldnames, OPT_IN_COLUMNS)
    name_col = _find_column(fieldnames, ("name", "full_name", "contact_name"))

    entries: List[Dict[str, str]] = []
    skipped: List[str] = []
    for index, row in enumerate(rows):
        row_number = index + 2
        if opt_in_col is not None and not parse_opt_in(row.get(opt_in_col)):
            skipped.append(f"row {row_number}: no recorded opt-in; skipped")
            continue
        variables: Dict[str, object] = {
            str(key).strip(): str(value or "").strip() for key, value in row.items()
        }
        # Friendly aliases so templates can use {{name}} / {{phone}} whatever
        # the CSV headers are called.
        if name_col and "name" not in variables:
            variables["name"] = str(row.get(name_col) or "").strip()
        to = ""
        if phone_col:
            normalized = normalize_phone(row.get(phone_col), country_code)
            if normalized is None:
                skipped.append(
                    f"row {row_number}: invalid phone {row.get(phone_col)!r}; skipped"
                )
                continue
            to = normalized
            variables.setdefault("phone", normalized)
        try:
            message = render_template(template, variables)
        except TemplateError as exc:
            skipped.append(f"row {row_number}: {exc}; skipped")
            continue
        entries.append(
            {
                "to": to,
                "name": str(variables.get("name", "")),
                "message": message,
                "status": "dry_run",
            }
        )
    return entries, skipped


def write_outbox_jsonl(entries: Sequence[Mapping[str, str]], path: str | Path) -> Path:
    """Write dry-run outbox entries as JSON Lines (one JSON object per line)."""
    out_path = Path(path)
    with out_path.open("w", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return out_path
