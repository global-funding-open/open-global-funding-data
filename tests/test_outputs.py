import csv
import io
import json
import re
import shutil
import urllib.error
import xml.etree.ElementTree as ET

import pytest
from PIL import Image

from build import build
from calculators import answers, check_calculators, load_calculators
from check_links import build_report, check
from common import FOLDERS, ROOT, read_json, write_json
from fetch_candidates import fetch_all, parse_listing, save_new
from guides import check_guides
from validate import check_resources

GUIDES = [f"applying-for-{folder}.html" for folder in FOLDERS.values()]
FIXTURE = "tests/fixtures/find-a-grant.html"
SOURCE = {"id": "find-a-grant", "url": "https://example.gov.uk/grants", "licence": "OGL-UK-3.0"}


def test_build_writes_every_output(repo, make, now):
    write_json(repo / "data/grants/a-first.json", make(id="a-first", title="=HYPERLINK(1) & <b>"))
    write_json(repo / "data/grants/b-gone.json", make(id="b-gone", listing_state="withdrawn"))
    build(repo, repo="owner/name", site_url="https://example.org/x", now=now)

    api = json.loads((repo / "dist/active-grants.json").read_text())
    assert api["count"] == 1 and api["grants"][0]["computed"]["status"] == "upcoming"
    row = next(csv.DictReader(io.StringIO((repo / "dist/active-grants.csv").read_text(encoding="utf-8-sig"))))
    assert row["title"].startswith("'=")
    feed = ET.parse(repo / "dist/feed.xml")
    assert feed.findtext(".//item/link") == "https://example.org/x/listing/a-first.html"
    page = (repo / "_site/index.html").read_text()
    assert '"repo": "owner/name"' in page and "__TITLE__" not in page
    for name in ("grants", "subsidies", "vouchers", "prizes", "tenders", "scholarships"):  # Tabs in the one page.
        assert f'href="all-open-funding.html#{name}"' in page
    assert "oming soon" not in page and "robots.txt" in {p.name for p in (repo / "_site").iterdir()}
    assert {p.name for p in (repo / "_site").glob("*.html")} == {"index.html", "about.html", "api.html", "all-open-funding.html", "contribute.html", "resources.html", "paperwork-by-country.html", "calculators.html", "tracker.html", "after-you-win.html", "find-help.html", "404.html", *GUIDES}
    for path in (repo / "_site").glob("*.html"):
        assert not re.search(r"__[A-Z_]+__", path.read_text())
    assert not list((repo / "_site").glob("_*"))
    assert sum((repo / "_site" / f).stat().st_size for f in ("index.html", "style.css", "theme.js", "logo.svg")) < 100_000
    assert "https://github.com/owner/name/issues/new?template=submit-grant.yml" in (repo / "_site/contribute.html").read_text()


def test_every_category_is_published_with_its_own_pages(repo, make, now):
    kinds = {"prize": ("prizes", "Challenge prizes & awards"), "tender": ("tenders", "Public tenders & contracts")}
    for category, (folder, kind) in kinds.items():
        for n in range(3):
            name = f"{category}-{n}"
            write_json(repo / f"data/{folder}/{name}.json", make(id=name, category=category, funding_type=[kind], geography={"countries": ["KE"]}))
    assert {g["category"] for g in build(repo, site_url="https://example.org", now=now)} == set(kinds)
    page = (repo / "_site/tenders-in-africa.html").read_text()
    assert page.count('href="listing/tender-') == 3 and "prize-0" not in page and 'rel="canonical" href="https://example.org/tenders-in-africa.html"' in page
    assert "https://example.org/tenders-in-africa.html" in (repo / "_site/sitemap.xml").read_text()
    assert "tenders-in-africa.html" in (repo / "_site/about.html").read_text()
    assert not (repo / "_site/scholarships-for-african-students.html").exists()  # Too few listings for a page.
    assert not re.search(r"__[A-Z_]+__", page)


