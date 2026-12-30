"""Contact-list validation: phone normalization, de-duplication, opt-in.

Only contacts who have explicitly opted in to receive WhatsApp messages
should ever be messaged. This module enforces that at list-building time:
rows without a clear opt-in flag are excluded from the clean output and
counted in the summary report instead of silently slipping through.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# Header aliases accepted for the phone and opt-in columns (case-insensitive).
PHONE_COLUMNS = ("phone", "phone_number", "mobile", "whatsapp", "number", "msisdn")
OPT_IN_COLUMNS = ("opt_in", "opted_in", "opt-in", "consent", "subscribed")
NAME_COLUMNS = ("name", "full_name", "contact_name", "customer")

_TRUTHY = {"yes", "y", "true", "1", "opted_in", "opted-in", "opt_in", "opt-in", "on"}
_SEPARATORS = re.compile(r"[\s\-()./]+")
# E.164-ish: a leading +, a non-zero country-code digit, 8-15 digits total.
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


class ContactError(ValueError):
    """Raised when a contacts file cannot be processed at all."""


def normalize_phone(raw: Optional[str], country_code: str = "92") -> Optional[str]:
    """Normalize a phone number to E.164-ish ``+<digits>`` form.

    Handles ``+`` prefixes, ``00`` international prefixes, spaces, dashes,
    parentheses and dots. Numbers without an international prefix are treated
    as local numbers in ``country_code``: a single leading trunk ``0`` is
    dropped and the country code is prepended. A bare number that already
    starts with ``country_code`` and is long enough to be international is
    kept as-is.

    Returns ``None`` when the value cannot be a valid number (empty, contains
    letters, too short/long, or starts with ``+0``).
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    cc = re.sub(r"\D", "", str(country_code or ""))
    text = _SEPARATORS.sub("", text)

    if text.startswith("+"):
        digits = text[1:]
    elif text.startswith("00"):
        digits = text[2:]
    else:
        digits = text
        if not digits.isdigit():
            return None
        if cc and digits.startswith(cc) and len(digits) >= len(cc) + 9:
            # Already international, just missing the '+'.
            pass
        elif cc:
            digits = cc + digits.lstrip("0")
    if not digits.isdigit():
        return None
    candidate = "+" + digits
    return candidate if _E164_RE.match(candidate) else None


def is_valid_phone(raw: Optional[str], country_code: str = "92") -> bool:
    """Return True when ``raw`` normalizes to a valid E.164-ish number."""
    return normalize_phone(raw, country_code) is not None


def parse_opt_in(raw: Optional[str]) -> bool:
    """Interpret an opt-in cell. Anything not clearly affirmative is False.

    Compliance default: a blank, missing or ambiguous value means the
    contact has *not* opted in and must not be messaged.
    """
    if raw is None:
        return False
    return str(raw).strip().lower() in _TRUTHY


@dataclass
class ContactIssue:
    """One rejected row, with its 1-based CSV row number (header is row 1)."""

    row: int
    reason: str
    phone: str = ""


@dataclass
class ValidationResult:
    """Outcome of validating a contact list."""

    clean: List[Dict[str, str]] = field(default_factory=list)
    fieldnames: List[str] = field(default_factory=list)
    total_rows: int = 0
    invalid: List[ContactIssue] = field(default_factory=list)
    duplicates: List[ContactIssue] = field(default_factory=list)
    missing_opt_in: List[ContactIssue] = field(default_factory=list)

    @property
    def summary(self) -> Dict[str, int]:
        """Counts suitable for a report or JSON output."""
        return {
            "total_rows": self.total_rows,
            "clean_contacts": len(self.clean),
            "invalid_numbers": len(self.invalid),
            "duplicates_removed": len(self.duplicates),
            "missing_opt_in": len(self.missing_opt_in),
        }

    def summary_text(self) -> str:
        """Human-readable summary report."""
        s = self.summary
        lines = [
            "Contact validation summary",
            "--------------------------",
            f"Total rows:          {s['total_rows']}",
            f"Clean contacts:      {s['clean_contacts']}",
            f"Invalid numbers:     {s['invalid_numbers']}",
            f"Duplicates removed:  {s['duplicates_removed']}",
            f"Missing opt-in:      {s['missing_opt_in']}",
        ]
        for label, issues in (
            ("Invalid", self.invalid),
            ("Duplicate", self.duplicates),
            ("No opt-in", self.missing_opt_in),
        ):
            for issue in issues:
                lines.append(f"  [{label}] row {issue.row}: {issue.reason}")
        return "\n".join(lines)


