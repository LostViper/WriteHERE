"""Chapter-by-chapter archive. Only checked chapters contribute story facts."""

import json
from . import pilot

SCHEMA = """
CREATE TABLE IF NOT EXISTS archive_pages(
    version INTEGER PRIMARY KEY REFERENCES versions(id), page TEXT NOT NULL);
"""
# Build a compact index once. Don't re-read hundreds of full bible snapshots on every lookup.
PATH = """WITH RECURSIVE branch(id) AS (
    SELECT ? UNION ALL SELECT parent FROM versions v JOIN branch b ON b.id=v.id
    WHERE parent IS NOT NULL)
    SELECT p.page FROM branch b JOIN archive_pages p ON p.version=b.id ORDER BY b.id"""

WORLD = ("地点", "势力", "制度", "技艺", "规则", "物件", "其他")


def entries(rows, cast, text=None):
    """Ignore malformed or unsupported entries without losing the rest of the chapter."""
    if not isinstance(rows, list):
        return []
    accepted = []
    for row in rows[:24]:
        if not isinstance(row, dict):
            continue

        def get(key, limit):
            value = row.get(key)
            return value.strip() if isinstance(value, str) and len(value) <= limit else ""

        kind = get("kind", 8)
        name = get("name", 80)
        detail = get("detail", 400)
        if not name or not detail:
            continue
        entry = dict(kind=kind, name=name, detail=detail)
        if kind == "关系":
            other = get("other", 80)
            if name not in cast or other not in cast or name == other:
                continue
            entry["other"] = other
        elif kind == "人物":
            if name not in cast:
                continue
        elif kind not in WORLD:
            continue
        if text is not None:
            quote = get("quote", 160)
            if len(quote) < 2 or quote not in text:
                continue
            entry["quote"] = quote
        if entry not in accepted:
            accepted.append(entry)
    return accepted


def diff(previous, current):
    return dict(
        added=[s for s in current if s not in previous],
        removed=[s for s in previous if s not in current],
    )


def index(c, vid, number, data, prior, book):
    b = data["bible"]
    prior = prior or {}
    changes = {}
    for name, facts in b["known"].items():
        old = prior.get("known", {}).get(name, [])
        changes[name] = [s.removeprefix(f"第{number}章 · ") for s in facts[len(old) :]]
    notes = data.get("archive", [])
    if book == "tang" and data.get("origin") == "试点样章":
        notes = pilot.ARCHIVE.get(data["title"], [])
    page = dict(
        id=vid,
        number=number,
        volume=b["volume"],
        title=data["title"],
        event=data["event"],
        known={n: f for n, f in changes.items() if f},
        introduced=[n for n in b["cast"] if n not in prior.get("cast", {})],
        records=entries(notes, b["cast"], data["text"]),
    )
    for key in ("resources", "threads"):
        page[key] = diff(prior.get(key, []), b[key])
    c.execute(
        "INSERT INTO archive_pages(version,page) VALUES(?,?)",
        (vid, json.dumps(page, ensure_ascii=False)),
    )


def backfill(c):
    rows = c.execute("""SELECT v.id,v.book,v.number,v.data,parent.data AS prior FROM versions v
        LEFT JOIN versions parent ON parent.id=v.parent
        LEFT JOIN archive_pages p ON p.version=v.id
        WHERE v.kind='章节' AND p.version IS NULL ORDER BY v.id""")
    for row in rows:
        prior = json.loads(row["prior"]).get("bible") if row["prior"] else None
        index(c, row["id"], row["number"], json.loads(row["data"]), prior, row["book"])


def pages(c, head):
    return [json.loads(r["page"]) for r in c.execute(PATH, (head,))]


def foundations(book, bible):
    if not bible:
        return []
    raw = pilot.FOUNDATIONS if book == "tang" else bible.get("foundations", [])
    return entries(raw, bible["cast"])


def context(c, book, head, bible):
    """Use the latest state of each named entry. Limit prompt size later, by scene relevance."""
    current = {}

    def put(record, source):
        kind = record["kind"]
        who = [record["name"]]
        if kind == "关系":
            who = sorted([*who, record["other"]])
        key = (kind, *who)
        current.pop(key, None)
        current[key] = f"{source} · {kind} · {'与'.join(who)}　{record['detail']}"

    for record in foundations(book, bible):
        put(record, "初设")
    for page in pages(c, head):
        for r in page["records"]:
            put(r, f"第{page['number']}章")
    return list(current.values())


def view(lib, c, book, at):
    info = lib.book(c, book)
    head = info["head"]
    path = pages(c, head)
    if at is not None:
        pos = next((i for i, p in enumerate(path) if str(p["id"]) == at), None)
        if pos is None:
            from .workshop import WorkshopError

            raise WorkshopError("所选章节不在当前分支。")
        path = path[: pos + 1]
        head = path[-1]["id"]
    state = json.loads(lib.version(c, book, head)["data"])
    b = state.get("bible")
    if b:
        from .workshop import volume_cards

        b["volumes"] = volume_cards(b)
    trace = {}
    if path:
        trace = json.loads(lib.version(c, book, path[-1]["id"])["data"]).get("trace", {})
    # Evidence always refers to the published wording at the time of the check.
    revisions = c.execute(
        """WITH RECURSIVE branch(id) AS (
        SELECT ? UNION ALL SELECT v.parent FROM versions v JOIN branch a ON a.id=v.id
        WHERE v.parent IS NOT NULL)
        SELECT DISTINCT chapter FROM prose_edits e JOIN branch a ON e.version=a.id""",
        (head,),
    )
    edited = {r["chapter"] for r in revisions}
    for p in path:
        p["edited"] = p["id"] in edited
    return dict(
        head=info["head"],
        pages=path,
        base=foundations(book, b),
        trace=trace,
        bible=b,
        guide=state.get("guide", ""),
        choices=state.get("choices", []),
        decision=state.get("decision"),
    )
