# WhatsApp Business Automation Toolkit — Broadcast List Validator, Template Renderer & Cloud API Webhook Parser (Python)

A dependency-free **Python toolkit for WhatsApp Business API / WhatsApp Cloud API automation**: validate and clean a **WhatsApp broadcast list**, render **WhatsApp message templates** in dry-run mode, parse **WhatsApp Cloud API webhook** payloads into readable events, and lint marketing templates for compliance risks before you submit them.

Built for shops, small businesses and developers who prepare WhatsApp marketing campaigns from CSV contact lists and want clean, compliant, opted-in lists — without a heavy framework. **Python 3 standard library only, zero dependencies.**

> **This tool does not send messages.** It prepares and checks your data (clean contact lists, rendered dry-run outboxes, webhook event logs). Sending happens through your own WhatsApp Business Platform / Cloud API setup, under your account and responsibility.

## Why this exists

Most WhatsApp campaign problems happen *before* sending:

- Phone numbers in five different formats (`0300-1234567`, `+92 300 1234567`, `0092...`), duplicates, and dead numbers that burn your messaging tier.
- Contacts who never opted in — messaging them risks quality-rating drops and number bans.
- Templates rejected for shouting, URL shorteners, missing opt-out lines or scam-looking phrases.
- Webhook JSON that is painful to read when debugging delivered/read/failed statuses.

This toolkit catches all four locally, in seconds.

## Features

- **`validate-contacts`** — normalize phone numbers to E.164-ish `+<country><number>` format (handles `+`, `00`, spaces, dashes, parentheses; configurable `--country-code`), remove duplicates, drop invalid numbers, and **exclude anyone without a recorded opt-in**. Outputs a clean CSV plus a summary report.
- **`render-template`** — render `{{name}}`-style (and WhatsApp positional `{{1}}`) placeholders from a JSON vars file, with hard errors on missing variables and warnings when a template exceeds WhatsApp template limits. Or render per-contact from a CSV into a **dry-run JSONL outbox** for review — nothing is sent.
- **`parse-webhook`** — parse WhatsApp Cloud API webhook JSON into readable events: incoming messages (text, image, location, button, interactive…) and message statuses (`sent` / `delivered` / `read` / `failed`, including error codes). Malformed payloads degrade gracefully instead of crashing.
- **`check-template`** — lint a marketing template for compliance risks: ALL-CAPS shouting, excessive emojis/links/exclamation marks, missing opt-out line, deceptive phrases ("you won", "claim your prize", "guaranteed income"…), URL shorteners (`bit.ly`, `tinyurl.com`…) and over-length bodies.

## Compliance note (read this)

- **Only message people who explicitly opted in** to receive WhatsApp messages from your business. The validator enforces this by excluding rows without a clear opt-in flag (`yes` / `true` / `1` / `opted_in`); blank or ambiguous values are treated as *not* opted in.
- Every marketing template should carry an opt-out line such as `Reply STOP to opt out.` — `check-template` flags templates that don't.
- Follow WhatsApp's [Business Messaging Policy](https://www.whatsapp.com/legal/business-policy) and template guidelines. This toolkit helps you prepare compliant campaigns; it cannot make a non-compliant list compliant, and it never sends anything itself.

## Install

Requires Python 3.9+. No dependencies.

```bash
git clone https://github.com/faisal-agent-skills/whatsapp-business-automation-toolkit.git
cd whatsapp-business-automation-toolkit
python -m whatsapp_toolkit --help
```

Optional: `pip install .` to get a `whatsapp-toolkit` command.

## Usage

### 1. Validate a broadcast contact list

Input CSV needs a phone column (`phone`, `phone_number`, `mobile`, `whatsapp`, …) and an opt-in column (`opt_in`, `opted_in`, `consent`, …). See [`examples/contacts.csv`](examples/contacts.csv) (fake numbers).

```bash
python -m whatsapp_toolkit validate-contacts examples/contacts.csv \
  --country-code 92 --output clean.csv --report report.json
```

```text
Contact validation summary
--------------------------
Total rows:          7
Clean contacts:      3
Invalid numbers:     1
Duplicates removed:  1
Missing opt-in:      2
Clean contacts written to clean.csv
```

