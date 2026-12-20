"""Append-only book versions, local HTTP endpoints and bounded generation jobs."""

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request, Response
from . import archive, pilot, style
from .workshop import Model, WorkshopError, chapter_run, dump, ROLES
from .preferences import Preferences


class Conflict(WorkshopError):
    pass


class Stopped(Exception):
    pass


def field(data, name, limit=2000, required=False):
    s = data.get(name, "")
    if not isinstance(s, str) or len(s) > limit or (required and not s.strip()):
        raise WorkshopError("请检查 " + name + " 的填写内容与长度。")
    return s.strip()


class Library:
    def __init__(self, path, provider=Model):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.provider = provider
        self.preferences = Preferences()
        with self.db() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS books(
              id TEXT PRIMARY KEY, meta TEXT NOT NULL, head INTEGER, revision INTEGER DEFAULT 0,
              job TEXT, phase TEXT DEFAULT '', progress INTEGER DEFAULT 0, error TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS versions(
              id INTEGER PRIMARY KEY, book TEXT NOT NULL, parent INTEGER, number INTEGER NOT NULL,
              kind TEXT NOT NULL, title TEXT, data TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS book_versions ON versions(book,id);
            CREATE TABLE IF NOT EXISTS preferences(id INTEGER PRIMARY KEY, data TEXT NOT NULL);
            """)
            c.executescript(style.SCHEMA)
            c.executescript(archive.SCHEMA)
            if "progress" not in {row[1] for row in c.execute("PRAGMA table_info(books)")}:
                c.execute("ALTER TABLE books ADD COLUMN progress INTEGER DEFAULT 0")
            if "paragraph_end" not in {row[1] for row in c.execute("PRAGMA table_info(feedback)")}:
                c.execute("ALTER TABLE feedback ADD COLUMN paragraph_end INTEGER")
            c.execute("BEGIN IMMEDIATE")
            archive.backfill(c)
            c.execute(
                "UPDATE books SET job=NULL, phase='', error='上次写作中断，可从已保存的版本继续。' WHERE job IS NOT NULL"
            )
            if not c.execute("SELECT 1 FROM books WHERE id='tang'").fetchone():
                c.execute("INSERT INTO books(id,meta) VALUES('tang',?)", (dump(pilot.META),))
                for chapter in pilot.opening():
                    self.append(c, "tang", "章节", chapter)

    @contextmanager
    def db(self, write=False):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            with c:
                if write:
                    c.execute("BEGIN IMMEDIATE")
                yield c
        finally:
            c.close()

    @staticmethod
    def book(c, book):
        row = c.execute("SELECT * FROM books WHERE id=?", (book,)).fetchone()
        if not row:
            raise WorkshopError("找不到这本书。")
        return row

    @staticmethod
    def version(c, book, vid):
        if type(vid) != int:
            raise WorkshopError("无效版本。")
        row = c.execute("SELECT * FROM versions WHERE book=? AND id=?", (book, vid)).fetchone()
        if not row:
            raise WorkshopError("没有找到这个版本。")
        return row

    def append(self, c, book, kind, patch):
        head = self.book(c, book)["head"]
        prev = self.version(c, book, head) if head else None
        # Text belongs to one chapter only. Other versions carry state, not copies of earlier chapters.
        data = json.loads(prev["data"]) if prev else {"guide": "", "choices": [], "decision": None}
        prior = data.get("bible")
        for key in ("text", "trace", "origin", "title", "event", "archive"):
            data.pop(key, None)
        data.update(patch)
        number = (prev["number"] if prev else 0) + int(kind == "章节")
        vid = c.execute(
            "INSERT INTO versions(book,parent,number,kind,title,data) VALUES(?,?,?,?,?,?)",
            (book, head, number, kind, data.get("title", kind), dump(data)),
        ).lastrowid
        if kind == "章节":
            archive.index(c, vid, number, data, prior, book)
        c.execute("UPDATE books SET head=?,revision=revision+1,error='' WHERE id=?", (vid, book))

    def create(self, data):
        meta = {
            "title": field(data, "title", 60, True),
            "genre": field(data, "genre", 40, True),
            "idea": field(data, "idea", 4000, True),
            "sources": [],
        }
        book = uuid.uuid4().hex
        with self.db(True) as c:
            c.execute("INSERT INTO books(id,meta) VALUES(?,?)", (book, dump(meta)))
            self.append(c, book, "创意", {"guide": field(data, "guide", 4000)})
        return book

    def detail(self, book):
        with self.db() as c:
            c.execute("BEGIN")
            r = self.book(c, book)
            current = self.version(c, book, r["head"])
            versions = [
                dict(v)
                for v in c.execute(
                    "SELECT id,parent,number,kind,title,created FROM versions WHERE book=? ORDER BY id DESC",
                    (book,),
                )
            ]
            data = json.loads(current["data"])
            for k in ("text", "trace", "archive"):
                data.pop(k, None)
            return dict(
                id=book,
                meta=json.loads(r["meta"]),
                head=r["head"],
                revision=r["revision"],
                running=bool(r["job"]),
                phase=r["phase"],
                progress=r["progress"] or 0,
                error=r["error"],
                versions=versions,
                style=style.snapshot(c, book, json.loads(r["meta"])["genre"]),
                state=data,
            )

    def act(self, book, data):
        op = field(data, "action", 30, True)
        with self.db(True) as c:
            r = self.book(c, book)
            if data.get("revision") != r["revision"]:
                raise Conflict("版本已变化，请刷新后再操作。")
            if op == "stop":
                c.execute("UPDATE books SET job=NULL,phase='',revision=revision+1 WHERE id=?", (book,))
                return
            version = self.version(c, book, r["head"])
            state = json.loads(version["data"])
            if op == "feedback":
                editing = data.get("kind") in ("edit", "rewrite")
                if editing and r["job"]:
                    raise Conflict("请先暂停写作，再修改正文。")
                style.record(self, c, book, r, state, data)
                if not editing:
                    c.execute("UPDATE books SET revision=revision+1 WHERE id=?", (book,))
                return
            if r["job"]:
                raise Conflict("正在写作，请先暂停。")
            if op == "restore":
                target = self.version(c, book, data.get("version"))
                c.execute(
                    "UPDATE books SET head=?,revision=revision+1,error='' WHERE id=?",
                    (target["id"], book),
                )
            elif op == "guide":
                self.append(c, book, "创作指示", {"guide": field(data, "guide", 4000)})
            elif op == "decide":
                card = state["decision"]
                if not card:
                    raise Conflict("当前没有待决事项。")
                index = data.get("index")
                note = field(data, "note")
                if index is not None and (type(index) != int or not 0 <= index < len(card["options"])):
                    raise WorkshopError("请选择有效选项。")
                if index is None and not note:
                    raise WorkshopError("请选择或写下你的决定。")
                selected = card["options"][index] if index is not None else {}
                choice = {
                    "question": card["question"],
                    "answer": selected.get("label", "自定"),
                    "detail": selected.get("cost", ""),
                    "note": note,
                    "after": version["number"],
                }
                patch = {"decision": None, "choices": state["choices"] + [choice]}
                if data.get("sample"):
                    if book != "tang" or card != pilot.CARD or note or index not in (0, 1):
                        raise WorkshopError("自定方向请用模型续写。")
                    patch.update(pilot.branch(state["bible"], index))
                    self.append(c, book, "章节", patch)
                else:
                    self.append(c, book, "决定", patch)
            elif op == "run":
                if state["decision"] or state.get("finished"):
                    raise Conflict("请先处理待决事项，或切回未完结的版本。")
                conf = self.preferences.read(c)
                if data.get("settingsVersion", conf["version"]) != conf["version"]:
                    raise Conflict("模型设置已更新，请核对接口后重新开始。")
                # Older direct callers omitted count to request exactly one chapter.
                batch = data.get("count", conf["count"] if conf["version"] else 1)
                length = data.get("length", conf["length"])
                if (
                    type(batch) != int
                    or not 1 <= batch <= 10
                    or type(length) != int
                    or not 800 <= length <= 6000
                ):
                    raise WorkshopError("每批 1 至 10 章，每章 800 至 6000 字。")
                model = field(data, "model", 200) or conf["model"]
                key = field(data, "key", 2048)
                call = (
                    self.preferences.client(conf, model, key)
                    if self.provider is Model
                    else self.provider(model, key)
                )
                job = uuid.uuid4().hex
                c.execute(
                    "UPDATE books SET job=?,phase='正在准备',progress=0,revision=revision+1,error='' WHERE id=?",
                    (job, book),
                )
            else:
                raise WorkshopError("未知操作。")
        if op == "run":
            threading.Thread(
                target=self.run, args=(book, job, call, batch, length, conf), daemon=True
            ).start()

    def recent(self, c, book, head):
        events, tail = [], ""
        overrides = style.bodies(c, book)
        reviews = []
        row = self.version(c, book, head)
        number = row["number"] + 1
        while row and len(events) < 8:
            if row["kind"] == "章节":
                ch = json.loads(row["data"])
                events.append(ch["event"])
                if len(reviews) < 4:
                    reviews.append(
                        {
                            "文风": ch["trace"].get("文风审稿", ""),
                            "试读": ch["bible"]["reader"],
                            "片段": style.excerpt(overrides.get(row["id"], (None, ch["text"]))[1], 180),
                        }
                    )
                if not tail:
                    tail = overrides.get(row["id"], (None, ch["text"]))[1][-1500:]
            row = self.version(c, book, row["parent"]) if row["parent"] else None
        return {"events": events[::-1], "tail": tail, "number": number, "reviews": reviews[::-1]}

    def run(self, book, job, call, batch, length, conf):
        def progress(role, fraction=0.0):
            with self.db(True) as c:
                phase = f"{step + 1}/{batch} · {role}"
                percent = int(round((step + max(0.0, min(1.0, fraction))) / batch * 100))
                if not c.execute(
                    "UPDATE books SET phase=?,progress=? WHERE id=? AND job=?",
                    (phase, min(99, percent), book, job),
                ).rowcount:
                    raise Stopped()

        message = ""
        try:
            for step in range(batch):
                with self.db() as c:
                    c.execute("BEGIN")
                    r = self.book(c, book)
                    if r["job"] != job:
                        return
                    state = json.loads(self.version(c, book, r["head"])["data"])
                    recent = self.recent(c, book, r["head"])
                    recent["archive"] = archive.context(c, book, r["head"], state.get("bible"))
                    learning = (
                        style.snapshot(c, book, json.loads(r["meta"])["genre"])
                        if conf["autoStyle"]
                        else None
                    )
                kind, patch = chapter_run(
                    call,
                    json.loads(r["meta"]),
                    state,
                    recent,
                    progress,
                    length,
                    conf["revisions"],
                    conf["guide"],
                    learning,
                )
                with self.db(True) as c:
                    current = self.book(c, book)
                    if current["job"] != job or current["head"] != r["head"]:
                        return
                    self.append(c, book, kind, patch)
                    stopped = kind != "章节" or bool(patch.get("decision"))
                    c.execute(
                        "UPDATE books SET progress=? WHERE id=?",
                        (100 if stopped else int(round((step + 1) * 100 / batch)), book),
                    )
                    if learning is not None:
                        style.save_analysis(c, book, self.book(c, book)["head"], learning)
                if kind != "章节" or patch.get("decision"):
                    break
        except Stopped:
            return
        except WorkshopError as exc:
            message = str(exc)
        except Exception:
            message = "写作中断，已保留有效版本。请检查模型配置后重试。"
        finally:
            with self.db(True) as c:
                c.execute(
                    "UPDATE books SET job=NULL,phase='',error=? WHERE id=? AND job=?",
                    (message, book, job),
                )


def serial_api(library):
    bp = Blueprint("serials", __name__, url_prefix="/api/serials")

    @bp.before_request
    def local_only():
        origin = request.headers.get("Origin")
        if request.remote_addr not in ("127.0.0.1", "::1", None) or (
            origin and urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1")
        ):
            return jsonify(error="连载工坊仅供本机使用。"), 403

    @bp.errorhandler(WorkshopError)
    def invalid(exc):
        return jsonify(error=str(exc)), 409 if isinstance(exc, Conflict) else 400

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise WorkshopError("需要 JSON 对象。")
        return data

    @bp.route("/settings", methods=["GET", "POST"])
    def preferences():
        prefs = library.preferences
        with library.db(request.method == "POST") as c:
            if request.method == "POST":
                return jsonify(prefs.save(c, body()))
            return jsonify(prefs.public(prefs.read(c)))

    @bp.route("/settings/test", methods=["POST"])
    @bp.route("/settings/models", methods=["POST"])
    def test_provider():
        prefs = library.preferences
        with library.db() as c:
            conf, key = prefs.candidate(prefs.read(c), body())
            call = prefs.client(conf, key=key)
        if request.path.endswith("/models"):
            return jsonify(models=call.models())
        call("连接测试", "请只回复 OK。", "OK")
        return jsonify(ok=True)

    @bp.route("", methods=["GET", "POST"])
    def catalog():
        if request.method == "POST":
            return jsonify(id=library.create(body())), 201
        with library.db() as c:
            books = [
                dict(id=r["id"], title=json.loads(r["meta"])["title"])
                for r in c.execute("SELECT id,meta FROM books ORDER BY rowid")
            ]
            conf = library.preferences.public(library.preferences.read(c))
        return jsonify(
            books=books,
            preferences=conf,
            model=conf["model"],
            configured=conf["configured"],
            provider=urlsplit(conf["endpoint"]).hostname,
        )

    @bp.route("/<book>", methods=["GET", "POST"])
    def detail(book):
        if request.method == "POST":
            library.act(book, body())
        return jsonify(library.detail(book))

    @bp.route("/<book>/archive")
    def story_archive(book):
        with library.db() as c:
            c.execute("BEGIN")
            return jsonify(archive.view(library, c, book, request.args.get("at")))

    @bp.route("/<book>/status")
    def status(book):
        with library.db() as c:
            r = library.book(c, book)
            return jsonify(
                running=bool(r["job"]),
                phase=r["phase"],
                progress=r["progress"] or 0,
                revision=r["revision"],
            )

    @bp.route("/<book>/versions/<int:vid>")
    def version(book, vid):
        with library.db() as c:
            data = json.loads(library.version(c, book, vid)["data"])
            if "text" in data:
                data["source"], data["text"] = style.bodies(c, book).get(vid, (vid, data["text"]))
                if data["source"] != vid:
                    data["origin"] += " · 已修文"
            return jsonify(data)

    @bp.route("/<book>/rewrite", methods=["POST"])
    def rewrite(book):
        data = body()
        with library.db() as c:
            c.execute("BEGIN")
            info = library.book(c, book)
            conf = library.preferences.read(c)
            if (
                info["job"]
                or info["revision"] != data.get("revision")
                or data.get("settingsVersion") != conf["version"]
            ):
                raise Conflict("写作进行中或设置、版本已变化，请刷新后再试。")
            idx = data["paragraph"]
            end = data.get("paragraphEnd")
            anchor, ch, text, original = style.selection(c, book, data.get("chapter"), idx, end)
            if data.get("source") != anchor:
                raise Conflict("正文已变化，请刷新后再试。")
            state = json.loads(library.version(c, book, info["head"])["data"])
            last = idx if end is None or idx == -1 else end
            parts = style.paragraphs(text)
            before = "\n".join(parts[:idx])[-800:] if idx >= 0 else ""
            after = "\n".join(parts[last + 1 :])[:800] if idx >= 0 else ""
            materials = {
                "原文": original,
                "前文": before,
                "后文": after,
                "本次要求": field(data, "note", 1200),
                "本书要求": state["guide"],
                "本书文风": ch["bible"]["voice"],
                "通用要求": conf["guide"],
            }
            if idx >= 0 and last > idx:
                materials["段落范围"] = f"第 {idx + 1} 至 {last + 1} 段，共 {last - idx + 1} 段；改写后保留对应的段落分隔。"
            if conf["autoStyle"]:
                learning = style.snapshot(c, book, json.loads(info["meta"])["genre"])
                actors = [n for n in ch["bible"]["cast"] if n in before + original + after]
                materials["文风经验"] = style.briefing(learning, original, actors)
            key = field(data, "key", 2048)
            call = (
                library.preferences.client(conf, key=key)
                if library.provider is Model
                else library.provider(conf["model"], key)
            )
        role, instruction = ROLES["rewrite"]
        result = call(role, instruction, materials)
        if not result.strip() or len(result) > 20000:
            raise WorkshopError("没有取得可用的改稿，请换一条要求重试。")
        return jsonify(text=result)

    @bp.route("/<book>/export")
    def export(book):
        with library.db() as c:
            info = library.book(c, book)
            parts = []
            overrides = style.bodies(c, book)
            vid = info["head"]
            while vid:
                row = library.version(c, book, vid)
                if row["kind"] == "章节":
                    ch = json.loads(row["data"])
                    text = overrides.get(vid, (vid, ch["text"]))[1]
                    parts.append(f"第{row['number']}章　{ch['title']}\n\n{text}")
                vid = row["parent"]
        return Response(
            "《" + json.loads(info["meta"])["title"] + "》\n\n" + "\n\n".join(reversed(parts)),
            mimetype="text/plain",
            headers={"Content-Disposition": 'attachment; filename="manuscript.txt"'},
        )

    return bp
