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
from collections import Counter
from datetime import date, datetime, timezone
from email.utils import format_datetime
from urllib.parse import urlparse

from calculators import as_resource, load_calculators, show as show_calculator
from common import FOLDERS, ROOT, allowed_values, closing_moment, config, expand_countries, load_live, load_records, read_json, size_info, status
from guides import load_guides, to_html
from listings import address, amount_text, closed_page, deadline_text, first_cards, listing_page, picture_address, picture_facts, picture_words, short_line, tall_address
from pictures import tall_picture, wide_picture

FILE_KINDS = {"docx": "Word", "xlsx": "Excel", "csv": "Excel", "pptx": "PowerPoint", "pdf": "reading or printing", "zip": "your computer"}
ORDER = {"open": 0, "upcoming": 1, "paused": 2}
BREVO_FORM = re.compile(r"https://[a-z0-9.-]*sibforms\.com/serve/[A-Za-z0-9_-]+={0,2}$")
FORM_KEY = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
CSV_COLUMNS = [
    "id", "title", "funder", "category", "status", "summary", "currency", "amount_min", "amount_max", "amount_usd_max", "amount_note",
    "deadline_type", "opens_on", "closes_on", "regions", "countries", "focus_area", "applicant_type",
    "funding_type", "led_by", "education_level", "eligibility_tags", "registration_required", "fiscal_sponsor", "audited_accounts_required", "languages", "official_url", "application_url",
    "last_verified_on", "page_url",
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
            "page_url": g["computed"].get("page_url"),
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
        link = base + address(g["id"])
        listed = datetime.fromisoformat(g["provenance"]["first_listed_on"]).replace(tzinfo=timezone.utc)
        for tag, text in (("title", f"{g['title']} ({g['funder']['name']})"), ("link", link),
                          ("description", g["summary"]), ("pubDate", format_datetime(listed))):
            ET.SubElement(item, tag).text = text
        ET.SubElement(item, "category").text = g["category"]
        ET.SubElement(item, "guid", isPermaLink="false").text = g["id"]
    ET.indent(rss)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"


def matches(grant, rules, regions, today=None):
    """Whether a listing belongs on one of the pages in config/site.json, under "lists"."""
    countries, everywhere = set(grant["computed"]["countries"]), grant["computed"]["is_global"]
    for field, wanted in rules.items():
        if field == "country":
            fits = wanted in countries or (everywhere and wanted not in grant["geography"].get("excluded_countries", []))
        elif field == "closes_within":  # A number of days from today.
            closes = grant["deadline"]["closes_on"] if grant["deadline"]["type"] == "fixed" else None
            fits = bool(closes) and 0 <= (date.fromisoformat(closes) - today).days <= wanted
        elif field == "names":  # Listings that name this country, without the ones open to a whole region.
            fits = wanted in grant["geography"].get("countries", [])
        elif field == "region":
            fits = everywhere or bool(countries & set(regions["regions"][wanted]))
        elif field == "any":
            fits = any(matches(grant, {key: value}, regions, today) for key, value in wanted.items())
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
        items.append(f'<li class="card"><h2><a href="{address(g["id"])}">{name}</a></h2>\n<p class="sub">{funder}</p>\n'
                     f'<p class="facts"><b>{html.escape(facts)}</b></p>\n<p class="text">{html.escape(g["summary"])}</p></li>')
    return "\n".join(items)


def lock(page):
    """Tell the browser to run only our own scripts, so code slipped into a listing could never run."""
    scripts = re.findall(r"<script>(.*?)</script>", page, flags=re.S)
    hashes = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in scripts)
    rules = (f"default-src 'self'; script-src 'self'{hashes}; connect-src 'self' https://api.web3forms.com; "
             "img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-src https:; form-action 'self' https:")
    return page.replace("<!--csp-->", f'<meta http-equiv="Content-Security-Policy" content="{rules}">')


