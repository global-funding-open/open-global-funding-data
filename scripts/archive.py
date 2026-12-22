"""Move fixed-deadline grants that have closed into data/archive/<closing year>/."""
from datetime import datetime, timezone

from common import ROOT, load_records, status


def archive_closed(root=ROOT, now=None):
    now = now or datetime.now(timezone.utc)
    moved = []
    for path, record in load_records(root / "data" / "grants").items():
        if status(record, now) != "closed":
            continue
        target = root / "data" / "archive" / record["deadline"]["closes_on"][:4] / path.name
        if target.exists():
            raise FileExistsError(f"{target} already exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        path.rename(target)
        moved.append(path.stem)
    return moved


if __name__ == "__main__":
    moved = archive_closed()
    print(f"Archived {len(moved)}: {', '.join(moved) or 'none'}")
