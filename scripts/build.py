"""Compile data/grants into dist/ and assemble the website in _site/.

Run it through validate_and_build.py, which checks the records first.
"""
import csv
import html
import io
import json
import re
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime

from common import ROOT, allowed_values, closing_moment, config, expand_countries, load_records, read_json, size_info, status

ORDER = {"open": 0, "upcoming": 1, "paused": 2}
BREVO_FORM = re.compile(r"https://[a-z0-9.-]*sibforms\.com/serve/[A-Za-z0-9_-]+={0,2}$")
FORM_KEY = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
CSV_COLUMNS = [
    "id", "title", "funder", "category", "status", "summary", "currency", "amount_min", "amount_max", "amount_usd_max",
    "deadline_type", "opens_on", "closes_on", "regions", "countries", "focus_area", "applicant_type",
    "funding_type", "led_by", "eligibility_tags", "registration_required", "fiscal_sponsor", "audited_accounts_required", "languages", "official_url", "application_url",
    "last_verified_on",
]


def compile_grants(root=ROOT, now=None):
    now = now or datetime.now(timezone.utc)
    regions, rates = config("regions", root), config("exchange-rates", root)
    report_path = root / "dist" / "link-report.json"
    links = read_json(report_path)["links"] if report_path.exists() else []
    dead = {row["url"] for row in links if row["result"] == "dead"}

    grants = []
    for record in load_records(root / "data" / "grants").values():
        state = status(record, now)
        if state not in ORDER:
            continue
        closes = closing_moment(record["deadline"])
        countries, is_global = expand_countries(record["geography"], regions)
        computed = {
            "status": state,
            "closes_utc": closes.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if closes else None,
            "countries": countries,
            "is_global": is_global,
            **size_info(record["funding"], rates),
            "dead_link": bool(dead & {record["official_url"], record.get("application_url")}),
        }
        grants.append({**record, "computed": computed})

    def sort_key(grant):
        closes = closing_moment(grant["deadline"])
        return ORDER[grant["computed"]["status"]], closes is None, closes.timestamp() if closes else 0, grant["id"]

    return sorted(grants, key=sort_key)


def csv_cell(value):
    """Flatten lists, and stop spreadsheets from running a cell as a formula."""
    if isinstance(value, list):
        value = "; ".join(value)
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return "" if value is None else value


def to_csv(grants):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for g in grants:
        flat = {
            **{k: g.get(k) for k in ("id", "title", "category", "summary", "official_url", "application_url",
                                      "focus_area", "applicant_type", "funding_type", "led_by", "eligibility_tags")},
            **{k: g["funding"].get(k) for k in ("currency", "amount_min", "amount_max")},
            **{k: g["deadline"].get(k) for k in ("opens_on", "closes_on")},
            **{k: g["eligibility"][k] for k in ("registration_required", "fiscal_sponsor")},
            "audited_accounts_required": {True: "yes", False: "no"}.get(g["eligibility"].get("audited_accounts_required"), "not_stated"),
            "funder": g["funder"]["name"],
            "status": g["computed"]["status"],
            "amount_usd_max": g["computed"]["amount_usd_max"],
            "deadline_type": g["deadline"]["type"],
            "regions": g["geography"].get("regions"),
            "countries": g["computed"]["countries"],
            "languages": g["application"]["languages"],
            "last_verified_on": g["provenance"]["last_verified_on"],
        }
        writer.writerow([csv_cell(flat[c]) for c in CSV_COLUMNS])
    return "\ufeff" + out.getvalue()  # The byte order mark makes Excel read accents correctly.


def to_rss(grants, site, now):
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    base = site["site_url"].rstrip("/") + "/"
    for tag, text in (("title", site["title"]), ("link", base), ("description", site["description"]),
                      ("lastBuildDate", format_datetime(now))):
        ET.SubElement(channel, tag).text = text
    newest = sorted(grants, key=lambda g: (g["provenance"]["first_listed_on"], g["id"]), reverse=True)
    for g in newest[:50]:
        item = ET.SubElement(channel, "item")
        link = f"{base}#{g['id']}"
        listed = datetime.fromisoformat(g["provenance"]["first_listed_on"]).replace(tzinfo=timezone.utc)
        for tag, text in (("title", f"{g['title']} ({g['funder']['name']})"), ("link", link),
                          ("description", g["summary"]), ("pubDate", format_datetime(listed))):
            ET.SubElement(item, tag).text = text
        ET.SubElement(item, "guid", isPermaLink="false").text = g["id"]
    ET.indent(rss)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"


