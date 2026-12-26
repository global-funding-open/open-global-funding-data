"""Check every record against the schema and the rules a schema cannot express.

Usage: python scripts/validate.py
"""
import sys
from datetime import date, datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator

from common import FOLDERS, ROOT, config, expand_countries, load_live, load_records, read_json
from calculators import check_calculators
from guides import check_guides

STARTUPS = "Startups & Early-stage ventures"
INFORMAL = "Unregistered groups / Individuals"
# Every other funding type is a kind of grant.
FUNDING_CATEGORY = {
    "Vouchers & fee waivers": "voucher",
    "Subsidies & rebates": "subsidy",
    "Challenge prizes & awards": "prize",
    "Public tenders & contracts": "tender",
    "Scholarships & fellowships": "scholarship",
}


def schema_validator(root=ROOT):
    schema = read_json(root / "schema" / "opportunity.schema.json")
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def is_blocked(url, blocked):
    host = (urlsplit(url).hostname or "").lower()
    return any(host == domain or host.endswith("." + domain) for domain in blocked)


def check_categories(record):
    """Values can each be allowed and still contradict one another."""
    errors = []
    category, kinds, led_by = record["category"], record["funding_type"], record["led_by"]
    tags, registration = record["eligibility_tags"], record["eligibility"]["registration_required"]
    for kind in kinds:
        if FUNDING_CATEGORY.get(kind, "grant") != category:
            errors.append(f"funding_type: '{kind}' does not fit the category '{category}'")
    if category == "scholarship" and STARTUPS in record["applicant_type"]:
        errors.append("applicant_type: scholarships are for students, not startups")
    if (category == "scholarship") != ("education_level" in record):
        errors.append("education_level: every scholarship needs it, and no other category has it")
    if "Open to all" in led_by and len(led_by) > 1:
        errors.append("led_by: use 'Open to all' on its own")
    # A wrong badge would send people to a grant they cannot get.
    needs = {
        "No registration needed": registration == "no",
        "Registration required": registration == "yes",
        "Fiscal sponsor accepted": record["eligibility"]["fiscal_sponsor"] == "accepted",
        "Women-led": "Women & girls-led" in led_by,
        "Youth-led": "Youth-led" in led_by,
        "Individuals can apply": INFORMAL in record["applicant_type"],
    }
    errors += [f"eligibility_tags: '{tag}' does not match the rest of the record" for tag in tags if not needs.get(tag, True)]
    if registration == "yes" and INFORMAL in record["applicant_type"]:
        errors.append(f"applicant_type: '{INFORMAL}' cannot apply if registration is required")
    return errors


def check_record(record, validator, settings, today):
    """Return a list of plain-language problems with one record."""
    found = sorted(validator.iter_errors(record), key=lambda e: [str(p) for p in e.absolute_path])
    if found:
        return [f"{'.'.join(map(str, e.absolute_path)) or 'record'}: {e.message}" for e in found]

    errors = []
    regions, rates, sources = settings["regions"], settings["rates"], settings["sources"]
    geography, funding, deadline = record["geography"], record["funding"], record["deadline"]

    for name in geography.get("regions", []):
        if name != "global" and name not in regions["regions"]:
            errors.append(f"geography.regions: '{name}' has no country list in config/regions.json")
    for key in ("countries", "excluded_countries"):
        for code in geography.get(key, []):
            if code not in regions["countries"]:
                errors.append(f"geography.{key}: '{code}' is not in config/regions.json")
    if not errors and not any(expand_countries(geography, regions)):
        errors.append("geography: no country is left after the exclusions")

    if "currency" in funding and funding["currency"] not in rates["per_gbp"]:
        errors.append(f"funding.currency: '{funding['currency']}' has no rate in config/exchange-rates.json")
    if funding.get("amount_min", 0) > funding.get("amount_max", float("inf")):
        errors.append("funding: amount_min is larger than amount_max")
    budgets = ("max_annual_budget", "max_project_budget")
    if any(key in record["eligibility"] for key in budgets) and "currency" not in funding:
        errors.append("funding.currency: needed because eligibility gives a budget limit")

    if deadline.get("opens_on", "") > deadline.get("closes_on", "9999"):
        errors.append("deadline: opens_on is after closes_on")
    if "timezone" in deadline:
        try:
            ZoneInfo(deadline["timezone"])
        except (KeyError, ValueError, OSError):
            errors.append(f"deadline.timezone: '{deadline['timezone']}' is not a known time zone")

    errors += check_categories(record)

    provenance = record["provenance"]
    if date.fromisoformat(provenance["last_verified_on"]) > today:
        errors.append("provenance.last_verified_on: is in the future")
    if provenance["first_listed_on"] > provenance["last_verified_on"]:
        errors.append("provenance: first_listed_on is after last_verified_on")

    links = {
        "funder.website": record["funder"]["website"],
        "official_url": record["official_url"],
        "application_url": record.get("application_url", ""),
        "provenance.source_url": provenance["source_url"],
    }
    for field, url in links.items():
        if is_blocked(url, sources["blocked_domains"]):
            errors.append(f"{field}: links to a site we do not use as a source. Link to the funder instead")
    return errors


