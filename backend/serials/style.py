"""Branch-aware prose revisions and evidence-based style recall. No model calls on feedback."""

import json
import re
from collections import defaultdict

from .workshop import WorkshopError, line

SCHEMA = """
CREATE TABLE IF NOT EXISTS prose_edits(
    version INTEGER PRIMARY KEY, chapter INTEGER NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS prose_chapter ON prose_edits(chapter,version);
CREATE TABLE IF NOT EXISTS feedback(
    id INTEGER PRIMARY KEY AUTOINCREMENT, book TEXT NOT NULL, anchor INTEGER NOT NULL,
    chapter INTEGER, paragraph INTEGER, paragraph_end INTEGER,
    kind TEXT NOT NULL, scope TEXT NOT NULL,
    person TEXT NOT NULL, original TEXT NOT NULL, revised TEXT NOT NULL, note TEXT NOT NULL,
    rule TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1,
    generalize INTEGER NOT NULL DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS feedback_anchor ON feedback(book,anchor);
CREATE TABLE IF NOT EXISTS style_reports(
    version INTEGER PRIMARY KEY, book TEXT NOT NULL, body TEXT NOT NULL, evidence TEXT NOT NULL);
"""
# Follow the current heads, not the most recently inserted versions.
PATHS = """WITH RECURSIVE active(book,id) AS (
    SELECT id,head FROM books
    UNION ALL SELECT a.book,v.parent FROM active a JOIN versions v ON v.id=a.id WHERE v.parent IS NOT NULL
) """
KINDS = {
    "like": "喜欢",
    "dislike": "不喜欢",
    "star": "范例",
    "note": "批注",
    "edit": "手改",
    "rewrite": "采纳重写",
}
SCOPES = {"version": "仅此版", "book": "本书", "genre": "同题材", "personal": "所有作品", "character": "人物"}
WEIGHTS = {"like": 1, "dislike": -1, "star": 2, "note": 0, "edit": 3, "rewrite": 2}


def paragraphs(text):
    return [s for s in re.split(r"\n+", text) if s.strip()]


def bodies(c, book, head=None):
    # Only one small row per text revision. Resolve the latest override on this branch.
    return {
        r["chapter"]: (r["version"], r["body"])
        for r in c.execute(
            """WITH RECURSIVE branch(id) AS (
                SELECT COALESCE(?,head) FROM books WHERE id=?
                UNION ALL SELECT v.parent FROM versions v JOIN branch b ON v.id=b.id
                WHERE v.parent IS NOT NULL AND v.book=?
            )
            SELECT e.* FROM branch b JOIN prose_edits e ON e.version=b.id ORDER BY e.version""",
            (head, book, book),
        )
    }


def selection(c, book, chapter, index, end=None):
    if type(chapter) != int or type(index) != int:
        raise WorkshopError("请选择章节或段落。")
    row = c.execute(
        PATHS
        + """SELECT v.data FROM versions v JOIN active a ON v.id=a.id
        WHERE a.book=? AND v.id=? AND v.kind='章节'""",
        (book, chapter),
    ).fetchone()
    if not row:
        raise WorkshopError("章节已不在当前分支，请刷新。")
    ch = json.loads(row["data"])
    anchor, body = bodies(c, book).get(chapter, (chapter, ch["text"]))
    parts = paragraphs(body)
    if not -1 <= index < len(parts):
        raise WorkshopError("段落已经变化，请刷新。")
    if end is not None and index != -1:
        if type(end) != int or not index <= end < len(parts):
            raise WorkshopError("段落已经变化，请刷新。")
    if index == -1:
        original = body
    elif end is None or end == index:
        original = parts[index]
    else:
        original = "\n".join(parts[index : end + 1])
    return anchor, ch, body, original


def excerpt(text, limit=360):
    if len(text) <= limit:
        return text
    n = limit // 2
    return text[:n] + " … " + text[-n:]


def difference(before, after):
    # Keep the part that actually changed even if it was in the middle of a long chapter.
    if max(len(before), len(after)) <= 450:
        return before, after
    start = end = 0
    limit = min(len(before), len(after))
    while start < limit and before[start] == after[start]:
        start += 1
    while end < limit - start and before[-end - 1] == after[-end - 1]:
        end += 1

    # Include enough shared words for a model to understand an insertion or deletion.
    def region(text):
        return excerpt(text[max(0, start - 80) : len(text) - max(0, end - 80)])

    return region(before), region(after)