def structured(data):
    """Facts about a page in the form search engines read (schema.org). It is data, not a script that runs."""
    text = json.dumps({"@context": "https://schema.org", **data}, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'


def reading_time(text):
    """Minutes to read a guide, at 200 words a minute. The lists of templates and services at the end are not counted."""
    words = re.sub(r"<!--.*?-->|<[^>]+>", " ", text.split('<h2 id="templates">')[0].split("<main")[-1]).split()
    return f"{max(1, round(len(words) / 200))}-minute read"


def guide_blocks(root):
    """The short guides, on the Resources page, on the page for winners and in the list on each long guide."""
    guides, esc = load_guides(root), html.escape

    def show(g):
        if g["own_page"]:
            return f'<p class="card" id="{g["id"]}"><a href="guide-{g["id"]}.html"><strong>{esc(g["title"])}</strong></a> <span class="time">{reading_time(g["body"])}</span></p>'
        return (f'<details class="card" id="{g["id"]}">\n<summary>{esc(g["title"])} <span class="time">{reading_time(g["body"])}</span></summary>\n'
                f'{to_html(g["body"], 3)}\n</details>')

    def line(g):
        home = "after-you-win.html" if g["stage"] == "after" else "resources.html"
        address = f'guide-{g["id"]}.html' if g["own_page"] else f'{home}#{g["id"]}'
        return f'<li><a href="{address}">{esc(g["title"])}</a>: {esc(g["summary"])}</li>'

    first, later = ([g for g in guides if g["stage"] == stage] for stage in ("before", "after"))
    blocks = {"SHORT_GUIDES": "\n".join(map(show, first)), "SHORT_COUNT": str(len(first)), "GUIDES_AFTER": "\n".join(map(show, later))}
    for category in FOLDERS:
        blocks[f"GUIDES_{category.upper()}"] = "\n".join(line(g) for g in guides if category in g["for_types"])
    return blocks


def resource_blocks(root, site, countries):
    """The parts of the Resources page and the guides that come from data/resources/."""
    config_ = config("resources", root)
    needs, costs, stages = config_["needs"], config_["costs"], config_["stages"]
    calculators = load_calculators(root)
    items = sorted([*load_records(root / "data" / "resources").values(), *map(as_resource, calculators)], key=lambda i: (
        list(needs).index(i["need"]), " ".join(countries[c] for c in i.get("countries", [])), list(costs).index(i["cost"]), i["title"]))
    esc = html.escape

    def link(item):
        return f'href="{esc(item["url"])}"' + (" download" if item["url"].startswith("templates/") else ' rel="noopener"')

    def data(item):
        """What the filters look at."""
        values = {"for": item["for_types"], "stage": item.get("stages", ["before"]), "need": [item["need"], *item.get("also", [])], "country": item.get("countries", []),
                  "cost": ["free" if item["cost"] == "free" else "paid"]}
        return "data-item " + " ".join(f'data-{k}="{esc("|".join(v))}"' for k, v in values.items() if v)

    def card(item):
        """A template, spreadsheet or calculator on the Resources page."""
        url = item["url"]
        action = f'Download for {FILE_KINDS[url.rsplit(".")[-1]]}' if url.startswith("templates/") else "Open the calculator" if item["need"] == "calculator" else "Go to website"
        tip = f'<p><strong>Good to know:</strong> {esc(item["good_to_know"])}</p>' if "good_to_know" in item else ""
        return (f'<li class="card" id="{item["id"]}" {data(item)}><h3>{esc(item["title"])}</h3><p>{esc(item["summary"])}</p>{tip}'
                f'<div class="actions"><a class="btn" {link(item)} aria-label="{action}: {esc(item["title"])}">{action}</a></div></li>')

    def row(item):
        """A provider in the table on the Find providers page."""
        when = item.get("stages", ["before"])
        tip = f' <strong>Good to know:</strong> {esc(item["good_to_know"])}' if "good_to_know" in item else ""
        bring = f'<p>Have ready:</p><ul>{"".join(f"<li>{esc(b)}</li>" for b in item["bring"])}</ul>' if "bring" in item else ""
        takes = f'<p>Time: {esc(item["takes"])}</p>' if "takes" in item else ""
        services = f'<p>Services: {esc("; ".join(needs[n] for n in [item["need"], *item.get("also", [])]))}</p>'  # The search reads this too.
        checked = f'<p>We checked this on {date.fromisoformat(item["last_verified_on"]).strftime("%-d %B %Y")}.</p>'
        return (f'<tr id="{item["id"]}" {data(item)}><th scope="row"><a {link(item)}>{esc(item["provider"])}</a><span>{esc(item["title"])}</span></th>'
                f'<td data-label="What it does">{esc(item["summary"])}<details><summary>More</summary><p>{tip.strip()}</p>{takes}{bring}{services}{checked}</details></td>'
                f'<td data-label="When">{esc(stages[when[0]]) if len(when) == 1 else "Before and after"}</td>'
                f'<td data-label="Where">{esc(", ".join(countries[c] for c in item.get("countries", []))) or "Many countries"}</td>'
                f'<td data-label="Cost"><strong>{esc(costs[item["cost"]])}</strong>{"<br>" + esc(item["price"]) if "price" in item else ""}</td></tr>')

    def line(item):
        cost = item.get("price") or costs[item["cost"]]
        own = not item["url"].startswith("https:")
        after = esc(item["summary"]) if own else f'{esc(item["provider"])}. <strong>{esc(cost)}.</strong>'
        return f'<li><a {link(item)}>{esc(item["title"])}</a>{":" if own else ","} {after}</li>'

    def grouped(chosen, show):
        groups = [(name, [i for i in chosen if i["need"] == need]) for need, name in needs.items()]
        return "\n".join(f'<details class="group" data-group><summary>{esc(name)} <span>({len(found)})</span></summary>\n<ul{" class=listing" if show is card else ""}>\n' + "\n".join(map(show, found)) + "\n</ul></details>"
                         for name, found in groups if found)

    def paper(item):
        """One row of the country checklists: what it is, its price and time, and the papers to bring."""
        facts = [esc(item.get("price") or costs[item["cost"]]), *([esc(item["takes"])] if "takes" in item else [])]
        bring = f'<p>Have ready:</p><ul>{"".join(f"<li>{esc(b)}</li>" for b in item["bring"])}</ul>' if "bring" in item else ""
        tip = f' {esc(item["good_to_know"])}' if "good_to_know" in item else ""
        return (f'<h3>{esc(item["title"])}</h3><ul class="badges">{"".join(f"<li>{f}</li>" for f in facts)}</ul><p>{esc(item["summary"])}{tip}</p>{bring}'
                f'<p><a {link(item)}>{esc(item["provider"])}</a>, checked {date.fromisoformat(item["last_verified_on"]).strftime("%-d %B %Y")}</p>')

    guides = {s["category"]: s for s in site["sections"]}
    used = {c for i in items for c in i.get("countries", [])}
    times = {c: reading_time((root / "docs" / f"applying-for-{s['page']}.html").read_text(encoding="utf-8")) for c, s in guides.items()}
    papers = {c: [i for i in items if c in i.get("countries", []) and i["need"] in ("register", "supplier", "money")] for c in sorted(used, key=countries.get)}
    offered = used | set(config("regions", root)["regions"]["africa"])  # Every African country, so nobody has to guess if theirs is covered.
    own = [i for i in items if not i["url"].startswith("https:") or i["need"] == "more"]
    others = sorted((i for i in items if i not in own), key=lambda i: ("countries" in i, list(costs).index(i["cost"]), list(needs).index(i["need"]), i["title"]))
    offers = Counter(n for i in others for n in {i["need"], *i.get("also", [])})
    kinds = [(name, n, offers[n]) for n, name in needs.items() if offers[n]]
    choices = {
        "for": [[c, s["name"]] for c, s in guides.items()],
        "stage": list(stages.items()),
        "need": [[n, name] for n, name in needs.items() if n in offers],
        "country": sorted(([c, countries[c]] for c in offered), key=lambda pair: pair[1]),
        "cost": [["free", "Free"], ["paid", "Paid, or price not stated"]],
    }
    blocks = {
        "ITEMS": grouped(own, card),
        "ROWS": "\n".join(map(row, others)),
        "KINDS": "\n".join(f'<li><a href="find-help.html?need={n}"><strong>{esc(name)}</strong><span>{count} {"provider" if count == 1 else "providers"}</span></a></li>' for name, n, count in kinds),
        "TEMPLATES_AFTER": grouped([i for i in own if "after" in i.get("stages", [])], line),
        "CHOICES_JSON": json.dumps(choices, ensure_ascii=False).replace("<", "\\u003c"),
        "PAPERS": "\n".join(f'<details class="group" id="{c.lower()}"><summary>{esc(countries[c])}</summary>\n' + "\n".join(map(paper, found)) + "\n</details>" for c, found in papers.items() if found),
        "CALCULATORS": "\n".join(map(show_calculator, calculators)),
        "NEED_OPTIONS": "\n".join(f"<option>{esc(name)}</option>" for need, name in needs.items()),
        "GUIDES": "\n".join(f'<li><a href="applying-for-{s["page"]}.html"><strong>{esc(s["name"])}</strong><span>{esc(s["guide"])}</span><span class="time">{times[c]}</span></a></li>' for c, s in guides.items()),
        **{f"TIME_{c.upper()}": times[c] for c in guides},
    }
    for category in guides:
        mine = [i for i in items if category in i["for_types"]]
        blocks[f"TEMPLATES_{category.upper()}"] = grouped([i for i in mine if i in own and "before" in i.get("stages", ["before"])], line)
    return blocks


def topic_help(match, sections, countries):
    """The links to guides and help on a page such as grants-for-ngos-in-kenya.html."""
    kinds = [s for s in sections if s["category"] in match.get("category", [])]
    links = [f'<a href="applying-for-{s["page"]}.html">How to {"bid" if s["category"] == "tender" else "apply"} for {s["name"].lower()}</a>' for s in kinds]
    country = match.get("country") or match.get("names")
    asked = "&amp;".join(([f"for={kinds[0]['category']}"] if len(kinds) == 1 else []) + ([f"country={country}"] if country else []))
    links.append(f'<a href="find-help.html{"?" + asked if asked else ""}">Free and paid providers{" for " + html.escape(countries[country]) if country else ""}</a>')
    return "\n".join(f"<li>{link}</li>" for link in links)


def render_pages(out, site, settings, grants, regions, today, resources, short_guides, gone):
    """Fill in the templates. Files that start with an underscore are parts, not pages."""
    parts = {p.stem[1:]: p.read_text(encoding="utf-8") for p in out.glob("_*.html")}
    for path in out.glob("_*.html"):
        path.unlink()
    values = {key.upper(): site[key] for key in ("title", "short_name", "publisher", "search_title", "tagline", "intro", "description", "brevo_form_url", "form_key")}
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
    form_policy = ("<li><strong>Funding, services and mistakes you send us:</strong> these come to our inbox through "
                   '<a href="https://web3forms.com/privacy">Web3Forms</a>, which also keeps a copy and records your IP address. '
                   "It deletes that copy after three years at most, and we delete ours within a year. We use what you send to keep the list right, and your email address only to reply. Anything you write on GitHub instead is public.</li>") if site["form_key"] else (
                   "<li><strong>Submissions and reports:</strong> these are public on GitHub, so do not include private details.</li>")
    sections = [{key: html.escape(value) for key, value in item.items()} for item in site["sections"]]
    # A page is made only while it has enough listings to be worth a visit.
    pages = {}
    for item in site["lists"]:
        found = [g for g in grants if g["computed"]["status"] != "paused" and matches(g, item["match"], regions, today)]
        if len(found) >= 3:
            # On a country's page, listings only for that country come first.
            country = item["match"].get("country") or item["match"].get("names")
            if country:
                found.sort(key=lambda g: g["geography"].get("countries") != [country])
            pages[item["page"] + ".html"] = {**item, "found": found}
    of_kind = {i["category"]: [g for g in grants if g["category"] == i["category"]] for i in site["sections"]}
    first = site["sections"][0]
    all_link = '<li><a href="all-open-funding.html">All open funding on one page</a></li>'
    # The first cards are in the page itself, so it can be read before, or without, JavaScript.
    panel = (parts["panel"].strip().replace("__FIRST_CARDS__", first_cards(of_kind[first["category"]][:10], regions["countries"], first))
             .replace("__FIRST_COUNT__", f"{len(of_kind[first['category']])} {html.escape(first['many'])}").replace("__FIRST_NOTE__", html.escape(first["note"])))
    blocks = {
        "PANEL": panel,
        "KINDS": "\n".join(f"<li><strong>{i['name']}:</strong> {i['what']}</li>" for i in sections),
        "TABS": "\n".join(f'<li><a href="all-open-funding.html#{i["page"]}">{i["name"]}</a></li>' for i in sections),
        "CHOICES": "\n".join(f'<label><input type="checkbox" value="{i["name"]}"{" checked" if n == 0 else ""}> {i["name"]}</label>'
                             for n, i in enumerate(sections)),
        "TYPE_OPTIONS": "\n".join(f'<option value="{i["category"]}">{i["one"].capitalize()}</option>' for i in sections),
        "LISTS": all_link + "\n" + "\n".join(f'<li><a href="{name}">{html.escape(item["title"])}</a></li>' for name, item in pages.items()),
        "CREDITS": "\n".join(f"<li>{html.escape(credit)}</li>" for credit in settings["credits"]),
        "CONTACT": contact,
        "EMAIL_POLICY": policy,
        "FORM_POLICY": form_policy,
        "MAIL_POLICY": mail_policy,
        "ASK": ask,
        "OPERATOR": operator,
        **resources,
    }
    repo_link = f"https://github.com/{settings['repo']}" if settings["repo"] else ""

    def more_lists(but=""):
        return "\n".join([all_link, *(f'<li><a href="{name}">{html.escape(item["title"])}</a></li>' for name, item in pages.items() if name != but)])

    def render(template, page, extra=None):
        for name in ("head", "header", "footer"):
            template = template.replace(f"__{name.upper()}__", parts[name].strip())
        for key, block in blocks.items():
            template = template.replace(f"__{key}__", block)
        for key, value in {"HEADING": site["title"], "IMAGE": "banner.png", "IMAGE_ALT": f"{site['title']}: {site['tagline']}", **values, "PAGE": page, **(extra or {})}.items():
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
        page = parts["list"].replace("__ITEMS__", list_items(item["found"], noun_of)).replace("__HELP__", topic_help(item["match"], sections, regions["countries"]))
        extra = {"HEADING": item["title"], "DESCRIPTION": item["intro"], "LINK": item["link"], "DAY": today.strftime("%-d %B %Y")}
        page = page.replace("__MORE__", more_lists(name))
        if values["SITE_URL"]:
            page = page.replace("</head>", structured({"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": site["title"], "item": values["SITE_URL"]},
                {"@type": "ListItem", "position": 2, "name": item["title"], "item": values["SITE_URL"] + name}]}) + "\n</head>")
        (out / name).write_text(lock(render(page, name, extra)), encoding="utf-8")

    # One page for each listing, so it can be shared with its own title and found on its own.
    (out / "listing").mkdir()
    kinds = {i["category"]: i for i in site["sections"]}
    for g in grants:
        kind, page = kinds[g["category"]], address(g["id"])
        body = listing_page(g, kind, regions["countries"], of_kind[g["category"]], values["SITE_URL"])
        told = (kind["one"], g["title"], g["funder"]["name"], amount_text(g), "No fixed deadline" if deadline_text(g) == "Rolling" else deadline_text(g), g["summary"], picture_facts(g, regions["countries"]),
                site["title"], urlparse(values["SITE_URL"]).netloc or site["title"])
        wide_picture(*told).save(out / picture_address(g["id"]))
        tall_picture(*told).save(out / tall_address(g["id"]))
        extra = {"IMAGE": picture_address(g["id"]), "IMAGE_ALT": picture_words(g), "HEADING": g["title"], "DESCRIPTION": f"{amount_text(g)}. {deadline_text(g)}. {g['summary']}"}
        page_html = parts["listing"].replace("__BODY__", body)
        if values["SITE_URL"]:
            page_html = page_html.replace("</head>", structured({"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": site["title"], "item": values["SITE_URL"]},
                {"@type": "ListItem", "position": 2, "name": kind["name"], "item": f"{values['SITE_URL']}all-open-funding.html#{kind['page']}"},
                {"@type": "ListItem", "position": 3, "name": g["title"], "item": values["SITE_URL"] + page}]}) + "\n</head>")
        (out / page).write_text(lock(render(page_html, page, extra)), encoding="utf-8")
    # A shared link must still say something useful after the listing has closed.
    for g in gone:
        page = address(g["id"])
        page_html = parts["listing"].replace("__BODY__", closed_page(g, kinds[g["category"]])).replace("</head>", '<meta name="robots" content="noindex">\n</head>')
        (out / page).write_text(lock(render(page_html, page, {"HEADING": g["title"], "DESCRIPTION": "This listing is no longer open. See what is open now."})), encoding="utf-8")
    groups = "\n".join(f'<h2 id="{i["page"]}">{html.escape(i["name"])} ({len(of_kind[i["category"]])})</h2>\n<ul>\n' + "\n".join(map(short_line, of_kind[i["category"]])) + "\n</ul>"
                       for i in site["sections"] if of_kind[i["category"]])
    (out / "all-open-funding.html").write_text(lock(render(parts["all"].replace("__GROUPS__", groups), "all-open-funding.html", {
        "HEADING": "All open funding for Africa", "DAY": today.strftime("%-d %B %Y"),
        "DESCRIPTION": "Every open grant, tender, scholarship, prize, subsidy and voucher on our list, on one page."})), encoding="utf-8")

    own_pages = [g for g in short_guides if g["own_page"]]
    for g in own_pages:
        extra = {"HEADING": g["title"], "DESCRIPTION": g["summary"], "TIME": reading_time(g["body"])}
        # A guide can end with a few open listings that fit it, from one of the lists above.
        fits = [x for x in pages.get(g.get("listings", "") + ".html", {}).get("found", []) if x["category"] in g["for_types"]][:5]
        shown = (f'<h2 id="open-now">Open now</h2>\n<ul class="listing">\n{list_items(fits, noun_of)}\n</ul>\n<p><a href="{g["listings"]}.html">See the full list</a></p>') if fits else ""
        (out / f"guide-{g['id']}.html").write_text(lock(render(parts["guide"].replace("__BODY__", to_html(g["body"]) + "\n" + shown), f"guide-{g['id']}.html", extra)), encoding="utf-8")

    for path in out.glob("*.html"):
        if path.name in pages or path.name.startswith("guide-") or path.name == "all-open-funding.html":
            continue
        template = path.read_text(encoding="utf-8")
        own = re.search(r"<!--description: (.*?)-->\n?", template)  # A page can carry its own summary for search engines.
        if own:
            template = template.replace(own[0], "")
        if path.name == "index.html" and values["SITE_URL"]:
            base, owner = values["SITE_URL"], {"@type": "Organization", "name": site["publisher"], "url": values["SITE_URL"]}
            template = template.replace("</head>", structured({"@graph": [
                {"@type": "WebSite", "name": site["title"], "alternateName": site["short_name"], "url": base, "publisher": owner},
                {"@type": "Dataset", "name": f"{site['title']}: open funding for Africa", "description": site["description"], "url": base,
                 "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True, "creator": owner,
                 "dateModified": today.isoformat(), "spatialCoverage": "Africa",
                 "keywords": ["grants", "tenders", "scholarships", "prizes", "subsidies", "vouchers", "Africa", "funding"],
                 "distribution": [{"@type": "DataDownload", "encodingFormat": kind, "contentUrl": f"{base}dist/active-grants.{end}"}
                                  for kind, end in (("text/csv", "csv"), ("application/json", "json"))]}]}) + "\n</head>")
        text = render(template, "" if path.name == "index.html" else path.name, {"DESCRIPTION": own[1]} if own else None)
        shown = {key: value for key, value in settings.items() if key != "credits"}
        text = text.replace("/*__SETTINGS__*/{}", json.dumps(shown, ensure_ascii=False).replace("<", "\\u003c"))
        path.write_text(lock(text), encoding="utf-8")

    if values["SITE_URL"]:
        guides = [f"applying-for-{section['page']}.html" for section in site["sections"]]
        addresses = ["", "resources.html", *guides, *(f"guide-{g['id']}.html" for g in own_pages), "after-you-win.html", "find-help.html", "paperwork-by-country.html", "calculators.html", "tracker.html", "about.html", "api.html", "contribute.html", "all-open-funding.html", *pages]
        checked = "".join(f"<url><loc>{html.escape(values['SITE_URL'] + address(g['id']))}</loc><lastmod>{g['provenance']['last_verified_on']}</lastmod></url>\n" for g in grants)
        changed = f"<lastmod>{today.isoformat()}</lastmod>"  # Only for pages that show listings. The others rarely change.
        rows = "".join(f"<url><loc>{html.escape(values['SITE_URL'] + name)}</loc>{changed if name in ("", "all-open-funding.html") or name in pages else ''}</url>\n" for name in addresses)
        (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                         f"{rows}{checked}</urlset>\n", encoding="utf-8")
        (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {values['SITE_URL']}sitemap.xml\n", encoding="utf-8")


def build(root=ROOT, repo="", site_url="", now=None):
    now = now or datetime.now(timezone.utc)
    site = config("site", root)
    site["site_url"] = site["site_url"] or site_url
    grants = compile_grants(root, now)
    if site["site_url"]:
        for g in grants:
            g["computed"]["page_url"] = site["site_url"].rstrip("/") + "/" + address(g["id"])
    open_now = {g["id"] for g in grants}
    everything = [*load_live(root).values(), *load_records(root / "data" / "archive").values()]
    gone = [r for r in everything if r["id"] not in open_now]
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
    regions = config("regions", root)
    render_pages(out, site, settings, grants, regions, now.date(), {**guide_blocks(root), **resource_blocks(root, site, regions["countries"])}, load_guides(root), gone)
    return grants