def check_resources(root=ROOT, today=None):
    """Check the entries of the Resources page."""
    today = today or datetime.now(timezone.utc).date()
    schema = read_json(root / "schema" / "resource.schema.json")
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    needs, countries = config("resources", root)["needs"], config("regions", root)["countries"]
    problems = []
    for path, item in load_records(root / "data" / "resources").items():
        errors = [f"{'.'.join(map(str, e.absolute_path)) or 'record'}: {e.message}" for e in validator.iter_errors(item)]
        if not errors:
            if item["id"] != path.stem:
                errors.append(f"id: must be the same as the file name, '{path.stem}'")
            errors += [f"need: '{n}' is not in config/resources.json" for n in (item["need"], *item.get("also", [])) if n not in needs]
            if item["cost"] == "free" and "price" in item:
                errors.append("price: leave it out when the cost is free")
            errors += [f"countries: '{c}' is not in config/regions.json" for c in item.get("countries", []) if c not in countries]
            if date.fromisoformat(item["last_verified_on"]) > today:
                errors.append("last_verified_on: is in the future")
            if item["url"].startswith("templates/") and not (root / "docs" / item["url"]).exists():
                errors.append(f"url: docs/{item['url']} does not exist")
        problems += [f"{path.relative_to(root)}: {e}" for e in errors]
    return problems


def load_settings(root=ROOT):
    return {
        "regions": config("regions", root),
        "rates": config("exchange-rates", root),
        "sources": config("sources", root),
    }


def validate_all(root=ROOT, today=None):
    today = today or datetime.now(timezone.utc).date()
    validator, settings = schema_validator(root), load_settings(root)
    problems, seen = check_resources(root, today) + check_guides(root) + check_calculators(root), {}
    live = load_live(root)
    records = {**live, **load_records(root / "data" / "archive")}
    for path, record in records.items():
        name = path.relative_to(root)
        problems += [f"{name}: {e}" for e in check_record(record, validator, settings, today)]
        folder = FOLDERS.get(record.get("category"))
        if path in live and folder and path.relative_to(root / "data").parts[0] != folder:
            problems.append(f"{name}: a {record['category']} belongs in data/{folder}/")
        if record.get("id") != path.stem:
            problems.append(f"{name}: id must match the file name")
        if path.stem in seen:
            problems.append(f"{name}: id is already used by {seen[path.stem]}")
        seen[path.stem] = name
    return len(records), problems


if __name__ == "__main__":
    count, problems = validate_all()
    for problem in problems:
        print(f"ERROR {problem}")
    print(f"{count} records checked, {len(problems)} problems found.")
    sys.exit(1 if problems else 0)
