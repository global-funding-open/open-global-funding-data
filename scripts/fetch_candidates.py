"""Read GOV.UK Find a Grant and save new international grants in pending/ for review.

Only facts are kept: name, funder, amounts, dates and link. The funder's description is not
copied. Each address is remembered in pending/seen.txt, so a rejected grant does not return.
"""
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from common import ROOT, config, write_json

LABELS = {
    "Location": "location",
    "Funding organisation": "funder",
    "Who can apply": "who_can_apply",
    "How much you can get": "amount",
    "Total size of grant scheme": "total_pool",
    "Opening date": "opens",
    "Closing date": "closes",
}
PAGE_SIZE = 10
MAX_PAGES = 40


class ListingParser(HTMLParser):
    """Collect the text after each known label, starting a new grant at each grant link."""

    def __init__(self, base):
        super().__init__()
        self.base, self.grants = base, []
        self.in_link, self.field = False, None

    def handle_starttag(self, tag, attrs):
        path = urlsplit(dict(attrs).get("href") or "").path if tag == "a" else ""
        if re.fullmatch(r"/grants/[^/]+", path):
            self.grants.append({"title": "", "url": urljoin(self.base, path)})
            self.in_link, self.field = True, None

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_link = False

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text or not self.grants:
            return
        grant = self.grants[-1]
        label = LABELS.get(text.rstrip(":").strip())
        if self.in_link:
            grant["title"] = f"{grant['title']} {text}".strip()
        elif label:
            self.field = label
        elif self.field and self.field not in grant:
            grant[self.field] = text


def parse_listing(page, base):
    parser = ListingParser(base)
    parser.feed(page)
    return [g for g in parser.grants if g["title"] and "funder" in g]


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "grants-feed-reader/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def fetch_all(source, get=download, pause=1.0):
    grants = {}
    for number in range(MAX_PAGES):
        page = get(f"{source['url']}?skip={number * PAGE_SIZE}&limit={PAGE_SIZE}&page={number + 1}")
        fresh = [g for g in parse_listing(page, source["url"]) if g["url"] not in grants]
        if not fresh:
            break
        grants.update({g["url"]: g for g in fresh})
        time.sleep(pause)
    if not grants:
        raise RuntimeError("No grants found. The page layout has probably changed.")
    return list(grants.values())


def save_new(grants, source, root=ROOT, today=None):
    today = today or datetime.now(timezone.utc).date()
    seen_path = root / "pending" / "seen.txt"
    seen = set(seen_path.read_text(encoding="utf-8").split()) if seen_path.exists() else set()
    added = []
    for grant in grants:
        if grant["url"] in seen or "international" not in grant.get("location", "").lower():
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", grant["url"].rsplit("/", 1)[-1].lower()).strip("-")[:80]
        write_json(root / "pending" / f"{slug}.json", {
            **grant, "source": source["id"], "source_licence": source["licence"], "fetched_on": today.isoformat(),
        })
        seen.add(grant["url"])
        added.append(slug)
    seen_path.write_text("".join(f"{url}\n" for url in sorted(seen)), encoding="utf-8")
    return added


if __name__ == "__main__":
    source = next(s for s in config("sources")["automated"] if s["id"] == "find-a-grant")
    try:
        found = fetch_all(source)
    except Exception as error:
        sys.exit(f"Could not read {source['name']}: {error}")
    added = save_new(found, source)
    print(f"Read {len(found)} grants, saved {len(added)} new candidates.")
