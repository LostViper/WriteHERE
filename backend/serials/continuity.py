"""Validated changes attached to a chapter. Replay only the selected ancestry."""


def required(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit


def evidence(item, text, label):
    if not isinstance(item, dict) or not required(item.get("detail"), 400):
        raise ValueError(f"{label}须说明实际发生的变化")
    quote = item.get("quote")
    if not required(quote, 160) or len(quote.strip()) < 2 or quote.strip() not in text:
        raise ValueError(f"{label}须逐字引用本章正文 2 至 160 字")
    return {"detail": item["detail"].strip(), "quote": quote.strip()}


def milestone(card):
    # Legacy outlines may only have a title and an outline sentence.
    return card["finish"] or card["goal"] or card["name"]


def volume_end(check, card, text):
    if check.get("volumeEnd") is None:
        return None
    return {"target": milestone(card), **evidence(check["volumeEnd"], text, "卷末验收")}


def thread_changes(check, active, closed, text):
    """Apply explicit events only. A partial legacy list cannot remove or revive anything."""
    pending = dict.fromkeys(active)
    seen = set()
    events = []
    changes = check.get("threadChanges", [])
    if not isinstance(changes, list):
        raise ValueError("伏笔变化 threadChanges 须为数组")
    for item in changes:
        if not isinstance(item, dict) or not required(item.get("name"), 400):
            raise ValueError("伏笔须使用唯一原名")
        name, action = item["name"].strip(), item.get("action")
        if name in seen or action not in ("plant", "advance", "resolve", "abandon"):
            raise ValueError("伏笔动作无效或同一条重复操作")
        if action == "plant":
            if name in pending or name in closed:
                raise ValueError("不能重复埋设同名伏笔")
            pending[name] = None
        elif name not in pending:
            raise ValueError("只能推进或结束已有的未解伏笔，请沿用原名")
        elif action in ("resolve", "abandon"):
            del pending[name]
        seen.add(name)
        events.append(dict(name=name, action=action, **evidence(item, text, "伏笔变化")))

    legacy = check.get("threads")
    if isinstance(legacy, list):
        for name in legacy:
            if not required(name, 400):
                continue
            name = name.strip()
            if name not in pending and name not in closed and name not in seen:
                pending[name] = None
                events.append(dict(name=name, action="plant"))
    return list(pending), events


def thread_records(path, active):
    """Names are stable keys within a branch. Old removals give no evidence of resolution."""
    records = {}

    def record(name):
        return records.setdefault(name, {"name": name, "history": [], "status": "plant"})

    for page in path:
        events = page.get("threadChanges")
        if events is None:
            events = [dict(name=s, action="plant") for s in page["threads"]["added"]]
            events.extend(dict(name=s, action="archived") for s in page["threads"]["removed"])
        for event in events:
            row = record(event["name"])
            row["status"] = event["action"]
            row["history"].append(dict(**event, chapter=page["number"], version=page["id"]))
    for name in active:
        record(name)
    return list(records.values())


def valid_proof(page, overrides):
    edit = overrides.get(page["id"])
    return not edit or page["volumeEnd"]["quote"] in edit[1]


def planning_memory(path, bible, overrides):
    records = thread_records(path, bible["threads"])
    current = bible["volume"]
    count = 0
    proof = None
    for page in path:
        if page["volume"] != current:
            continue
        count += 1
        end = page.get("volumeEnd")
        if not end:
            continue
        if not valid_proof(page, overrides):
            continue
        proof = dict(**end, chapter=page["number"])
    return {
        "volumeCount": count,
        "volumeEnd": proof,
        "threadProgress": {
            r["name"]: r["history"][-1]["detail"] for r in records if r["status"] == "advance"
        },
        "closedThreads": {r["name"] for r in records if r["status"] in ("resolve", "abandon", "archived")},
    }
