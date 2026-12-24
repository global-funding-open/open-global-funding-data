"""Shared helpers: paths, config, and the rules for status, countries and size tiers."""
import json
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
# Each category has its own folder below data/.
FOLDERS = {"grant": "grants", "subsidy": "subsidies", "voucher": "vouchers", "prize": "prizes",
           "tender": "tenders", "scholarship": "scholarships"}
TIERS = ("micro", "small", "large")
SMALL_FROM_USD = 5_000
LARGE_ABOVE_USD = 25_000


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def config(name, root=ROOT):
    return read_json(root / "config" / f"{name}.json")


def allowed_values(field, root=ROOT):
    """The accepted values of a category field, taken from the schema so that there is only one list."""
    spec = read_json(root / "schema" / "opportunity.schema.json")["properties"][field]
    return spec.get("enum") or spec["items"]["enum"]


def load_records(folder):
    """Return {path: record} for every JSON file below a folder."""
    return {p: read_json(p) for p in sorted(Path(folder).rglob("*.json"))}


def load_live(root=ROOT):
    """Every record that is not archived, from all the category folders."""
    return {path: record for folder in FOLDERS.values() for path, record in load_records(root / "data" / folder).items()}


def closing_moment(deadline):
    """When applications close. With no time or zone given, the whole day counts, in UTC."""
    if "closes_on" not in deadline:
        return None
    day = date.fromisoformat(deadline["closes_on"])
    at = time.fromisoformat(deadline["closes_at"]) if "closes_at" in deadline else time(23, 59)
    return datetime.combine(day, at, ZoneInfo(deadline.get("timezone", "UTC")))


def status(record, now):
    """open, upcoming, paused, withdrawn or closed. Never stored in the record."""
    state = record.get("listing_state", "active")
    if state != "active":
        return state
    deadline = record["deadline"]
    closes = closing_moment(deadline)
    if closes and closes < now:
        # A rolling programme takes a break and comes back; a fixed call is over.
        return "paused" if deadline["type"] == "rolling" else "closed"
    if "opens_on" in deadline and date.fromisoformat(deadline["opens_on"]) > now.date():
        return "upcoming"
    return "open"


def expand_countries(geography, regions):
    """Return (sorted country codes, is_global)."""
    names = geography.get("regions", [])
    codes = set(geography.get("countries", []))
    for name in names:
        codes.update(regions["regions"].get(name, []))
    codes -= set(geography.get("excluded_countries", []))
    return sorted(codes), "global" in names


def to_usd(amount, currency, rates):
    per_gbp = rates["per_gbp"]
    return round(amount / per_gbp[currency] * per_gbp["USD"])


def tier_of(usd):
    if usd < SMALL_FROM_USD:
        return "micro"
    return "small" if usd <= LARGE_ABOVE_USD else "large"


def size_info(funding, rates):
    """US dollar range and every size tier the range touches. Empty when no amount is stated."""
    if funding["amount_status"] != "stated":
        return {"amount_usd_min": None, "amount_usd_max": None, "size_tiers": []}
    currency = funding["currency"]
    low, high = (
        to_usd(funding[key], currency, rates) if key in funding else None
        for key in ("amount_min", "amount_max")
    )
    # "Up to X" is filed under X alone: listing it as a micro grant would mislead.
    first = TIERS.index(tier_of(low if low is not None else high))
    last = TIERS.index(tier_of(high)) if high is not None else len(TIERS) - 1
    return {"amount_usd_min": low, "amount_usd_max": high, "size_tiers": list(TIERS[first : last + 1])}
