"""Compile the records in data/ into dist/ and assemble the website in _site/.

Run it through validate_and_build.py, which checks the records first.
"""
import base64
import csv
import hashlib
import html
import io
import json
import re
import shutil
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import format_datetime

from common import ROOT, allowed_values, closing_moment, config, expand_countries, load_live, read_json, size_info, status

ORDER = {"open": 0, "upcoming": 1, "paused": 2}
BREVO_FORM = re.compile(r"https://[a-z0-9.-]*sibforms\.com/serve/[A-Za-z0-9_-]+={0,2}$")
FORM_KEY = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
CSV_COLUMNS = [
    "id", "title", "funder", "category", "status", "summary", "currency", "amount_min", "amount_max", "amount_usd_max", "amount_note",
    "deadline_type", "opens_on", "closes_on", "regions", "countries", "focus_area", "applicant_type",
    "funding_type", "led_by", "education_level", "eligibility_tags", "registration_required", "fiscal_sponsor", "audited_accounts_required", "languages", "official_url", "application_url",
    "last_verified_on",
]


def compile_grants(root=ROOT, now=None):
    now = now or datetime.now(timezone.utc)
    regions, rates = config("regions", root), config("exchange-rates", root)
    report_path = root / "dist" / "link-report.json"
    links = read_json(report_path)["links"] if report_path.exists() else []
    dead = {row["url"] for row in links if row["result"] == "dead"}

    grants = []
    for record in load_live(root).values():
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
                                      "focus_area", "applicant_type", "funding_type", "led_by", "education_level", "eligibility_tags")},
            **{k: g["funding"].get(k) for k in ("currency", "amount_min", "amount_max")},
            **{k: g["deadline"].get(k) for k in ("opens_on", "closes_on")},
            **{k: g["eligibility"][k] for k in ("registration_required", "fiscal_sponsor")},
            "audited_accounts_required": {True: "yes", False: "no"}.get(g["eligibility"].get("audited_accounts_required"), "not_stated"),
            "funder": g["funder"]["name"],
            "status": g["computed"]["status"],
            "amount_usd_max": g["computed"]["amount_usd_max"],
            "amount_note": g["funding"].get("note"),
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
        ET.SubElement(item, "category").text = g["category"]
        ET.SubElement(item, "guid", isPermaLink="false").text = g["id"]
    ET.indent(rss)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"


def money(number, currency):
    return f"{currency} {number:,.0f}"


def amount_text(grant):
    """The amount in words. docs/index.html says the same thing on its cards."""
    funding = grant["funding"]
    low, high, currency = funding.get("amount_min"), funding.get("amount_max"), funding.get("currency")
    if funding["amount_status"] != "stated":
        if "max_percent_of_income" in funding:
            return f"Up to {funding['max_percent_of_income']}% of your yearly income"
        return funding.get("note") or ("Contract value not stated" if grant["category"] == "tender" else "Amount not stated")
    if low is None:
        text = f"Up to {money(high, currency)}"
    elif high is None:
        text = f"From {money(low, currency)}"
    else:
        text = money(low, currency) if low == high else f"{money(low, currency)} to {money(high, currency)}"
    return f"{text} {funding['note']}" if "note" in funding else text


def deadline_text(grant):
    deadline, state = grant["deadline"], grant["computed"]["status"]
    day = lambda value: f"{date.fromisoformat(value):%-d %B %Y}"
    if state == "paused":
        return "Paused for now"
    if state == "upcoming":
        return f"Opens {day(deadline['opens_on'])}"
    if deadline["type"] == "fixed":
        return f"Closes {day(deadline['closes_on'])}"
    return f"Rolling until {day(deadline['closes_on'])}" if "closes_on" in deadline else "Rolling"


def matches(grant, rules, regions):
    """Whether a listing belongs on one of the pages in config/site.json, under "lists"."""
    countries, everywhere = set(grant["computed"]["countries"]), grant["computed"]["is_global"]
    for field, wanted in rules.items():
        if field == "country":
            fits = wanted in countries or (everywhere and wanted not in grant["geography"].get("excluded_countries", []))
        elif field == "region":
            fits = everywhere or bool(countries & set(regions["regions"][wanted]))
        elif field == "any":
            fits = any(matches(grant, {key: value}, regions) for key, value in wanted.items())
        else:
            have = grant[field] if isinstance(grant[field], list) else [grant[field]]
            fits = bool(set(have) & set(wanted))
        if not fits:
            return False
    return True