def render_pages(out, site, settings):
    """Fill in the templates. Files that start with an underscore are parts, not pages."""
    parts = {p.stem[1:]: p.read_text(encoding="utf-8") for p in out.glob("_*.html")}
    for path in out.glob("_*.html"):
        path.unlink()
    values = {key.upper(): site[key] for key in ("title", "short_name", "publisher", "tagline", "intro", "scope_note", "description", "brevo_form_url", "form_key")}
    values["SITE_URL"] = site["site_url"].rstrip("/") + "/" if site["site_url"] else ""

    # The sign-up form and the email address only appear once they are set in config/site.json.
    if site["brevo_form_url"] and not BREVO_FORM.match(site["brevo_form_url"]):
        raise ValueError("config/site.json: brevo_form_url must look like https://....sibforms.com/serve/...")
    if site["form_key"] and not FORM_KEY.match(site["form_key"]):
        raise ValueError("config/site.json: form_key must be the access key that Web3Forms sent you")
    email = html.escape(site["contact_email"])
    contact = f'<p>Email: <a href="mailto:{email}">{email}</a></p>' if email else ""
    policy = ("<li><strong>Email alerts:</strong> we use your address only to send the alerts you asked for. "
              '<a href="https://www.brevo.com/legal/privacypolicy/">Brevo</a> stores it and sends the emails for us. '
              "Every email has an unsubscribe link.</li>") if site["brevo_form_url"] else ""
    form_policy = ("<li><strong>Grants and mistakes you send us:</strong> these come to our inbox through "
                   '<a href="https://web3forms.com/privacy">Web3Forms</a>, which also keeps a copy and records your IP address. '
                   "We use your email address only to reply. Anything you write on GitHub instead is public.</li>") if site["form_key"] else (
                   "<li><strong>Submissions and reports:</strong> these are public on GitHub, so do not include private details.</li>")
    soon = [(i["page"], html.escape(i["name"]), html.escape(i["what"])) for i in site["coming_soon"]]
    blocks = {
        "KINDS": "\n".join(f"<li><strong>{name}</strong>: {what}</li>" for _, name, what in soon),
        "TABS": "\n".join(f'<li><a href="#{page}">{name} <small>Soon</small></a></li>' for page, name, _ in soon),
        "PANELS": "\n".join(parts["panel"].strip().replace("__PAGE_ID__", page).replace("__NAME__", name)
                            .replace("__WHAT__", what) for page, name, what in soon),
        "CHOICES": "\n".join(f'<label><input type="checkbox" value="{name}"> {name}</label>' for _, name, _ in soon),
        "CONTACT": contact,
        "EMAIL_POLICY": policy,
        "FORM_POLICY": form_policy,
    }
    repo_link = f"https://github.com/{settings['repo']}" if settings["repo"] else ""

    def render(template, page):
        for name in ("head", "header", "footer"):
            template = template.replace(f"__{name.upper()}__", parts[name].strip())
        for key, block in blocks.items():
            template = template.replace(f"__{key}__", block)
        for key, value in {**values, "PAGE": page}.items():
            template = template.replace(f"__{key}__", html.escape(value))
        if not site["brevo_form_url"]:
            template = re.sub(r"<!--alerts-->.*?<!--/alerts-->\n?", "", template, flags=re.S)
        off = "noform" if site["form_key"] else "form"
        template = re.sub(rf"<!--{off}-->.*?<!--/{off}-->\n?", "", template, flags=re.S)
        # Links to GitHub stay hidden until the repository is known.
        if repo_link:
            template = re.sub(r'data-repo="([^"]*)" hidden', lambda m: f'href="{html.escape(repo_link)}{m[1]}"', template)
        return template

    for path in out.glob("*.html"):
        text = render(path.read_text(encoding="utf-8"), "" if path.name == "index.html" else path.name)
        text = text.replace("/*__SETTINGS__*/{}", json.dumps(settings, ensure_ascii=False).replace("<", "\\u003c"))
        path.write_text(text, encoding="utf-8")


def build(root=ROOT, repo="", site_url="", now=None):
    now = now or datetime.now(timezone.utc)
    site = config("site", root)
    site["site_url"] = site["site_url"] or site_url
    grants = compile_grants(root, now)
    dist, out = root / "dist", root / "_site"
    dist.mkdir(exist_ok=True)

    sources = config("sources", root)["automated"]
    payload = {
        "generated_on": now.date().isoformat(),
        "licence": "CC-BY-4.0",
        "credit": f"{site['title']} ({site['short_name']}) by {site['publisher']}",
        "attribution": [s["attribution"] for s in sources],
        "count": len(grants),
        "grants": grants,
    }
    (dist / "active-grants.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    (dist / "active-grants.csv").write_text(to_csv(grants), encoding="utf-8", newline="")
    (dist / "feed.xml").write_text(to_rss(grants, site, now), encoding="utf-8")

    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(root / "docs", out)
    shutil.copytree(dist, out / "dist")
    shutil.copytree(root / "schema", out / "schema")
    settings = {
        "repo": repo,
        "countries": config("regions", root)["countries"],
        "options": {field: allowed_values(field, root) for field in ("focus_area", "applicant_type", "funding_type", "led_by")},
        "terms": config("search-terms", root),
    }
    render_pages(out, site, settings)
    return grants
