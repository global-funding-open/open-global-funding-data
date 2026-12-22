"""Turn a "Submit a grant" issue into a grant record.

Usage: python scripts/issue_to_grant.py EVENT_JSON --comment FILE [--write]

The issue text comes from the public, so it is only ever read as data from the event file.
"""
import argparse
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

import yaml

from common import ROOT, allowed_values, config, load_records, read_json, write_json
from validate import check_record, load_settings, schema_validator

FORM = ROOT / ".github" / "ISSUE_TEMPLATE" / "submit-grant.yml"
CHOICES = {
    "access": {
        "Yes, open call": "open_call",
        "Yes, starting with an expression of interest": "expression_of_interest",
        "No, by nomination or invitation only": "nomination_only",
    },
    "method": {"Online form": "online_form", "Email": "email", "Post or by hand": "post",
               "Phone or messaging app": "phone_or_messaging", "Nomination": "nomination"},
    "deadline_type": {"Fixed closing date": "fixed", "Rolling (apply at any time)": "rolling"},
    "regions": {"All of Africa": "africa", "Anywhere in the world": "global", "North Africa": "north-africa",
                "West Africa": "west-africa", "Central Africa": "central-africa", "East Africa": "east-africa",
                "Southern Africa": "southern-africa"},
    "registration": {"No, unregistered groups can apply": "no", "Yes, registration is required": "yes",
                     "Not stated": "not_stated"},
    "audited_accounts": {"Yes": True, "No": False, "Not stated": None},
    "fiscal_sponsor": {"Yes": "accepted", "No": "not_accepted", "Not stated": "not_stated"},
    **{field: {value: value for value in allowed_values(field)}
       for field in ("focus_area", "applicant_type", "funding_type", "led_by")},
    "languages": {"English": "en", "French": "fr", "Portuguese": "pt", "Arabic": "ar", "Swahili": "sw", "Spanish": "es"},
}


def form_labels(path=FORM):
    body = yaml.safe_load(path.read_text(encoding="utf-8"))["body"]
    return {item["attributes"]["label"]: item["id"] for item in body if "id" in item}


def parse_body(body, labels):
    """Split on the form's own headings. The last use of each heading wins, so a heading
    typed inside an answer cannot swallow the real one below it."""
    answers, current = {}, None
    for line in body.replace("\r\n", "\n").split("\n"):
        field = labels.get(line[4:].strip()) if line.startswith("### ") else None
        if field:
            current = answers[field] = []
        elif current is not None:
            current.append(line)
    text = {field: "\n".join(lines).strip() for field, lines in answers.items()}
    return {field: value for field, value in text.items() if value and value != "_No response_"}


def slugify(text):
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def number(text, label, errors):
    cleaned = re.sub(r"[,\s]", "", text)
    if not re.fullmatch(r"\d+(\.\d+)?", cleaned):
        errors.append(f"{label}: please write a number only, such as 5000")
        return None
    value = float(cleaned)
    return int(value) if value.is_integer() else value


def badges(eligibility, led_by):
    """Card badges that follow from the other answers."""
    facts = {
        "No registration needed": eligibility["registration_required"] == "no",
        "Registration required": eligibility["registration_required"] == "yes",
        "Fiscal sponsor accepted": eligibility["fiscal_sponsor"] == "accepted",
        "Women-led": "Women & girls-led" in led_by,
        "Youth-led": "Youth-led" in led_by,
    }
    return [name for name, true in facts.items() if true]


