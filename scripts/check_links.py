"""Check the links of every listing and resource and write dist/link-report.json.

A 404 or 410 is reported as dead. Anything else that fails (a block, a timeout, a server
error) is "could not check", because many funder sites refuse automated visitors.
"""
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from common import ROOT, load_live, load_records, write_json

USER_AGENT = "Mozilla/5.0 (compatible; grants-link-checker/1.0)"


def check(url, opener=urllib.request.urlopen):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with opener(request, timeout=20) as response:
            return "ok", response.status
    except urllib.error.HTTPError as error:
        return ("dead" if error.code in (404, 410) else "could_not_check"), error.code
    except Exception:  # DNS, TLS, timeout or malformed reply: none of them prove the page is gone
        return "could_not_check", None


def build_report(root=ROOT, checker=check, today=None):
    today = today or datetime.now(timezone.utc).date()
    links = {}
    for record in load_live(root).values():
        for field in ("official_url", "application_url"):
            if field in record:
                links.setdefault(record[field], set()).add(record["id"])
    for item in load_records(root / "data" / "resources").values():
        if item["url"].startswith("https://"):
            links.setdefault(item["url"], set()).add("resources/" + item["id"])
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(checker, links))
    rows = [
        {"url": url, "grants": sorted(ids), "result": result, "http_status": code}
        for (url, ids), (result, code) in zip(links.items(), results)
    ]
    return {"checked_on": today.isoformat(), "links": sorted(rows, key=lambda r: (r["result"] != "dead", r["url"]))}


if __name__ == "__main__":
    report = build_report()
    write_json(ROOT / "dist" / "link-report.json", report)
    for row in report["links"]:
        print(f"{row['result']:16} {row['http_status'] or '-':>4} {row['url']}")