Local numbers like `0300-7654321` are normalized with `--country-code` (default `92`); use e.g. `--country-code 44` for UK lists or `1` for US lists. Add `--json` for a machine-readable summary.

### 2. Render a message template (dry run)

Single message from JSON variables ([`examples/template.txt`](examples/template.txt), [`examples/vars.json`](examples/vars.json)):

```bash
python -m whatsapp_toolkit render-template examples/template.txt --vars examples/vars.json
# Assalam-o-Alaikum Ayesha! This week at our store in Lahore you get 20% off kurtis. ...
```

Per-contact rendering into a reviewable outbox (opted-in, valid contacts only):

```bash
python -m whatsapp_toolkit render-template examples/template.txt \
  --contacts clean.csv --outbox outbox.jsonl
# Dry run only -- nothing was sent. Wrote 3 message(s) to outbox.jsonl; skipped 0 row(s).
```

Each outbox line is `{"to": "+92...", "name": "...", "message": "...", "status": "dry_run"}`. Missing variables are errors, never silently blank messages.

### 3. Parse a WhatsApp Cloud API webhook

```bash
python -m whatsapp_toolkit parse-webhook examples/webhook-payload.json
# - Incoming text from Ayesha Khan (923001234567): Assalam-o-Alaikum, is the kurti available in medium?
# - Message wamid.EXAMPLE_OUTGOING_1 to 923001234567: delivered
# - Message wamid.EXAMPLE_OUTGOING_1 to 923001234567: read
# - Message wamid.EXAMPLE_OUTGOING_2 to 923217654321: failed (131047: Re-engagement message)
```

Add `--json` for structured events you can pipe into logs or a database.

### 4. Check a template before submitting it

```bash
python -m whatsapp_toolkit check-template examples/template.txt
# Template check passed: no compliance risks found.
```

Exit code is `1` when error-severity issues are found (missing opt-out, URL shortener, deceptive phrase, over-length), so it drops straight into CI or a pre-send script. `--json` gives structured findings.

## Library use

Everything is importable, standard library only:

```python
from whatsapp_toolkit.contacts import validate_contacts_file, normalize_phone
from whatsapp_toolkit.templates import render_template
from whatsapp_toolkit.webhook import parse_webhook_payload
from whatsapp_toolkit.lint import check_template

normalize_phone("0300-1234567", country_code="92")   # '+923001234567'
render_template("Hello {{name}}", {"name": "Ayesha"})
check_template("YOU WON a prize, click bit.ly/x")   # -> [LintFinding, ...]
```

## Project layout

```text
whatsapp_toolkit/
  contacts.py    # phone normalization, de-dupe, opt-in filtering
  templates.py   # {{placeholder}} rendering, dry-run outbox
  webhook.py     # WhatsApp Cloud API webhook parsing
  lint.py        # marketing-template compliance checks
  cli.py         # argparse CLI (python -m whatsapp_toolkit ...)
tests/           # unittest suite
examples/        # fake sample contacts, template, vars, webhook payload
```

## Tests

```bash
python -m unittest discover -s tests -v
```

## Roadmap ideas

- Template parameter mapping to Cloud API `components` payloads.
- Opt-out / STOP keyword handling helper for incoming webhooks.
- CSV → broadcast segmentation by city/tag columns.

## Support & custom work

Want this wired into your shop's actual workflow? I offer **custom WhatsApp automation setup for shops and small businesses**: cleaning and segmenting your customer list, preparing compliant template sets, Cloud API webhook handling (order updates, abandoned-cart reminders to opted-in customers), and connecting it to your store or CRM.

- **Custom work / setup help:** open an [issue](https://github.com/faisal-agent-skills/whatsapp-business-automation-toolkit/issues) describing your shop and what you want automated.
- **Bugs & feature requests:** open an issue with a sample (fake numbers only, please — never paste real customer numbers).
- **Support the project:** if this toolkit saved you time, consider [GitHub Sponsors](https://github.com/sponsors/faisal-agent-skills).

## License

[MIT](LICENSE) © 2026 Faisal Agent Skills

---

*Keywords: WhatsApp Business API automation, WhatsApp Cloud API, WhatsApp marketing toolkit, WhatsApp broadcast list validator, WhatsApp template renderer, WhatsApp webhook parser, opt-in contact list cleaner, Python WhatsApp automation, small business WhatsApp marketing.*
