"""Short guides: one text file each in data/guides/, turned into web pages."""

import html
import re
from pathlib import Path

import yaml

from common import FOLDERS, ROOT

FIELDS = {"title": str, "summary": str, "order": int, "for_types": list, "own_page": bool, "stage": str, "listings": str}
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def split(text):
    """The settings between the two --- lines, and the guide itself."""
    parts = re.fullmatch(r"\ufeff?---\r?\n(.*?)\r?\n---\r?\n(.*)", text, flags=re.S)
    if not parts:
        raise ValueError("start the file with settings between two lines of ---")
    try:
        settings = yaml.safe_load(parts[1])
    except yaml.YAMLError as error:
        raise ValueError(f"the settings at the top cannot be read. Put quotes around a title that has a colon ({error.__class__.__name__})") from error
    return settings if isinstance(settings, dict) else {}, parts[2].replace("\r\n", "\n").strip()


def load_guides(root=ROOT):
    """Every guide, in the order they are shown."""
    guides = []
    for path in sorted((Path(root) / "data" / "guides").glob("*.md")):
        settings, body = split(path.read_text(encoding="utf-8"))
        guides.append({"order": 500, "own_page": False, "stage": "before", **settings, "id": path.stem, "body": body})
    return sorted(guides, key=lambda g: (g["order"], g["title"]))


def check_guides(root=ROOT):
    problems = []
    for path in sorted((Path(root) / "data" / "guides").glob("*")):
        try:
            if path.name.startswith("."):
                continue
            if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*\.md", path.name):
                raise ValueError("name the file with small letters, numbers and dashes, ending in .md")
            settings, body = split(path.read_text(encoding="utf-8"))
            for name, kind in FIELDS.items():
                if name in settings and type(settings[name]) is not kind:
                    raise ValueError(f"{name} has the wrong kind of value")
            missing = [n for n in ("title", "summary", "for_types") if not settings.get(n)]
            if missing or not body:
                raise ValueError("missing: " + ", ".join(missing or ["the text of the guide"]))
            if settings.get("stage", "before") not in ("before", "after"):
                raise ValueError("stage must be before or after")
            unknown = [str(n) for n in settings if n not in FIELDS] + [str(t) for t in settings["for_types"] if t not in FOLDERS]
            if unknown:
                raise ValueError("not known: " + ", ".join(unknown))
            for _, url in LINK.findall(body):
                if not re.match(r"https://|#|\./|[a-z0-9-]+\.html|templates/", url):
                    raise ValueError(f"link must start with https:// or point to a page of this site: {url}")
                if url.startswith("templates/") and not (Path(root) / "docs" / url).exists():
                    raise ValueError(f"docs/{url} does not exist")
        except (ValueError, UnicodeDecodeError) as error:
            problems.append(f"data/guides/{path.name}: {error}")
    return problems


def words(text):
    """Bold and links. Everything else is shown exactly as written."""
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return LINK.sub(lambda m: f'<a href="{html.escape(html.unescape(m[2]))}"{" download" if m[2].startswith("templates/") else ""}>{m[1]}</a>', text)


def to_html(body, heading=2):
    """Paragraphs, ## headings, - bullets and 1. steps. A blank line starts something new."""
    out = []
    for block in re.split(r"\n\s*\n", body):
        lines = block.strip().split("\n")
        for tag, mark in (("ul", r"[-*]\s+"), ("ol", r"\d+[.)]\s+")):
            if re.match(mark, lines[0]):
                items = re.split(rf"(?m)^{mark}", "\n".join(lines))[1:]
                out.append(f"<{tag}>\n" + "\n".join(f"<li>{words(' '.join(i.split()))}</li>" for i in items) + f"\n</{tag}>")
                break
        else:
            title = re.match(r"#+\s+(.*)", lines[0])
            if title:
                out.append(f"<h{heading}>{words(title[1])}</h{heading}>")
                lines = lines[1:]
            if lines:
                out.append(f"<p>{words(' '.join(lines))}</p>")
    return "\n".join(out)