def to_record(answers, regions, today):
    """Return (record, problems)."""
    errors = []

    def one(field, default=None):
        return CHOICES[field].get(answers.get(field, ""), default)

    def many(field):
        # GitHub joins the choices with ", ", and some choices contain a comma themselves.
        text = f", {answers.get(field, '')}, "
        return [code for label, code in CHOICES[field].items() if f", {label}, " in text]

    url = answers.get("official_url", "")
    parts = urlsplit(url)
    codes = {name: code for code, name in regions["countries"].items()}
    places = [p.strip() for p in answers.get("countries", "").split(",") if p.strip()]
    geography = {
        "regions": [CHOICES["regions"][p] for p in places if p in CHOICES["regions"]],
        "countries": [codes[p] for p in places if p in codes],
    }

    funding = {"amount_status": "not_stated"}
    for field, label in (("amount_min", "Smallest grant"), ("amount_max", "Largest grant")):
        if field in answers:
            value = number(answers[field], label, errors)
            if value is not None:
                funding.update({"amount_status": "stated", field: value})
    if "currency" in answers:
        funding["currency"] = answers["currency"].upper()

    deadline = {"type": one("deadline_type", "")}
    if "closes_on" in answers:
        try:
            deadline["closes_on"] = date.fromisoformat(answers["closes_on"]).isoformat()
        except ValueError:
            errors.append("Closing date: please write it as year-month-day, such as 2027-05-31")

    eligibility = {
        "registration_required": one("registration", "not_stated"),
        "fiscal_sponsor": one("fiscal_sponsor", "not_stated"),
    }
    audited = one("audited_accounts")
    if audited is not None:
        eligibility["audited_accounts_required"] = audited
    if "notes" in answers:
        eligibility["note"] = " ".join(answers["notes"].split())

    funder, title = answers.get("funder", ""), answers.get("title", "")
    slug = f"{slugify(funder)}-{slugify(title)}"
    year = deadline.get("closes_on", "")[:4]
    if deadline["type"] == "fixed" and year and not slug.endswith(year):
        slug = f"{slug[:75].strip('-')}-{year}"
    access = one("access", "")
    record = {
        "schema_version": "2.1",
        "id": slug[:80].strip("-"),
        "category": "grant",
        "title": title,
        "summary": " ".join(answers.get("summary", "").split()),
        "funder": {"name": funder, "website": f"{parts.scheme}://{parts.netloc}/"},
        "official_url": url,
        "access": access,
        "funding": funding,
        "deadline": deadline,
        "geography": {k: v for k, v in geography.items() if v},
        "eligibility": eligibility,
        "application": {"method": one("method", ""), "languages": many("languages")},
        "focus_area": many("focus_area"),
        "applicant_type": many("applicant_type"),
        "funding_type": many("funding_type"),
        "led_by": many("led_by"),
        "eligibility_tags": badges(eligibility, many("led_by")),
        "provenance": {"source_type": "community_submission", "source_url": url,
                       "first_listed_on": today.isoformat(), "last_verified_on": today.isoformat()},
    }
    if access != "nomination_only":
        record["application_url"] = answers.get("application_url", url)
    return record, errors


def find_duplicate(record, root=ROOT):
    for folder in ("grants", "archive"):
        for other in load_records(root / "data" / folder).values():
            if other["id"] == record["id"]:
                return other["id"]
            if folder == "grants" and other["official_url"].rstrip("/") == record["official_url"].rstrip("/"):
                return other["id"]
    return None


def review(body, today=None, root=ROOT):
    today = today or datetime.now(timezone.utc).date()
    answers = parse_body(body, form_labels())
    record, errors = to_record(answers, config("regions", root), today)
    errors += check_record(record, schema_validator(root), load_settings(root), today)
    closes = record["deadline"].get("closes_on")
    if closes and closes < today.isoformat():
        errors.append("Closing date: this grant has already closed")
    duplicate = find_duplicate(record, root)
    if duplicate:
        errors.append(f"This looks like a grant we already list: {duplicate}")
    return record, errors


def comment_text(record, errors):
    if not errors:
        return ("Thank you. The automatic checks passed. A maintainer will now compare this with the "
                f"funder's page. It will be saved as `{record['id']}`.\n")
    # Messages can repeat what the submitter typed, so remove anything that would format or notify.
    clean = [re.sub(r"[`@<>\[\]#]", "", " ".join(e.split()))[:300] for e in errors]
    lines = "\n".join(f"- {e}" for e in clean)
    return f"Thank you. Some answers need a change before we can review this:\n\n{lines}\n\nPlease edit the issue above and the checks will run again.\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("event")
    parser.add_argument("--comment", required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    record, errors = review(read_json(args.event)["issue"]["body"] or "")
    with open(args.comment, "w", encoding="utf-8") as handle:
        handle.write(comment_text(record, errors))
    if args.write and not errors:
        write_json(ROOT / "data" / "grants" / f"{record['id']}.json", record)
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
            handle.write(f"valid={'false' if errors else 'true'}\n")
    print("Problems found." if errors else f"Valid: {record['id']}")
    sys.exit(1 if args.write and errors else 0)
