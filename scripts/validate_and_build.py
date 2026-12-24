"""Check every record, then build the data files and the website. Nothing is built if a record is wrong.

Usage: python scripts/validate_and_build.py [--repo owner/name] [--site-url https://...]
"""
import argparse
import sys

from build import build
from validate import validate_all

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="")
    parser.add_argument("--site-url", default="")
    args = parser.parse_args()
    count, problems = validate_all()
    for problem in problems:
        print(f"ERROR {problem}")
    if problems:
        sys.exit(f"{len(problems)} problems found. Nothing was built.")
    grants = build(repo=args.repo, site_url=args.site_url)
    print(f"{count} records checked. {len(grants)} listings published.")