def _find_column(fieldnames: Sequence[str], aliases: Sequence[str]) -> Optional[str]:
    lookup = {name.strip().lower(): name for name in fieldnames if name}
    for alias in aliases:
        if alias in lookup:
            return lookup[alias]
    return None


def validate_rows(
    rows: Iterable[Dict[str, str]],
    fieldnames: Sequence[str],
    country_code: str = "92",
) -> ValidationResult:
    """Validate contact rows, returning clean rows plus a full report.

    A row reaches ``clean`` only when its phone number normalizes, it is not
    a duplicate of an earlier clean row, and it has an explicit opt-in.
    Clean rows keep their original columns, with the phone column replaced
    by the normalized number and the opt-in column set to ``yes``.
    """
    phone_col = _find_column(fieldnames, PHONE_COLUMNS)
    if phone_col is None:
        raise ContactError(
            "No phone column found. Expected one of: " + ", ".join(PHONE_COLUMNS)
        )
    opt_in_col = _find_column(fieldnames, OPT_IN_COLUMNS)

    result = ValidationResult(fieldnames=list(fieldnames))
    seen: Dict[str, int] = {}
    for index, row in enumerate(rows):
        row_number = index + 2  # header occupies row 1
        if row is None or all(not str(v or "").strip() for v in row.values()):
            continue  # silently skip fully blank lines
        result.total_rows += 1
        raw_phone = str(row.get(phone_col) or "").strip()
        normalized = normalize_phone(raw_phone, country_code)
        if normalized is None:
            result.invalid.append(
                ContactIssue(row_number, f"invalid phone number {raw_phone!r}", raw_phone)
            )
            continue
        if opt_in_col is None or not parse_opt_in(row.get(opt_in_col)):
            result.missing_opt_in.append(
                ContactIssue(
                    row_number,
                    f"{normalized} has no recorded opt-in; excluded (do not message)",
                    normalized,
                )
            )
            continue
        if normalized in seen:
            result.duplicates.append(
                ContactIssue(
                    row_number,
                    f"{normalized} duplicates row {seen[normalized]}",
                    normalized,
                )
            )
            continue
        seen[normalized] = row_number
        clean_row = {name: str(row.get(name) or "").strip() for name in fieldnames}
        clean_row[phone_col] = normalized
        clean_row[opt_in_col] = "yes"
        result.clean.append(clean_row)
    return result


def validate_contacts_file(
    input_path: str | Path, country_code: str = "92"
) -> ValidationResult:
    """Read a contacts CSV file and validate it. See :func:`validate_rows`."""
    path = Path(input_path)
    try:
        handle = path.open(newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise ContactError(f"Cannot read contacts file {path}: {exc}") from exc
    with handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ContactError(f"Contacts file {path} has no header row")
        return validate_rows(reader, reader.fieldnames, country_code)


def write_clean_csv(result: ValidationResult, output_path: str | Path) -> Path:
    """Write the clean, opted-in contacts to ``output_path`` as CSV."""
    path = Path(output_path)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=result.fieldnames)
        writer.writeheader()
        writer.writerows(result.clean)
    return path


def load_contacts(path: str | Path) -> Tuple[List[Dict[str, str]], List[str]]:
    """Load raw contact rows and fieldnames from a CSV file."""
    file_path = Path(path)
    try:
        handle = file_path.open(newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise ContactError(f"Cannot read contacts file {file_path}: {exc}") from exc
    with handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ContactError(f"Contacts file {file_path} has no header row")
        rows = [
            {name: str(row.get(name) or "") for name in reader.fieldnames}
            for row in reader
        ]
        return rows, list(reader.fieldnames)
