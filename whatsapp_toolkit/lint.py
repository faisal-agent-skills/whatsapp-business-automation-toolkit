"""Compliance linting for WhatsApp marketing message templates.

These are pre-flight heuristics, not a guarantee of approval: WhatsApp
reviews templates against its commerce and messaging policies, and bulk
messaging people who never opted in risks number bans. The linter flags the
most common self-inflicted problems -- shouting, emoji/link stuffing,
missing opt-out instructions, deceptive prize/scam phrasing and URL
shorteners (which hide the real destination and are commonly blocked).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

from .templates import TEMPLATE_BODY_LIMIT, find_placeholders

URL_SHORTENERS = (
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "rb.gy", "cutt.ly",
    "is.gd", "buff.ly", "shorturl.at", "rebrand.ly", "bl.ink", "s.id",
)

DECEPTIVE_PHRASES = (
    "you won", "you have won", "you've won", "claim your prize",
    "claim your reward", "free money", "guaranteed income",
    "guaranteed profit", "double your money", "risk-free profit",
    "winner winner", "you are the winner", "you're the winner",
    "lottery winner", "send your password", "verify your password",
    "bank account details", "100% free money", "get rich quick",
    "work from home and earn", "crypto giveaway",
)

_OPT_OUT_RE = re.compile(
    r"\b(stop|opt[\s-]?out|unsubscribe|no longer wish|reply\s+stop)\b",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s)]+|www\.[^\s)]+", re.IGNORECASE)
# Broad emoji ranges (pictographs, emoticons, symbols, flags, dingbats).
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF"
    "\U00002190-\U000021FF\U00002B00-\U00002BFF️]"
)

MAX_EMOJIS = 5
MAX_LINKS = 2
MAX_EXCLAMATIONS = 3


@dataclass
class LintFinding:
    """One lint result. ``severity`` is ``error`` or ``warning``."""

    rule: str
    severity: str
    message: str

    def to_dict(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "message": self.message}


def _check_shouting(text: str, findings: List[LintFinding]) -> None:
    words = re.findall(r"[A-Za-z]{3,}", text)
    caps_words = [w for w in words if w.isupper()]
    letters = [c for c in text if c.isalpha()]
    caps_ratio = (
        sum(1 for c in letters if c.isupper()) / len(letters) if letters else 0.0
    )
    consecutive = re.search(r"(?:\b[A-Z]{3,}\b[\s,]+){2,}\b[A-Z]{3,}\b", text)
    if (len(letters) >= 20 and caps_ratio > 0.5) or consecutive:
        findings.append(
            LintFinding(
                "all-caps-shouting",
                "warning",
                f"Template looks like shouting ({len(caps_words)} ALL-CAPS "
                "words). Use normal sentence case; shouting reads as spam.",
            )
        )


def check_template(text: str) -> List[LintFinding]:
    """Lint a marketing template, returning findings (empty list = clean)."""
    findings: List[LintFinding] = []
    stripped = text.strip()
    if not stripped:
        return [LintFinding("empty-template", "error", "Template is empty.")]

    _check_shouting(stripped, findings)

    emojis = _EMOJI_RE.findall(stripped)
    if len(emojis) > MAX_EMOJIS:
        findings.append(
            LintFinding(
                "excessive-emojis",
                "warning",
                f"Template contains {len(emojis)} emojis (soft limit "
                f"{MAX_EMOJIS}). Emoji stuffing is a common spam signal.",
            )
        )

    urls = _URL_RE.findall(stripped)
    if len(urls) > MAX_LINKS:
        findings.append(
            LintFinding(
                "excessive-links",
                "warning",
                f"Template contains {len(urls)} links (soft limit "
                f"{MAX_LINKS}). Keep one clear call-to-action link.",
            )
        )
    lowered = stripped.lower()
    for shortener in URL_SHORTENERS:
        if shortener in lowered:
            findings.append(
                LintFinding(
                    "url-shortener",
                    "error",
                    f"Template uses URL shortener {shortener!r}. WhatsApp "
                    "often blocks shortened links; use your full domain.",
                )
            )

    if not _OPT_OUT_RE.search(stripped):
        findings.append(
            LintFinding(
                "missing-opt-out",
                "error",
                "No opt-out instruction found. Add a line such as "
                "'Reply STOP to opt out' to every marketing template.",
            )
        )

    for phrase in DECEPTIVE_PHRASES:
        if phrase in lowered:
            findings.append(
                LintFinding(
                    "deceptive-phrase",
                    "error",
                    f"Template contains deceptive phrase {phrase!r}, which "
                    "matches scam/prize patterns WhatsApp rejects and bans for.",
                )
            )

    exclamations = stripped.count("!")
    if exclamations > MAX_EXCLAMATIONS or "!!!" in stripped:
        findings.append(
            LintFinding(
                "excessive-exclamation",
                "warning",
                f"Template has {exclamations} exclamation marks. Tone it "
                "down; repeated '!!!' reads as spam.",
            )
        )

    if len(stripped) > TEMPLATE_BODY_LIMIT:
        findings.append(
            LintFinding(
                "template-too-long",
                "error",
                f"Template is {len(stripped)} characters, over the WhatsApp "
                f"template body limit of {TEMPLATE_BODY_LIMIT}.",
            )
        )

    placeholders = find_placeholders(stripped)
    if len(placeholders) > 10:
        findings.append(
            LintFinding(
                "too-many-placeholders",
                "warning",
                f"Template has {len(placeholders)} placeholders; simplify "
                "so each variable is meaningful.",
            )
        )
    return findings


def format_findings(findings: List[LintFinding]) -> str:
    """Human-readable lint report."""
    if not findings:
        return "Template check passed: no compliance risks found."
    lines = [f"Template check found {len(findings)} issue(s):"]
    for finding in findings:
        lines.append(f"  [{finding.severity}] {finding.rule}: {finding.message}")
    return "\n".join(lines)