def string(data, key, limit):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise WorkshopError(f"请检查输入，最多 {limit} 字。")
    return value.strip()


def record(lib, c, book, row, state, data):
    kind = string(data, "kind", 20)
    if kind == "toggle":
        fid = data.get("id")
        if type(fid) != int or not 0 < fid < 2**63:
            raise WorkshopError("无效反馈。")
        item = c.execute(
            PATHS
            + """SELECT f.* FROM feedback f JOIN active a ON a.id=f.anchor
            WHERE f.id=? AND f.book=?""",
            (fid, book),
        ).fetchone()
        if not item:
            raise WorkshopError("当前分支找不到该条反馈。")
        if not item["enabled"] and item["chapter"] and item["kind"] in ("like", "dislike", "star"):
            last = item["paragraph"] if item["paragraph_end"] is None else item["paragraph_end"]
            c.execute(
                """UPDATE feedback SET enabled=0 WHERE book=? AND anchor=? AND paragraph=?
                AND COALESCE(paragraph_end, paragraph)=?
                AND kind IN ('like','dislike','star') AND (kind='star')=?""",
                (book, item["anchor"], item["paragraph"], last, item["kind"] == "star"),
            )
        c.execute("UPDATE feedback SET enabled=1-enabled WHERE id=?", (fid,))
        return
    if kind not in KINDS:
        raise WorkshopError("反馈类型无效。")
    note = string(data, "note", 1200)
    chapter, index = data.get("chapter"), data.get("paragraph", -1)
    end = data.get("paragraphEnd")
    if index == -1:
        end = None
    scope = string(data, "scope", 24) or "auto"
    if chapter is not None and kind == "note" and scope == "auto":
        scope = "version"
    if scope == "version" and (chapter is None or kind not in ("note", "edit", "rewrite")):
        raise WorkshopError("仅此版只适用于正文批注和改稿。")
    auto = scope == "auto"
    person = string(data, "person", 100)
    revised = ""
    if chapter is None:
        if kind not in ("note", "star", "dislike"):
            raise WorkshopError("请指定对应章节。")
        anchor = row["head"]
        original = string(data, "sample", 3000)
        if kind != "note" and not original:
            raise WorkshopError("请填写示例文字。")
        index = None
    else:
        anchor, ch, body, original = selection(c, book, chapter, index, end)
        if data.get("source", anchor) != anchor:
            raise WorkshopError("正文已改变，请重新选择。")
    if kind == "note" and not note:
        raise WorkshopError("请填写批注。")
    cast = (state.get("bible") or {}).get("cast", {})
    if scope == "auto":
        names = [n for n in cast if n in note]
        if len(names) == 1:
            person = names[0]
            scope = "character"
        else:
            scope = "book"
    if scope not in SCOPES or (scope == "character" and person not in cast):
        raise WorkshopError("请选择有效的学习范围及人物。")
    if scope != "character":
        person = ""
    if kind in ("edit", "rewrite"):
        revised = string(data, "text", 20000)
        if not revised or revised == original.strip():
            raise WorkshopError("请先修改原文。")
        if index == -1:
            body = revised
        else:
            spans = [m.span() for m in re.finditer(r"[^\n]+", body) if m.group().strip()]
            last = index if end is None else end
            start, finish = spans[index][0], spans[last][1]
            body = body[:start] + revised + body[finish:]
        if len(body) > 20000:
            raise WorkshopError("修文后每章最多 20000 字。")
        lib.append(c, book, "修文", {})
        anchor = lib.book(c, book)["head"]
        c.execute("UPDATE versions SET title=? WHERE id=?", ("修文 · " + ch["title"], anchor))
        c.execute("INSERT INTO prose_edits VALUES(?,?,?)", (anchor, chapter, body))
        original, revised = difference(original, revised)
    elif chapter is not None and kind in ("like", "dislike", "star"):
        # Like / dislike are mutually exclusive. Repeated clicks retract a reaction.
        existing = c.execute(
            """SELECT id,kind FROM feedback WHERE book=? AND anchor=? AND chapter=?
            AND paragraph=? AND COALESCE(paragraph_end, paragraph)=?
            AND enabled=1 AND kind IN ('like','dislike','star') AND (kind='star')=?""",
            (book, anchor, chapter, index, index if end is None else end, kind == "star"),
        ).fetchall()
        for r in existing:
            c.execute("DELETE FROM feedback WHERE id=?", (r["id"],))
        if any(r["kind"] == kind for r in existing):
            return
    c.execute(
        """INSERT INTO feedback(book,anchor,chapter,paragraph,paragraph_end,kind,scope,person,original,revised,note,generalize)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            book,
            anchor,
            chapter,
            index,
            end,
            kind,
            scope,
            person,
            original if chapter is None else excerpt(original, 650),
            revised,
            note,
            auto and scope == "book",
        ),
    )


def traits(text):
    """Observable evidence, never use an unsupported inference as a hard constraint."""
    if not text:
        return set()
    found = set()
    if "“" in text or "「" in text:
        found.add("人物对白")
    if re.search("心想|心中|心里|暗自|不禁|意识到|他觉得|她觉得", text):
        found.add("直接写出心理")
    if re.search("好似|如同|仿佛|宛如|犹如", text):
        found.add("显式比喻")
    if re.search("不是.{1,45}而是|并非.{1,45}而是|这意味着|由此可见|归根结底", text):
        found.add("解释性归纳")
    if re.search("抬|伸|提|攥|推|递|捧|搁|摸|捏|拎|扯|瞥|压|掀|敲|捡|弯腰|抿|拢|蹲|捋", text):
        found.add("细小动作")
    sizes = [len(t) for t in re.split(r"[。！？\n]", text) if len(t.strip("” ")) > 1]
    if sizes and max(sizes) >= 8:
        found.add("短句" if sum(sizes) / len(sizes) < 21 else "长句")
    return found


def evidence(c, book, genre):
    rows = c.execute(
        PATHS
        + """
        SELECT f.*,v.number,v.title,b.meta FROM feedback f JOIN active a ON f.anchor=a.id
        JOIN books b ON b.id=f.book LEFT JOIN versions v ON v.id=f.chapter
        WHERE f.book=? OR (f.enabled=1 AND f.scope IN ('genre','personal')) ORDER BY f.id DESC""",
        (book,),
    )
    items = []
    for row in rows:
        r = dict(row)
        meta = json.loads(r.pop("meta"))
        if r["book"] != book and r["scope"] == "genre" and meta["genre"] != genre:
            continue
        r["sourceBook"] = meta["title"]
        r["label"] = KINDS[r["kind"]]
        r["scopeLabel"] = r["person"] or SCOPES[r["scope"]]
        # Explicitly shared lessons travel, but not the source manuscript or its characters.
        if r["book"] != book:
            r.update(original="", revised="", title="", number=None)
        items.append(r)
    return items


def for_learning(row):
    return row["enabled"] and row["scope"] != "version"


def patterns(items, aggregate=None):
    groups = defaultdict(dict)
    for r in items:
        if not for_learning(r):
            continue
        weight = WEIGHTS[r["kind"]]
        if not weight:
            continue
        old = traits(r["original"])
        new = traits(r["revised"])
        delta = {t: weight for t in old}
        if r["revised"]:
            delta = {t: weight for t in new - old}
            delta.update({t: -weight for t in old - new})
        for trait, amount in delta.items():
            key = (aggregate or r["scope"], r["person"], trait)
            source = (r["book"], r["chapter"] or r["original"], r["paragraph"], r.get("genre"))
            # Do not reinforce a rule by repeatedly starring the same sentence.
            groups[key].setdefault(source, amount)
    results = []
    for (scope, person, trait), votes in groups.items():
        score = sum(votes.values())
        support = sum(v * score > 0 for v in votes.values())
        stable = support >= 3 and support > len(votes) / 2 and abs(score) >= 3
        if aggregate:
            # Only a repeated tendency with independent support can travel across books.
            by_source = defaultdict(int)
            for source, amount in votes.items():
                by_source[source[0] if aggregate == "genre" else source[3]] += amount
            if not stable or sum(v * score > 0 for v in by_source.values()) < 2:
                continue
        if score:
            results.append(
                dict(
                    scope=scope,
                    person=person,
                    scopeLabel=person or SCOPES[scope],
                    trait=trait,
                    score=score,
                    count=len(votes),
                    stable=stable,
                )
            )
    return sorted(results, key=lambda r: (r["stable"], abs(r["score"])), reverse=True)


def snapshot(c, book, genre):
    items = evidence(c, book, genre)
    ids = {r["id"] for r in items if for_learning(r)}
    reports = []
    for r in c.execute(
        PATHS
        + """SELECT t.*,v.number FROM style_reports t JOIN active a ON t.version=a.id
        JOIN versions v ON v.id=t.version WHERE t.book=? ORDER BY t.version DESC LIMIT 10""",
        (book,),
    ):
        if set(json.loads(r["evidence"])) <= ids:
            reports.append({"number": r["number"], "body": r["body"]})
    # Cross-book automatic memory never exposes manuscript fragments or free-form notes.
    pool = []
    for row in c.execute(
        PATHS
        + """SELECT f.*,b.meta FROM feedback f JOIN active a ON a.id=f.anchor
        JOIN books b ON b.id=f.book WHERE f.enabled=1 AND f.generalize=1 ORDER BY f.id DESC"""
    ):
        r = dict(row)
        r["genre"] = json.loads(r.pop("meta"))["genre"]
        pool.append(r)
    trends = patterns(items)
    trends += patterns((r for r in pool if r["genre"] == genre), "genre")
    trends += patterns(pool, "personal")
    trends.sort(key=lambda r: r["stable"], reverse=True)
    return dict(book=book, items=items, patterns=trends, reports=reports, versionNotes=True)


def briefing(style, topic, actors):
    """Keep examples local and bound the material sent to the writer."""
    if not style:
        return {}

    def matches(r):
        return not r["person"] or r["person"] in actors

    def score(r):
        words = r["note"] + r["original"] + r["revised"] + r["rule"]
        matches = sum(pair in topic for pair in {words[i : i + 2] for i in range(len(words) - 1)})
        return (
            bool(r["person"]),
            min(matches, 12) + abs(WEIGHTS[r["kind"]]) + 3 * bool(r["note"]),
            r["id"],
        )

    rows = sorted(
        (
            r
            for r in style["items"]
            if for_learning(r) and matches(r) and (r["original"] or r["rule"] or r["note"])
        ),
        key=score,
        reverse=True,
    )
    examples = []
    for r in rows[:8]:
        item = {"范围": r["scopeLabel"], "来源": r["label"], "批注": r["note"][:400], "归纳": r["rule"]}
        if r["original"]:
            item["样本"] = excerpt(r["original"], 180)
        if r["revised"]:
            item["改为"] = excerpt(r["revised"], 180)
        examples.append(item)
    trends = [
        f"{x['scopeLabel']} · {'偏爱' if x['score'] > 0 else '慎用'}{x['trait']}（{x['count']}处）"
        for x in style["patterns"]
        if matches(x) and x["stable"]
    ][:8]
    return {
        "作者反馈": examples,
        "重复倾向": trends,
        "上次复盘（仅作参考）": style["reports"][0]["body"] if style["reports"] else "",
    }


def save_analysis(c, book, version, learning):
    for item in learning.get("items", []):
        if for_learning(item) and item.get("learned"):
            c.execute(
                "UPDATE feedback SET rule=? WHERE book=? AND id=? AND enabled=1",
                (item["rule"], book, item["id"]),
            )
    if learning.get("recap"):
        ids = [r["id"] for r in learning["items"] if for_learning(r)]
        c.execute(
            "INSERT INTO style_reports VALUES(?,?,?,?)",
            (version, book, learning["recap"], json.dumps(ids)),
        )


def learn(ask, style):
    pending = [
        r for r in style["items"] if for_learning(r) and not r["rule"] and r["book"] == style["book"]
    ][:12]
    if not pending:
        return
    examples = [
        {
            "id": r["id"],
            "反馈": r["label"],
            "范围": r["scopeLabel"],
            "原文": excerpt(r["original"], 650),
            "改稿": r["revised"],
            "批注": r["note"],
        }
        for r in pending
    ]
    analysis = ask("analysis", {"材料": examples})
    ids = {r["id"] for r in pending}

    def valid(o):
        return (
            isinstance(o.get("rules"), list)
            and all(
                isinstance(r, dict)
                and type(r.get("id")) == int
                and r["id"] in ids
                and line(r.get("rule"))
                and len(r["rule"]) <= 200
                for r in o["rules"]
            )
            and {r["id"] for r in o["rules"]} == ids
        )

    mapped = ask("taste", {"样本": examples, "文风观察": analysis[:1800]}, valid)
    rules = {r["id"]: r["rule"] for r in mapped["rules"]}
    for r in pending:
        r.update(rule=rules[r["id"]], learned=True)