def list_items(grants, noun_of):
    """Plain HTML that search engines and visitors without JavaScript can read."""
    items = []
    for g in grants:
        name, funder = html.escape(g["title"]), html.escape(g["funder"]["name"])
        facts = " · ".join((noun_of[g["category"]], amount_text(g), deadline_text(g)))
        items.append(f'<li class="card"><h2><a href="./#{g["id"]}">{name}</a></h2>\n<p class="sub">{funder}</p>\n'
                     f'<p class="facts"><b>{html.escape(facts)}</b></p>\n<p class="text">{html.escape(g["summary"])}</p></li>')
    return "\n".join(items)


def lock(page):
    """Tell the browser to run only our own scripts, so code slipped into a listing could never run."""
    scripts = re.findall(r"<script>(.*?)</script>", page, flags=re.S)
    hashes = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in scripts)
    rules = (f"default-src 'self'; script-src 'self'{hashes}; connect-src 'self' https://api.web3forms.com; "
             "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-src https:; form-action 'self' https:")
    return page.replace("<!--csp-->", f'<meta http-equiv="Content-Security-Policy" content="{rules}">')


def render_pages(out, site, settings, grants, regions, today):
    """Fill in the templates. Files that start with an underscore are parts, not pages."""
    parts = {p.stem[1:]: p.read_text(encoding="utf-8") for p in out.glob("_*.html")}
    for path in out.glob("_*.html"):
        path.unlink()
    values = {key.upper(): site[key] for key in ("title", "short_name", "publisher", "tagline", "intro", "description", "brevo_form_url", "form_key")}
    values["SITE_URL"] = site["site_url"].rstrip("/") + "/" if site["site_url"] else ""

    # The sign-up form and the email address only appear once they are set in config/site.json.
    if site["brevo_form_url"] and not BREVO_FORM.match(site["brevo_form_url"]):
        raise ValueError("config/site.json: brevo_form_url must look like https://....sibforms.com/serve/...")
    if site["form_key"] and not FORM_KEY.match(site["form_key"]):
        raise ValueError("config/site.json: form_key must be the access key that Web3Forms sent you")
    email = html.escape(site["contact_email"])
    contact = f'<p>Email: <a href="mailto:{email}">{email}</a></p>' if email else ""
    mail_policy = ("<li><strong>Emails to us:</strong> we use them only to answer you, and delete them within a year. "
                   "Cloudflare passes them on to our inbox.</li>") if email else ""
    ask = f' Write to <a href="mailto:{email}">{email}</a>.' if email else ""
    publisher, person = html.escape(site["publisher"]), html.escape(site.get("operator", ""))
    operator = f"{publisher} is a project run by {person}, who is" if person else f"{publisher} runs this website and is"
    policy = ("<li><strong>Email alerts:</strong> we use your address and choices only to send the alerts you asked for, and only because you agreed. "
              '<a href="https://www.brevo.com/legal/privacypolicy/">Brevo</a> stores it and sends the emails for us. '
              "We keep them until you unsubscribe, which you can do from any email.</li>") if site["brevo_form_url"] else ""
    form_policy = ("<li><strong>Funding and mistakes you send us:</strong> these come to our inbox through "
                   '<a href="https://web3forms.com/privacy">Web3Forms</a>, which also keeps a copy and records your IP address. '
                   "It deletes that copy after three years at most, and we delete ours within a year. We use what you send to keep the list right, and your email address only to reply. Anything you write on GitHub instead is public.</li>") if site["form_key"] else (
                   "<li><strong>Submissions and reports:</strong> these are public on GitHub, so do not include private details.</li>")
    sections = [{key: html.escape(value) for key, value in item.items()} for item in site["sections"]]
    # A page is made only while it has enough listings to be worth a visit.
    pages = {}
    for item in site["lists"]:
        found = [g for g in grants if g["computed"]["status"] != "paused" and matches(g, item["match"], regions)]
        if len(found) >= 3:
            pages[item["page"] + ".html"] = {**item, "found": found}
    blocks = {
        "PANEL": parts["panel"].strip(),
        "KINDS": "\n".join(f"<li><strong>{i['name']}:</strong> {i['what']}</li>" for i in sections),
        "TABS": "\n".join(f'<li><a href="#{i["page"]}">{i["name"]}</a></li>' for i in sections),
        "CHOICES": "\n".join(f'<label><input type="checkbox" value="{i["name"]}"{" checked" if n == 0 else ""}> {i["name"]}</label>'
                             for n, i in enumerate(sections)),
        "TYPE_OPTIONS": "\n".join(f'<option value="{i["category"]}">{i["one"].capitalize()}</option>' for i in sections),
        "LISTS": "\n".join(f'<li><a href="{name}">{html.escape(item["title"])}</a></li>' for name, item in pages.items()),
        "CREDITS": "\n".join(f"<li>{html.escape(credit)}</li>" for credit in settings["credits"]),
        "CONTACT": contact,
        "EMAIL_POLICY": policy,
        "FORM_POLICY": form_policy,
        "MAIL_POLICY": mail_policy,
        "ASK": ask,
        "OPERATOR": operator,
    }
    repo_link = f"https://github.com/{settings['repo']}" if settings["repo"] else ""

    def render(template, page, extra=None):
        for name in ("head", "header", "footer"):
            template = template.replace(f"__{name.upper()}__", parts[name].strip())
        for key, block in blocks.items():
            template = template.replace(f"__{key}__", block)
        for key, value in {"HEADING": site["title"], **values, "PAGE": page, **(extra or {})}.items():
            template = template.replace(f"__{key}__", html.escape(value))
        if not values["SITE_URL"]:
            template = re.sub(r'<link rel="canonical"[^>]*>\n?', "", template)
        if not site["brevo_form_url"]:
            template = re.sub(r"<!--alerts-->.*?<!--/alerts-->\n?", "", template, flags=re.S)
        if not pages:
            template = re.sub(r"<!--lists-->.*?<!--/lists-->\n?", "", template, flags=re.S)
        off = "noform" if site["form_key"] else "form"
        template = re.sub(rf"<!--{off}-->.*?<!--/{off}-->\n?", "", template, flags=re.S)
        # Links to GitHub stay hidden until the repository is known.
        if repo_link:
            template = re.sub(r'data-repo="([^"]*)" hidden', lambda m: f'href="{html.escape(repo_link)}{m[1]}"', template)
        return template

    noun_of = {i["category"]: i["one"].capitalize() for i in site["sections"]}
    for name, item in pages.items():
        page = parts["list"].replace("__ITEMS__", list_items(item["found"], noun_of))
        extra = {"HEADING": item["title"], "DESCRIPTION": item["intro"], "LINK": item["link"]}
        (out / name).write_text(lock(render(page, name, extra)), encoding="utf-8")

    for path in out.glob("*.html"):
        if path.name in pages:
            continue
        text = render(path.read_text(encoding="utf-8"), "" if path.name == "index.html" else path.name)
        shown = {key: value for key, value in settings.items() if key != "credits"}
        text = text.replace("/*__SETTINGS__*/{}", json.dumps(shown, ensure_ascii=False).replace("<", "\\u003c"))
        path.write_text(lock(text), encoding="utf-8")

    if values["SITE_URL"]:
        addresses = ["", "about.html", "contribute.html", *pages]
        rows = "".join(f"<url><loc>{html.escape(values['SITE_URL'] + name)}</loc><lastmod>{today.isoformat()}</lastmod></url>\n" for name in addresses)
        (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                         f"{rows}</urlset>\n", encoding="utf-8")
        (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {values['SITE_URL']}sitemap.xml\n", encoding="utf-8")


def build(root=ROOT, repo="", site_url="", now=None):
    now = now or datetime.now(timezone.utc)
    site = config("site", root)
    site["site_url"] = site["site_url"] or site_url
    grants = compile_grants(root, now)
    dist, out = root / "dist", root / "_site"
    dist.mkdir(exist_ok=True)

    sources = config("sources", root)
    credits = [source["attribution"] for source in sources["automated"]] + sources["credits"]
    payload = {
        "generated_on": now.date().isoformat(),
        "licence": "CC-BY-4.0",
        "credit": f"{site['title']} ({site['short_name']}) by {site['publisher']}",
        "attribution": credits,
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
        "options": {field: allowed_values(field, root) for field in ("focus_area", "applicant_type", "funding_type", "led_by", "education_level")},
        "terms": config("search-terms", root),
        "title": site["title"],
        "short_name": site["short_name"],
        "sections": site["sections"],
        "credits": credits,
    }
    render_pages(out, site, settings, grants, config("regions", root), now.date())
    return grants