def test_resources_come_from_their_files(repo, make, now):
    item = {"id": "a-guide", "title": "A guide to <bids>", "provider": "An office", "need": "bids", "also": ["money"], "cost": "paid", "price": "KSh 100",
            "summary": "What the guide is about.", "url": "https://example.org/guide", "for_types": ["tender"],
            "for_applicants": ["SMEs & Small businesses"], "countries": ["KE"], "last_verified_on": "2026-12-20"}
    write_json(repo / "data/resources/a-guide.json", item)
    shutil.copytree(ROOT / "data/guides", repo / "data/guides")
    build(repo, site_url="https://example.org", now=now)
    pages = {p.name: p.read_text() for p in (repo / "_site").glob("*.html")}
    hub, table = pages["resources.html"], pages["find-help.html"]
    assert "A guide to &lt;bids&gt;" in table and 'data-country="KE"' in table and '["KE", "Kenya"]' in table and "KSh 100" in table
    assert 'data-need="bids|money"' in table and 'href="find-help.html?need=bids"><strong>' in table and "<span>1 provider</span>" in table
    assert "A guide to" not in hub and 'href="find-help.html"' in hub
    assert 'content="Guides, templates' in hub and "<!--description" not in hub
    for name in ("resources.html", "paperwork-by-country.html", "find-help.html", "after-you-win.html", *GUIDES):
        assert f"https://example.org/{name}" in (repo / "_site/sitemap.xml").read_text()
        assert name == "resources.html" or f'href="{name}"' in hub
        for anchor in re.findall(r'href="#([^"]+)"', pages[name]):
            assert f'id="{anchor}"' in pages[name]
        for file in re.findall(r'href="(templates/[^"]+)"', pages[name]):
            assert (repo / "_site" / file).stat().st_size < (450_000 if file.endswith(".zip") else 60_000)


def test_guides_come_from_text_files(repo, make, now):
    folder = repo / "data/guides"
    folder.mkdir(parents=True, exist_ok=True)
    text = "---\ntitle: Ask <well>\nsummary: How to ask.\nfor_types: [grant]\n---\n\nFirst **bold** & [a link](https://example.org/?a=1&b=2).\n\n## Steps\n\n1. One\n2. Two\n\n- A <b>\n"
    (folder / "ask-well.md").write_text(text)
    (folder / "long-one.md").write_text(text.replace("Ask <well>", "A long one").replace("for_types", "own_page: true\nfor_types"))
    assert check_guides(repo) == []
    build(repo, site_url="https://example.org", now=now)
    hub, page = (repo / "_site/resources.html").read_text(), (repo / "_site/guide-long-one.html").read_text()
    assert '<summary>Ask &lt;well&gt; <span class="time">1-minute read</span></summary>' in hub and 'href="guide-long-one.html"' in hub
    assert "<strong>bold</strong> &amp; " in hub and 'href="https://example.org/?a=1&amp;b=2"' in hub and "<li>A &lt;b&gt;</li>" in hub
    assert "<ol>\n<li>One</li>\n<li>Two</li>\n</ol>" in page and "<h2>Steps</h2>" in page and "__" not in re.sub(r"<script>.*?</script>", "", page, flags=re.S)
    assert "resources.html#ask-well" in (repo / "_site/applying-for-grants.html").read_text()
    assert "guide-long-one.html" in (repo / "_site/sitemap.xml").read_text()
    (folder / "later.md").write_text(text.replace("for_types", "stage: after\nfor_types").replace("Ask <well>", "After the win"))
    build(repo, site_url="https://example.org", now=now)
    assert "After the win" in (repo / "_site/after-you-win.html").read_text() and "After the win" not in (repo / "_site/resources.html").read_text()
    for name, bad in (("Bad Name.md", text), ("a.md", "no settings"), ("b.md", text.replace("[grant]", "[loan]")), ("c.md", text.replace("https://example.org", "javascript:x")),
                      ("d.md", text.replace("summary", "other")), ("e.md", text.replace("Ask <well>", "Ask: well"))):
        (folder / name).write_text(bad)
        assert len(check_guides(repo)) == 1, name
        (folder / name).unlink()


def test_topic_pages_link_to_guides_and_help(repo, make, now):
    for n in range(3):
        write_json(repo / f"data/grants/k-{n}.json", make(id=f"k-{n}", geography={"countries": ["KE"]}))
    build(repo, site_url="https://example.org", now=now)
    page = (repo / "_site/grants-for-ngos-in-kenya.html").read_text()
    assert 'href="applying-for-grants.html"' in page and 'href="find-help.html?for=grant&amp;country=KE"' in page


