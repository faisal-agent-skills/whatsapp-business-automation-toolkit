"""Command-line interface: ``python -m whatsapp_toolkit <subcommand>``.

Subcommands:
    validate-contacts  Clean a contacts CSV (normalize, de-dupe, opt-in).
    render-template    Render a template from JSON vars, or per-contact
                       from a CSV into a dry-run JSONL outbox. Never sends.
    parse-webhook      Turn a WhatsApp Cloud API webhook payload into
                       readable events.
    check-template     Lint a marketing template for compliance risks.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .contacts import (
    ContactError,
    load_contacts,
    validate_contacts_file,
    write_clean_csv,
)
from .lint import check_template, format_findings
from .templates import (
    TemplateError,
    render_for_contacts,
    render_template,
    template_warnings,
    write_outbox_jsonl,
)
from .webhook import WebhookError, format_events, parse_webhook_file

EXIT_OK = 0
EXIT_LINT_ERRORS = 1
EXIT_USAGE_ERROR = 2


def _read_text(path: str, label: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Cannot read {label} {path}: {exc}") from exc


def _warn(messages: Sequence[str]) -> None:
    for message in messages:
        print(f"Warning: {message}", file=sys.stderr)


def cmd_validate_contacts(args: argparse.Namespace) -> int:
    """Validate a contacts CSV and write the clean, opted-in list."""
    result = validate_contacts_file(args.contacts, args.country_code)
    output = args.output or str(
        Path(args.contacts).with_name(Path(args.contacts).stem + ".clean.csv")
    )
    write_clean_csv(result, output)
    if args.report:
        report_path = Path(args.report)
        if report_path.suffix.lower() == ".json":
            payload = dict(result.summary, output=output)
            report_path.write_text(
                json.dumps(payload, indent=2) + "\n", encoding="utf-8"
            )
        else:
            report_path.write_text(result.summary_text() + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(dict(result.summary, output=output), indent=2))
    else:
        print(result.summary_text())
        print(f"Clean contacts written to {output}")
        print("Only message contacts who explicitly opted in.")
    return EXIT_OK


def cmd_render_template(args: argparse.Namespace) -> int:
    """Render a template from JSON vars or per-contact into a dry-run outbox."""
    template = _read_text(args.template, "template").strip("\n")
    _warn(template_warnings(template))

    if args.contacts:
        rows, fieldnames = load_contacts(args.contacts)
        entries, skipped = render_for_contacts(
            template, rows, fieldnames, args.country_code
        )
        outbox = args.outbox or "outbox.jsonl"
        write_outbox_jsonl(entries, outbox)
        _warn(skipped)
        print(
            f"Dry run only -- nothing was sent. Wrote {len(entries)} "
            f"message(s) to {outbox}; skipped {len(skipped)} row(s)."
        )
        return EXIT_OK

    variables = {}
    if args.vars:
        try:
            variables = json.loads(_read_text(args.vars, "vars file"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{args.vars} is not valid JSON: {exc}") from exc
        if not isinstance(variables, dict):
            raise ValueError(f"{args.vars} must contain a JSON object of variables")
    rendered = render_template(template, variables)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        print(f"Rendered message written to {args.output} (dry run; not sent).")
    else:
        print(rendered)
    return EXIT_OK


def cmd_parse_webhook(args: argparse.Namespace) -> int:
    """Parse a WhatsApp Cloud API webhook payload into readable events."""
    events = parse_webhook_file(args.payload)
    if args.json:
        text = json.dumps([event.to_dict() for event in events], indent=2)
    else:
        text = format_events(events)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print(f"Wrote {len(events)} event(s) to {args.output}")
    else:
        print(text)
    return EXIT_OK


def cmd_check_template(args: argparse.Namespace) -> int:
    """Lint a marketing template; exit 1 when any error-severity issue exists."""
    template = _read_text(args.template, "template")
    findings = check_template(template)
    if args.json:
        print(json.dumps([finding.to_dict() for finding in findings], indent=2))
    else:
        print(format_findings(findings))
    if any(finding.severity == "error" for finding in findings):
        return EXIT_LINT_ERRORS
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser (also used by tests for smoke checks)."""
    parser = argparse.ArgumentParser(
        prog="whatsapp_toolkit",
        description=(
            "WhatsApp Business Automation Toolkit: validate contacts, render "
            "templates (dry-run only, never sends), parse Cloud API webhooks "
            "and lint marketing templates."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate-contacts",
        help="Normalize, de-duplicate and opt-in-filter a contacts CSV",
    )
    validate.add_argument("contacts", help="Input contacts CSV file")
    validate.add_argument(
        "--country-code",
        default="92",
        help="Default country code for local numbers (default: 92)",
    )
    validate.add_argument(
        "--output",
        help="Clean CSV output path (default: <input-stem>.clean.csv)",
    )
    validate.add_argument(
        "--report", help="Also write the summary report here (.json for JSON)"
    )
    validate.add_argument("--json", action="store_true", help="Print summary as JSON")
    validate.set_defaults(func=cmd_validate_contacts)

    render = subparsers.add_parser(
        "render-template",
        help="Render a {{placeholder}} template (dry-run; never sends)",
    )
    render.add_argument("template", help="Template text file")
    render.add_argument("--vars", help="JSON file with template variables")
    render.add_argument(
        "--contacts",
        help="Render per-contact from this CSV instead of --vars",
    )
    render.add_argument(
        "--outbox",
        help="JSONL dry-run outbox path for --contacts (default: outbox.jsonl)",
    )
    render.add_argument(
        "--output", help="Write the single rendered message here instead of stdout"
    )
    render.add_argument(
        "--country-code",
        default="92",
        help="Default country code for contact numbers (default: 92)",
    )
    render.set_defaults(func=cmd_render_template)

    webhook = subparsers.add_parser(
        "parse-webhook", help="Parse a WhatsApp Cloud API webhook payload JSON"
    )
    webhook.add_argument("payload", help="Webhook payload JSON file")
    webhook.add_argument("--json", action="store_true", help="Output events as JSON")
    webhook.add_argument("--output", help="Write events here instead of stdout")
    webhook.set_defaults(func=cmd_parse_webhook)

    check = subparsers.add_parser(
        "check-template", help="Lint a marketing template for compliance risks"
    )
    check.add_argument("template", help="Template text file")
    check.add_argument("--json", action="store_true", help="Output findings as JSON")
    check.set_defaults(func=cmd_check_template)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point. Returns a process exit code; never tracebacks."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "vars", None) and getattr(args, "contacts", None):
        parser.error("render-template: use either --vars or --contacts, not both")
    try:
        return int(args.func(args))
    except (ContactError, TemplateError, WebhookError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_USAGE_ERROR
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_USAGE_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
