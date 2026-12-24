import csv
import io
import json
import re
import urllib.error
import xml.etree.ElementTree as ET

import pytest

from build import build
from check_links import build_report, check
from common import FOLDERS, ROOT, read_json, write_json
from fetch_candidates import fetch_all, parse_listing, save_new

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
    assert feed.findtext(".//item/link") == "https://example.org/x/#a-first"
    page = (repo / "_site/index.html").read_text()
    assert '"repo": "owner/name"' in page and "__TITLE__" not in page
    for name in ("grants", "subsidies", "vouchers", "prizes", "tenders", "scholarships"):  # Tabs in the one page.
        assert f'href="#{name}"' in page
    assert "oming soon" not in page and "robots.txt" in {p.name for p in (repo / "_site").iterdir()}
    assert {p.name for p in (repo / "_site").glob("*.html")} == {"index.html", "about.html", "contribute.html", "404.html"}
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
    assert page.count('href="./#tender-') == 3 and "prize-0" not in page and 'rel="canonical" href="https://example.org/tenders-in-africa.html"' in page
    assert "https://example.org/tenders-in-africa.html" in (repo / "_site/sitemap.xml").read_text()
    assert "tenders-in-africa.html" in (repo / "_site/about.html").read_text()
    assert not (repo / "_site/scholarships-for-african-students.html").exists()  # Too few listings for a page.
    assert not re.search(r"__[A-Z_]+__", page)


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
    assert page.count(f'value="{key}"') == 2 and "Both forms are on GitHub" not in page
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