def test_calculators_come_from_files_and_add_up(repo, make, now):
    sums = {c["id"]: answers(c) for c in load_calculators(ROOT) if "inputs" in c}
    assert sums["amount-to-ask-for"] == pytest.approx({"need": 450000, "buffer": 22500, "overhead": 47250, "ask": 519750, "ask_theirs": 3998.0769})
    assert sums["afford-a-subsidy"] == {"back": 5000, "gap": 4000, "loan": 400, "final": 5400}
    assert sums["tender-price"]["even"] * 0.92 == pytest.approx(sums["tender-price"]["total"]) and sums["tender-price"]["total"] == pytest.approx(25152.9375)
    assert sums["voucher-share"]["you"] == 2800 and sums["scholarship-gap"]["gap"] == 7300 and sums["sales-to-cover-costs"] == {"left": 10, "needed": 200, "result": -500}
    assert sums["worth-applying"] == {"chance": 1.25, "average": 6.25}

    item = read_json(ROOT / "data/calculators/voucher-share.json")
    path = repo / "data/calculators/voucher-share.json"
    write_json(path, item)
    assert check_calculators(repo) == []
    build(repo, site_url="https://example.org", now=now)
    assert 'href="calculators.html#voucher-share"' in (repo / "_site/applying-for-vouchers.html").read_text()
    assert 'id="voucher-share"' in (repo / "_site/calculators.html").read_text() and "Open the calculator" in (repo / "_site/resources.html").read_text()
    for formula in ("quote + nothing", "quote / 0", "__import__('os')", "quote **", "max(quote)"):
        write_json(path, {**item, "results": [{**item["results"][0], "formula": formula}]})
        assert len(check_calculators(repo)) == 1, formula


def test_country_paperwork_comes_from_the_same_files(repo, make, now):
    item = {"id": "a-permit", "title": "A permit", "provider": "An office", "need": "register", "cost": "paid", "price": "KSh 100", "takes": "About 1 day",
            "bring": ["Minutes & rules"], "summary": "What the permit is about.", "url": "https://example.org/permit", "for_types": ["grant"],
            "for_applicants": ["SMEs & Small businesses"], "countries": ["KE"], "last_verified_on": "2026-12-20"}
    write_json(repo / "data/resources/a-permit.json", item)
    build(repo, site_url="https://example.org", now=now)
    page = (repo / "_site/paperwork-by-country.html").read_text()
    assert 'id="ke"><summary>Kenya' in page and "Minutes &amp; rules" in page and "About 1 day" in page and "20 December 2026" in page


def test_resource_mistakes_are_caught(repo, now):
    good = read_json(ROOT / "data/resources/a4id-legal-help.json")
    write_json(repo / "data/resources/a4id-legal-help.json", good)
    assert check_resources(repo, now.date().replace(day=31)) == []
    for change in ({"id": "other"}, {"need": "other"}, {"also": ["other"]}, {"price": "10"}, {"countries": ["XX"]}, {"url": "templates/none.docx"}, {"url": "http://example.org"}, {"extra": 1}):
        write_json(repo / "data/resources/a4id-legal-help.json", {**good, **change})
        assert len(check_resources(repo, now.date().replace(day=31))) == 1, change


def test_section_settings_match_the_schema():
    sections = read_json(ROOT / "config/site.json")["sections"]
    assert {s["category"]: s["page"] for s in sections} == FOLDERS


def test_forms_replace_github_once_configured(repo, now):
    site = json.loads((repo / "config/site.json").read_text())
    write_json(repo / "config/site.json", {**site, "form_key": ""})
    build(repo, now=now)
    page = (repo / "_site/contribute.html").read_text()
    assert "form action" not in page and "access_key" not in page and "Both forms are on GitHub" in page

    key = "00000000-0000-4000-8000-000000000000"
    write_json(repo / "config/site.json", {**site, "form_key": key})
    build(repo, now=now)
    page = (repo / "_site/contribute.html").read_text()
    assert page.count(f'value="{key}"') == 3 and "Both forms are on GitHub" not in page
    assert "Web3Forms" in (repo / "_site/about.html").read_text()
    write_json(repo / "config/site.json", {**site, "form_key": "someone@example.org"})
    with pytest.raises(ValueError):
        build(repo, now=now)


def test_link_results():
    def failing(code):
        def opener(request, timeout):
            raise urllib.error.HTTPError(request.full_url, code, "", {}, None)
        return opener

    def broken(request, timeout):
        raise TimeoutError

    assert check("https://example.org", failing(404)) == ("dead", 404)
    assert check("https://example.org", failing(403)) == ("could_not_check", 403)
    assert check("https://example.org", broken) == ("could_not_check", None)


def test_dead_link_reaches_the_api(repo, make, now):
    write_json(repo / "data/grants/a-first.json", make(id="a-first"))
    write_json(repo / "dist/link-report.json", build_report(repo, lambda url: ("dead", 404)))
    assert build(repo, now=now)[0]["computed"]["dead_link"] is True


def test_feed_is_parsed_filtered_and_remembered(repo):
    page = open(FIXTURE, encoding="utf-8").read()
    grants = parse_listing(page, SOURCE["url"])
    assert [g["title"] for g in grants] == ["School links", "Local trees"]
    assert grants[0]["amount"] == "From £1,000 to £5,000"
    assert save_new(grants, SOURCE, repo) == ["school-links-1"]
    saved = repo / "pending/school-links-1.json"
    assert "Description text." not in saved.read_text()
    assert read_json(saved)["source_licence"] == "OGL-UK-3.0"
    saved.unlink()  # rejected by a maintainer
    assert save_new(grants, SOURCE, repo) == []


def test_feed_stops_on_repeated_page_and_fails_on_empty():
    page = open(FIXTURE, encoding="utf-8").read()
    assert len(fetch_all(SOURCE, lambda url: page, pause=0)) == 2
    with pytest.raises(RuntimeError):
        fetch_all(SOURCE, lambda url: "<html></html>", pause=0)


def test_alerts_appear_once_configured(repo, make, now):
    closing = {"type": "fixed", "closes_on": "2027-01-31", "closes_at": "17:00", "timezone": "Africa/Nairobi"}
    write_json(repo / "data/grants/a-first.json", make(id="a-first", deadline=closing))
    site = json.loads((repo / "config/site.json").read_text())
    write_json(repo / "config/site.json", {**site, "brevo_form_url": ""})
    assert build(repo, now=now)[0]["computed"]["closes_utc"] == "2027-01-31T14:00:00Z"
    assert all("sibforms" not in p.read_text() for p in (repo / "_site").glob("*.html"))

    write_json(repo / "config/site.json", {**site, "brevo_form_url": "https://abc.sibforms.com/serve/XYZ_1-2==", "contact_email": "hello@example.org"})
    build(repo, site_url="https://example.org/x", now=now)
    assert 'action="https://abc.sibforms.com/serve/XYZ_1-2=="' in (repo / "_site/index.html").read_text()
    for page in ("index", "about"):
        assert 'content="https://example.org/x/banner.png"' in (repo / f"_site/{page}.html").read_text()
    assert 'content="https://example.org/x/about.html"' in (repo / "_site/about.html").read_text()
    assert "mailto:hello@example.org" in (repo / "_site/about.html").read_text()
    write_json(repo / "config/site.json", {**site, "brevo_form_url": "https://sibforms.com"})
    with pytest.raises(ValueError):
        build(repo, now=now)


def test_search_engines_get_titles_links_and_facts(repo, make, now):
    for n, places in enumerate(({"countries": ["GH", "KE"]}, {"countries": ["GH"]}, {"countries": ["GH", "MW"]}, {"regions": ["africa"]})):
        write_json(repo / f"data/grants/g-{n}.json", make(id=f"g-{n}", geography=places))
    build(repo, site_url="https://example.org", now=now)
    site = repo / "_site"
    home, ghana, places = ((site / f).read_text() for f in ("index.html", "grants-and-tenders-in-ghana.html", "sitemap.xml"))
    assert "<title>Grants, tenders and scholarships in Africa | OpGFD</title>" in home and 'href="grants-and-tenders-in-ghana.html"' in home
    facts = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home)[1])
    assert [item["@type"] for item in facts["@graph"]] == ["WebSite", "Dataset"]
    assert "BreadcrumbList" in ghana and "g-3" not in ghana and ghana.index("listing/g-1") < ghana.index("listing/g-0")
    assert "grants-for-ngos-in-africa.html" in ghana and "about.html</loc></url>" in places and "in-ghana.html</loc><lastmod>" in places


def test_closing_soon_page_and_open_listings_under_a_guide(repo, make, now):
    from datetime import timedelta
    for n, days in enumerate((3, 20, 30, 45)):
        write_json(repo / f"data/tenders/t-{n}.json", make(id=f"t-{n}", category="tender", funding_type=["Public tenders & contracts"], geography={"countries": ["GH"]},
                   deadline={"type": "fixed", "closes_on": (now.date() + timedelta(days=days)).isoformat()}))
    (repo / "data/guides").mkdir(parents=True, exist_ok=True)
    (repo / "data/guides/a-guide.md").write_text("---\ntitle: Bid in Ghana\nsummary: How to bid.\nfor_types: [tender]\nown_page: true\nlistings: grants-and-tenders-in-ghana\n---\n\nText.\n")
    build(repo, site_url="https://example.org", now=now)
    soon, guide = ((repo / "_site" / f).read_text() for f in ("funding-closing-this-month-in-africa.html", "guide-a-guide.html"))
    assert soon.count('href="listing/t-') == 3 and "listing/t-3" not in soon and 'data-link="https://example.org/funding-closing-this-month-in-africa.html"' in soon
    assert guide.count('href="listing/t-') == 4 and 'href="grants-and-tenders-in-ghana.html"' in guide


def test_each_listing_has_a_page_to_share(repo, make, now):
    write_json(repo / "data/grants/a-first.json", make(id="a-first", title='Seeds & "tools" <b>'))
    write_json(repo / "data/grants/b-gone.json", make(id="b-gone", listing_state="withdrawn"))
    build(repo, site_url="https://example.org", now=now)
    site = repo / "_site"
    page = (site / "listing/a-first.html").read_text()
    assert '<meta property="og:title" content="Seeds &amp; &quot;tools&quot; &lt;b&gt;">' in page and "<b>\n" not in page
    assert '<link rel="canonical" href="https://example.org/listing/a-first.html">' in page
    assert 'data-link="https://example.org/listing/a-first.html"' in page and 'src="share.js"' in page
    assert '<meta property="og:image" content="https://example.org/listing/a-first.png">' in page
    with Image.open(site / "listing/a-first.png") as image:
        assert image.size == (1200, 630)
    with Image.open(site / "listing/a-first-details.png") as image:
        assert image.size == (1080, 1350)
    assert (site / "listing/a-first.png").stat().st_size < 60_000 and not (site / "listing/b-gone.png").exists()
    assert not re.search(r"__[A-Z_]+__", page)
    gone = (site / "listing/b-gone.html").read_text()  # A shared link still says something once a listing has gone.
    assert "no longer list this" in gone and 'content="noindex"' in gone and "sharehere" not in gone and "banner.png" in gone
    places = (site / "sitemap.xml").read_text()
    assert "listing/a-first.html" in places and "b-gone" not in places
    api = json.loads((site / "dist/active-grants.json").read_text())
    assert api["grants"][0]["computed"]["page_url"] == "https://example.org/listing/a-first.html"


def test_home_page_can_be_read_without_javascript(repo, make, now):
    for n in range(12):
        write_json(repo / f"data/grants/grant-{n}.json", make(id=f"grant-{n}"))
    build(repo, site_url="https://example.org", now=now)
    home = (repo / "_site/index.html").read_text().split("<script>")[0]
    assert home.count('<li class="card">') == 10 and "12 grants" in home
    assert (repo / "_site/all-open-funding.html").read_text().count('href="listing/grant-') == 12


def test_api_description_matches_the_data(repo, make, now):
    write_json(repo / "data/grants/a-first.json", make(id="a-first"))
    build(repo, site_url="https://example.org", now=now)
    spec = json.loads((repo / "_site/openapi.json").read_text())
    for path in spec["paths"]:
        assert (repo / "_site" / path.lstrip("/")).exists()
    api = json.loads((repo / "dist/active-grants.json").read_text())
    shapes = spec["components"]["schemas"]
    assert set(api) == set(shapes["List"]["properties"])
    assert set(api["grants"][0]["computed"]) == set(shapes["Listing"]["properties"]["computed"]["properties"])
