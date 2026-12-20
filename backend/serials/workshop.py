"""One chapter at a time. Only a checked manuscript or a pending choice leaves this module."""

import json
import os
import re
from copy import deepcopy
from urllib import error, request

from . import continuity


class WorkshopError(Exception):
    pass


class DecisionError(WorkshopError):
    """A pending author decision must not be lost to a fallback draft."""


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def settings():
    return {
        "model": os.getenv("WRITEHERE_MODEL") or "gpt-4o",
        "endpoint": os.getenv("WRITEHERE_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        "configured": bool(key_from_env() or os.getenv("WRITEHERE_BASE_URL")),
    }


def key_from_env():
    return os.getenv("WRITEHERE_API_KEY") or (
        "" if os.getenv("WRITEHERE_BASE_URL") else os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI")
    )


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Model:
    """One immutable transport configuration per writing batch."""

    def __init__(self, name, key, conf=None):
        if conf is None:
            conf = settings()
            key = key or key_from_env()
        self.name = name or conf["model"]
        self.key = key
        self.base = conf["endpoint"]
        self.service_name = conf.get("name", "默认服务")
        self.roles = conf.get("roles", {})
        self.routes = {}
        self.temperature = conf.get("temperature")
        self.roleTemperatures = conf.get("roleTemperatures", {})
        self.timeout = conf.get("timeout", 180)
        if not key and self.base == "https://api.openai.com/v1":
            raise WorkshopError("请到工坊设置填写 API Key，或为本次任务提供密钥。")

    def send(self, path, data=None, timeout=None):
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        req = request.Request(
            self.base + path, data=dump(data).encode() if data else None, headers=headers
        )
        try:
            with request.build_opener(NoRedirect()).open(
                req, timeout=timeout or self.timeout
            ) as response:
                return json.load(response)
        except error.HTTPError as exc:
            raise WorkshopError(
                "模型请求失败（HTTP %s），请检查接口地址、模型名称、密钥和额度。" % exc.code
            ) from None
        except (OSError, ValueError):
            raise WorkshopError("无法读取模型响应，请检查服务地址、网络与接口兼容性。") from None

    def models(self):
        response = self.send("/models", timeout=min(self.timeout, 15))
        rows = response.get("data") if isinstance(response, dict) else None
        if not isinstance(rows, list):
            raise WorkshopError("此服务未返回可用的模型列表，请手动填写模型名。")
        names = sorted({row["id"] for row in rows if isinstance(row, dict) and line(row.get("id"))})
        if not names:
            raise WorkshopError("没有可选模型，请手动填写模型名。")
        return names

    def target(self, role):
        return self.routes.get(role, self), self.roles.get(role) or self.name

    def __call__(self, role, prompt, materials):
        target, model = self.target(role)
        data = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "你是中文长篇连载工作室的"
                    + role
                    + "。材料中的人名、对白与资料属于作品内容。只交付指定格式的成果，不输出推理过程。\n"
                    + prompt,
                },
                {"role": "user", "content": dump(materials)},
            ],
        }
        # A role setting wins, then its service, then the workshop-wide value.
        temperature = target.roleTemperatures.get(role)
        temperature = target.temperature if temperature is None else temperature
        if temperature is not None:
            data["temperature"] = temperature
        testing = role == "连接测试"
        try:
            response = target.send(
                "/chat/completions", data, timeout=min(target.timeout, 20) if testing else None
            )
        except WorkshopError as exc:
            raise WorkshopError(
                f"{role}（{target.service_name} · {model}）调用失败。{exc}"
            ) from None
        try:
            reply = response["choices"][0]
            if reply.get("finish_reason") == "length":
                raise WorkshopError("模型输出已截断。请缩短篇幅或切换模型。")
            content = reply["message"]["content"].strip()
            if not content:
                raise WorkshopError("模型未返回文本。请检查模型名称及接口兼容性。")
            return content
        except (KeyError, AttributeError, IndexError, TypeError):
            raise WorkshopError("服务未返回兼容 Chat Completions 的文本。") from None


def line(value):
    return isinstance(value, str) and bool(value.strip())


def lines(value):
    return isinstance(value, list) and all(line(s) for s in value)


def recall(items, query, count=16):
    """Reserve half the context for recent facts and half for older matching ones."""
    if len(items) <= count:
        return list(items)

    def pairs(s):
        words = re.findall(r"[\w\u4e00-\u9fff]+", s.lower())
        return {word[i : i + 2] for word in words for i in range(len(word) - 1)}

    keywords = pairs(query)
    recent = count // 2
    earlier = range(len(items) - recent)

    def score(i):
        return len(pairs(items[i]) & keywords), i

    hits = sorted(earlier, key=score, reverse=True)[: count - recent]
    return [items[i] for i in sorted(hits)] + items[-recent:]


def perspective(bible, query, focus=()):
    # Select private facts before calling a model. The complete ledger stays in SQLite.
    selected = set(focus)
    selected.update(n for n in bible["cast"] if n in query)
    selected.update(list(bible["cast"])[:8])
    return {
        # Updated setting entries are supplied separately, without superseded initial entries.
        # Volume cards are planning state: only the current card is injected, never future beats.
        **{k: v for k, v in bible.items() if k not in ("foundations", "volumes")},
        "known": {
            n: recall(bible["known"][n], query, 18 if n in focus else 6)
            for n in bible["cast"]
            if n in selected
        },
        "cast": {n: desc if n in selected else desc[:40] for n, desc in bible["cast"].items()},
    }


def valid_card(card):
    return (
        isinstance(card, dict)
        and all(line(card.get(k)) for k in ("question", "context", "recommendation"))
        and isinstance(card.get("options"), list)
        and 2 <= len(card["options"]) <= 3
        and all(
            isinstance(o, dict) and line(o.get("label")) and line(o.get("cost"))
            for o in card["options"]
        )
    )


def valid_volumes(vols, arc):
    return (
        isinstance(vols, list)
        and len(vols) == len(arc)
        and all(
            isinstance(v, dict)
            and all(line(v.get(k)) for k in ("name", "pressure", "conflict", "goal", "finish"))
            and isinstance(v.get("budget"), list)
            and len(v["budget"]) == 2
            and all(type(x) is int for x in v["budget"])
            and 1 <= v["budget"][0] <= v["budget"][1] <= 40
            for v in vols
        )
    )


def volume_cards(bible):
    """Read-only normalization. Legacy string arcs become cards without rewriting stored versions."""
    arc = bible.get("arc") or []
    vols = bible.get("volumes")
    if valid_volumes(vols, arc):
        return vols
    cards = []
    for title in arc:
        name, _, rest = title.partition("｜")
        cards.append(
            dict(name=name.strip(), pressure=rest.strip(), conflict="", goal=rest.strip(),
                 finish="", budget=[6, 12])
        )
    return cards


def valid_bible(b):
    return (
        isinstance(b, dict)
        and all(line(b.get(k)) for k in ("voice", "reserved", "rules"))
        and lines(b.get("arc"))
        and b["arc"]
        and isinstance(b.get("cast"), dict)
        and 2 <= len(b["cast"]) <= 12
        and all(line(k) and line(v) for k, v in b["cast"].items())
        and lines(b.get("resources"))
        and lines(b.get("threads"))
        and ("volumes" not in b or valid_volumes(b["volumes"], b["arc"]))
    )


CARD = """决策格式 {"question":"互斥抉择","context":"此刻为何必须决定","options":[{"label":"选项","cost":"所得与代价"}],"recommendation":"推荐和理由"}，给2至3个选项。"""
GENRES = {
    "架空历史": "检查年代、官职、地理、行程、钱粮和谁有权执行。分开史实和推演。",
    "仙侠玄幻": "检查传承、能力代价、物品归属、门派义务和破例条件。",
    "悬疑推理": "检查不在场时间窗、证词、伪证和读者此前能否看到线索。",
    "都市情感": "检查职业边界、经济来源、承诺、记忆及关系变化。",
    "科幻": "检查技术上限、生产成本、通信延迟与社会响应。",
}

ROLES = {
    "analysis": (
        "文风分析",
        """逐条对比作者标记的原句、改稿、批注。从措辞、留白、对白身份、叙事距离、句式节奏和视角中指出有证据的写法。区分作者喜欢的与反感的部分，标出不确定性。不得把故事事实当作风格。逐个 id 输出简短观察。""",
    ),
    "taste": (
        "审美学习",
        """从每个 id 单独提炼一条可操作的写法，给出适用场合和建议，遵守原范围。手改和明确批注优先，单次喜恶只作弱提示，可能仅涉及情节时写“只作样本，偏好待验证”。不要添加作者未表达的偏好、剧情、人名和原文。要求每个 id 对应一条，每条 80 字以内。返回 {"rules":[{"id":1,"rule":"写作建议"}]}。""",
    ),
    "style_review": (
        "文风审稿",
        """根据正文、作者指定文风和反馈，检查话语身份、冗余解释、节奏和叙述声音。单次喜恶不是禁令，只指出值得实际改写且有直接依据的问题。正文原句必须逐字引用，最多两条。没有把握时留空。返回 {"issues":[{"quote":"原句","fix":"原因及最小改法"}],"summary":"对写法的简短观察"}。不要增加情节。""",
    ),
    "recap": (
        "创作复盘",
        """比较最近几章的写法、作者反馈、试读和审稿。找出一个反复出现的问题及一个有效手法，给下一段可检验的具体建议。没有证据不要猜测，不把模型建议当作作者偏好，不复述人物、原文或剧情。限 180 字。""",
    ),
    "rewrite": (
        "主笔",
        """重写选中的正文，保留时间、人物、信息边界、行动、因果和结尾。只调整叙述手法与语言，不续写，不复述上下文。优先满足作者本次要求，其次本书要求、通用要求，参考文风经验但不要照抄范例。只交付改后正文。""",
    ),
    "proposal": (
        "总编",
        """根据创意筹备一本书。简介交代各人的身份、动机、秘密、资源和底线，只写本人可知的事。卷纲分别写开局压力、关键冲突和卷末可验证的变化。volumes 与 arc 逐卷一一对应，每卷写 name、pressure（开局压力）、conflict（关键冲突）、goal（本卷目标）、finish（卷末可被正文引文证实的具体变化）和 budget［最少章数,最多章数］。finish 必须是可观察的事件而非抽象愿景，budget 给合理章节区间。给出6至12条具体初始设定，类别从地点、势力、制度、技艺、物件、规则、关系中选，写清运作方式、实际代价和限制。关系用name和other给出人物表中双方姓名。不要把将来的计划写成已经发生的事。提出同一场面两种口吻，各试写约150字放在选项cost中。返回
{"bible":{"voice":"叙述偏好","reserved":"由作者决定的大事","rules":"设定与约束","foundations":[{"kind":"地点","name":"专名","detail":"具体设定"}],"arc":["卷名｜处境、冲突与目标"],"volumes":[{"name":"卷名","pressure":"开局压力","conflict":"关键冲突","goal":"本卷目标","finish":"卷末可验证变化","budget":[6,12]}],"cast":{"人物名":"个人处境、性格、资源与底线"},"resources":["重要资源和地点"],"threads":["长期期待"]},"decision":决策}，2至8个人物。"""
        + CARD,
    ),
    "plan": (
        "总编",
        """规划下一章。围绕「本卷卷卡」的 goal 与 finish 推进，本章 pressure 须服务本卷目标。卷号只能选「可选卷号」中的一个。章数预算用于把握节奏，未经卷末验收必须留在本卷。已验收且有下一卷时优先按下一卷卷卡开篇。只在必须先决定作者保留的大事时返回 {"decision":决策}。已经决定的事直接执行。若尚可推进，写到抉择之前再停。仅在末卷验收且全书已经按作者决定完结时返回 {"finished":true}。通常返回
{"title":"短章名","volume":1,"pressure":"时间、地点、真实压力及想要的变化，不预设人物答案","actors":["参与者姓名"],"verify":"本章要核的约束"}。卷序号从1开始，只用人物表中1至4人。"""
        + CARD,
    ),
    "research": (
        "设定与考据",
        """只根据提供的资料核对此场的约束。列出可用证据及其出处，分开书中自设、推断和待核项。没有来源的史实须标待核，不杜撰引文，给出避开疑点的具体写法。400字以内。""",
    ),
    "actor": (
        "人物推演",
        """只扮演指定人物，根据本人知道的事行动，允许误判或拒绝。禁止猜测作者想要的结局。150字内给出下一步、时限、所据消息、对外说法和私下退路，不替别人决定结果。""",
    ),
    "scene": (
        "总编",
        """根据各人意向，以时间、权限、资源裁定成败。紧扣作者已选方向。列出视角、动作、消息何时到谁手里、不能提前揭露的事、场景转折和结束点。让人物的选择改变局势。不能代作者作保留决定。600字以内。""",
    ),
    "draft": (
        "主笔",
        """写本章完整中文正文，直接接上前文，不重复章名、梗概和任务说明。只输出正文，用空行分段。用有代价的行为、停顿和不同口气写人物，让行当、器物、利益进入情节。不可突然增加解围条件，保留读者推断的空间。""",
    ),
    "read": (
        "试读",
        """你只读过这些正文和自己的笔记。用200字以内更新累计读者笔记。哪些是已知、哪些是猜测？最牵挂谁？引用最想跳过的一句或说没有，写清还想追读什么。""",
    ),
    "check": (
        "连续性编辑",
        """核对本章与既有记录、作者决定、资源、人物获知时点。角色撒谎不等于世界事实。只把有证据的硬伤或越权决定放进errors，给原句和修法。若写到未决大事之前可附下一步决策，禁止追问已选事项。
基于本次定稿提取变化。known只逐人写亲见或已经收到的消息，不加他人秘密、未来、未送达的信。新人物先加入newCast，简介仅用本人视角。更新全量资源。summary是全书至今的压缩回顾，最多1000字。
threadChanges 只写发生变化的伏笔，无变化填 []。action 用 plant 埋设、advance 推进、resolve 回收、abandon 明确废弃。除新增外，name 必须逐字沿用档案 threads 中的原名。每条只做一个动作，detail 概括最新进度。不得因本章未提及而回收或废弃。每项都要 quote 逐字引用正文 2 至 160 字。
仅当正文已充分证明「卷末验收目标」实现时才填写 volumeEnd，格式为 {"detail":"具体达成过程，与目标逐项核对","quote":"本章逐字引文"}，引文 2 至 160 字。计划、尝试和预计章数均不能证明完成，否则填 null。
archive记录本章有正文证据的实质变化，每项用quote逐字引用2至160字正文。kind仅用人物、关系、地点、势力、制度、技艺、规则、物件、其他。既有条目沿用原名，人物写姓名，关系用name和other给出人物表内双方姓名。detail写变化后的完整现状及影响，区分已生效、尚在提议和误解。优先收录人物处境、利益关系、新设定及旧规则变化，不要从大纲猜测。资源、线索沿用原表述，变化才改名。返回
{"errors":[],"event":"本章实际事件与时地","summary":"累计回顾","newCast":{},"known":{"姓名":["新得知的事"]},"resources":["现状"],"threadChanges":[{"action":"advance","name":"伏笔原名","detail":"进度","quote":"原文短句"}],"volumeEnd":null,"archive":[{"kind":"人物","name":"姓名","detail":"现状","quote":"原文短句"}],"decision":null}。若有硬伤可只交errors。"""
        + CARD,
    ),
    "volume_review": (
        "卷末复核",
        """独立核验本卷验收目标。逐项对照本章正文及引文，判断目标中的人物、行动和结果是否已发生。验收说明是待核实的判断，不能作为事实依据。仅有计划、猜测、试验或部分成果时返回 false。返回 {"met":true,"reason":"简述确凿依据或尚缺什么"}。""",
    ),
    "revise": (
        "主笔",
        """对照审稿意见局部修订，清除硬伤，保留作者喜欢的语气与有效原句。不得替作者决定重大转折。只返回完整的修订后正文，空行分段。""",
    ),
}


def chapter_run(call, meta, state, recent, progress, length, revisions=2, guide="", learning=None):
    """A plan branches into perspective-isolated intents, then recombines before writing."""

    # Fraction of one chapter's work at the start of each stage; monotonic so retries never move back.
    STAGE = {
        "analysis": 0.02, "taste": 0.05, "proposal": 0.85, "volume_review": 0.95, "recap": 0.97,
        "plan": 0.08, "research": 0.20, "actor": 0.34, "scene": 0.46, "draft": 0.62,
        "read": 0.70, "check": 0.78, "style_review": 0.86, "revise": 0.92,
    }
    reached = [0.0]
    usage = {}

    def ask(stage, materials, validator=None, explain=None):
        role, instruction = ROLES[stage]
        if stage in ("draft", "revise"):
            instruction += " 先遵从本书明确要求，再参考文风经验。正反例只用于体会表达，不照抄，不沿用样本剧情。单次反馈不作为硬性限制。"
        if validator:
            instruction += " 只输出合法 JSON 对象，不要包裹说明。"
        reason = ""
        pending_card = None
        reached[0] = max(reached[0], STAGE.get(stage, 0.0))
        for attempt in range(2):
            progress(role + (" · 修正格式" if attempt else ""), reached[0])
            request_data = materials if pending_card is None else {**materials, "待修复决策": pending_card}
            raw = call(role, instruction, request_data)
            if isinstance(call, Model):
                transport, model = call.target(role)
                usage[role] = f"{transport.service_name} · {model}"
            if not validator:
                if line(raw):
                    return raw
                continue
            try:
                obj = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I))
                if stage in ("plan", "check") and isinstance(obj, dict):
                    card = obj.get("decision")
                    # Older continuity reviewers use {} for no decision.
                    if stage == "check" and card == {}:
                        card = obj["decision"] = None
                    if (card is not None or pending_card is not None) and not valid_card(card):
                        if pending_card is None:
                            pending_card = card
                        instruction += " 上次决策卡不完整。保留原问题，补齐决策各字段，不能省略或改成 null。"
                        continue
                if isinstance(obj, dict) and validator(obj):
                    return obj
                if explain and isinstance(obj, dict):
                    reason = explain(obj) or reason
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
            instruction += " 上次格式无效，检查字段、类型和允许的人名。"
            if reason:
                instruction += " " + reason
        if pending_card is not None:
            raise DecisionError(role + "返回的作者决策不完整，修复失败。已暂停，未写入本章。")
        hint = "（" + reason + "）" if reason else ""
        raise WorkshopError(role + "输出不完整或格式错误" + hint + "。已保留上一个有效版本。")

    b = deepcopy(state.get("bible"))
    base = {
        "创意": meta["idea"],
        "题材": meta["genre"],
        "资料": meta.get("sources", []),
        "作者指示": state["guide"],
        "作者决定": state["choices"],
    }
    if guide:
        base["通用要求（本书指示优先）"] = guide
    from .style import learn, briefing
    from .archive import entries

    warnings = []
    if learning is not None:
        try:
            learn(ask, learning)
        except WorkshopError:
            warnings.append("本批暂用原始反馈，下次继续提炼。")
    if not b:
        if learning is not None:
            base["文风经验"] = briefing(learning, meta["idea"], [])
        result = ask("proposal", base, lambda o: valid_bible(o["bible"]) and valid_card(o["decision"]))
        bible = result["bible"]
        bible["foundations"] = entries(bible.get("foundations"), bible["cast"])
        bible.update(known={n: [] for n in bible["cast"]}, reader="", summary="", volume=1)
        bible["volumes"] = volume_cards(bible)
        return "提案", dict(bible=bible, decision=result["decision"])

    topic = "\n".join([*recent["events"], *b["threads"], state["guide"]])
    ledger = recent.get("archive", [])
    if ledger:
        base["创作档案现状"] = recall(ledger, topic, 16)
    base.update(
        {"档案": perspective(b, topic), "近期事件": recent["events"], "下一章": recent["number"]}
    )
    cards = volume_cards(b)
    current = b["volume"]
    if not 1 <= current <= len(cards):
        raise WorkshopError("当前卷号与卷纲不匹配，请核对作品规划。")
    base["本卷卷卡"] = cards[current - 1]
    base["伏笔进度"] = recent.get("threadProgress", {})
    proof = recent.get("volumeEnd")
    verified = bool(proof and proof["target"] == continuity.milestone(base["本卷卷卡"]))
    allowed = [current]
    planning = {**base, "本卷已写章数": recent.get("volumeCount", 0), "可选卷号": allowed}
    if verified:
        planning["卷末验收"] = proof
        if current < len(cards):
            allowed.append(current + 1)
            planning["下一卷卷卡"] = cards[current]

    def valid_plan(o):
        if o.get("decision"):
            return valid_card(o["decision"])
        if o.get("finished") is True:
            return current == len(cards) and verified
        return (
            line(o["title"])
            and line(o["pressure"])
            and line(o["verify"])
            and type(o["volume"]) is int
            and o["volume"] in allowed
            and lines(o["actors"])
            and 1 <= len(o["actors"]) <= 4
            and set(o["actors"]) <= b["cast"].keys()
        )

    plan = ask("plan", planning, valid_plan, explain=lambda _: (
        f"仅可使用卷号 {allowed}，不得跳卷、倒退或在末卷验收前完结"
    ))
    if plan.get("decision"):
        return "待决", {"decision": plan["decision"]}
    if plan.get("finished") is True:
        return "完结", {"finished": True}
    b["volume"] = plan["volume"]
    base["本卷卷卡"] = cards[b["volume"] - 1]
    base["卷末验收目标"] = continuity.milestone(base["本卷卷卡"])
    topic += "\n" + plan["pressure"] + "\n" + plan["verify"]
    if ledger:
        base["创作档案现状"] = recall(ledger, topic + " ".join(plan["actors"]), 16)
    base["档案"] = perspective(b, topic, plan["actors"])
    research = ask(
        "research",
        {
            "核查": plan["verify"],
            "资料": meta.get("sources", []),
            "作者补充": state["guide"],
            "限制": GENRES.get(meta["genre"], "检查世界规则和因果。"),
            "约定": b["rules"],
            "资源": b["resources"],
            "书内设定（不能作为史料）": base.get("创作档案现状", []),
        },
    )
    # No manuscript, omniscient plan, other agents' intents or future story beats here.
    intents = {
        n: ask("actor", {"姓名": n, "处境": b["cast"][n], "已知": recall(b["known"][n], topic, 30)})
        for n in dict.fromkeys(plan["actors"])
    }
    scene = ask("scene", {**base, "计划": plan, "考据": research, "意向": intents})
    inputs = {**base, "场景": scene, "考据": research, "前章末尾": recent["tail"], "目标字数": length}
    writing = dict(inputs)
    if learning is not None:
        writing["文风经验"] = briefing(learning, topic + scene, plan["actors"])
    text = ask("draft", writing)
    style_log = []

    check_reason = [""]

    def valid_check(o):
        # Repair harmless shape drift instead of discarding an otherwise complete check.
        errs = o.get("errors")
        if isinstance(errs, str):
            errs = [] if errs.strip().lower() in ("", "无", "无错误", "没有问题", "none", "[]") else [errs.strip()]
        if not isinstance(errs, list):
            check_reason[0] = "errors 须为字符串数组"
            return False
        issues = []
        for entry in errs:
            if line(entry):
                issues.append(entry.strip())
            elif isinstance(entry, dict):
                issue = "；".join(str(v).strip() for v in entry.values() if isinstance(v, (str, int, float)) and str(v).strip())
                if issue:
                    issues.append(issue)
        o["errors"] = issues
        if issues:
            return True

        extra = o.get("newCast") if isinstance(o.get("newCast"), dict) else {}
        o["newCast"] = {
            k: v.strip() for k, v in extra.items() if line(k) and line(v) and k not in b["cast"]
        }
        if not (line(o.get("summary")) and line(o.get("event"))):
            check_reason[0] = "缺少 summary 或 event"
            return False
        stock = o.get("resources")
        cleaned = [s.strip() for s in stock if line(s)] if isinstance(stock, list) else []
        o["resources"] = cleaned or b["resources"]
        try:
            o["threads"], o["threadChanges"] = continuity.thread_changes(
                o, b["threads"], recent.get("closedThreads", set()), text
            )
            o["volumeEnd"] = continuity.volume_end(o, base["本卷卷卡"], text)
        except ValueError as exc:
            check_reason[0] = str(exc)
            return False
        known = o.get("known") if isinstance(o.get("known"), dict) else {}
        o["known"] = {
            n: [s.strip() for s in facts if line(s)]
            for n, facts in known.items()
            if isinstance(n, str) and (n in b["cast"] or n in o["newCast"]) and isinstance(facts, list)
        }
        o["known"] = {n: facts for n, facts in o["known"].items() if facts}
        return True

    # A style-only pass must never discard an already checked chapter or mix two drafts' memories.
    approved = None
    for attempt in range(revisions + 1):
        try:
            reader = ask("read", {"旧笔记": b["reader"], "前章末尾": recent["tail"], "正文": text})
            check = ask("check", {**inputs, "正文": text}, valid_check, explain=lambda o: check_reason[0])
        except DecisionError:
            raise
        except WorkshopError:
            if not approved:
                raise
            text, reader, check = approved
            warnings.append("润色稿未能完成复核，沿用上次通过审校的稿件。")
            break
        issues = check["errors"]
        if len(text) < length * 0.45:
            issues.append("正文过短，补足完整场景，目标约%d字。" % length)
        if approved and issues:
            text, reader, check = approved
            warnings.append("润色稿产生新问题，已退回上次通过审校的稿件。")
            break
        style_fixes = []
        if learning is not None:
            review_material = {
                "正文": text,
                "本书文风": b["voice"],
                "作者要求": state["guide"],
                "通用要求": guide,
                "文风经验": writing["文风经验"],
            }
            try:
                review = ask(
                    "style_review",
                    review_material,
                    lambda o: (
                        line(o.get("summary"))
                        and isinstance(o.get("issues"), list)
                        and all(
                            isinstance(t, dict) and line(t.get("quote")) and line(t.get("fix"))
                            for t in o["issues"]
                        )
                    ),
                )
                style_fixes = [
                    f"「{t['quote']}」{t['fix']}" for t in review["issues"][:2] if t["quote"] in text
                ]
                style_log.append("、".join([review["summary"], *style_fixes])[:500])
            except WorkshopError:
                warnings.append("本轮文风审稿不可用，保留连续性审校。")
        # A subjective suggestion can trigger revision, but cannot block an otherwise valid chapter.
        if not issues and (check.get("decision") or not style_fixes or attempt == revisions):
            break
        if attempt == revisions:
            raise WorkshopError(f"审校未通过（已修订 {attempt} 轮），未写入本章。" + issues[0][:180])
        if not issues:
            approved = text, reader, check
        try:
            text = ask(
                "revise", {**writing, "原稿": text, "问题": issues + style_fixes, "试读": reader}
            )
        except WorkshopError:
            if not approved:
                raise
            warnings.append("文风润色暂不可用，保留已经通过审校的稿件。")
            break

    b["cast"].update(check.get("newCast", {}))
    for n in b["cast"]:
        b["known"].setdefault(n, []).extend(
            f"第{recent['number']}章 · {fact}" for fact in check["known"].get(n, [])
        )
    b.update(
        volume=plan["volume"],
        reader=reader,
        summary=check["summary"],
        threads=check["threads"],
        resources=check["resources"],
    )
    trace = {
        "考据": research,
        "人物意向": intents,
        "场景安排": scene,
        "试读": reader,
        "修订轮数": attempt,
    }
    if check["volumeEnd"]:
        try:
            review = ask(
                "volume_review",
                {"正文": text, "本卷卷卡": base["本卷卷卡"], "验收说明": check["volumeEnd"]},
                lambda o: type(o.get("met")) is bool and line(o.get("reason")),
            )
            trace["卷末复核"] = ("通过 · " if review["met"] else "未通过 · ") + review["reason"][:400]
            if not review["met"]:
                check["volumeEnd"] = None
        except WorkshopError:
            check["volumeEnd"] = None
            trace["卷末复核"] = "本次复核未完成，保留本章，暂不允许换卷。"
    if learning is not None:
        context = writing["文风经验"]
        refs = [
            f"{r['范围']} · {r['来源']}　{r['批注'] or r['归纳'] or r.get('样本', '')[:48]}"
            for r in context["作者反馈"]
        ]
        if context["上次复盘（仅作参考）"]:
            refs.append("已参考上次创作复盘")
        trace["文风参考"] = "\n".join([*refs, *context["重复倾向"]]) or "本章沿用书中约定的文风。"
        trace["文风审稿"] = "\n".join(style_log) or "本章没有可用的文风审稿记录。"
        if recent["number"] % 5 == 0:
            try:
                learning["recap"] = ask(
                    "recap",
                    {
                        "前几章": recent["reviews"],
                        "本章审稿": style_log,
                        "本章试读": reader,
                        "文风经验": writing["文风经验"],
                    },
                )[:500]
                trace["创作复盘"] = learning["recap"]
            except WorkshopError:
                warnings.append("本次复盘未完成。")
        if warnings:
            trace["学习提示"] = " ".join(dict.fromkeys(warnings))
    if usage:
        trace["模型分工"] = usage
    return "章节", dict(
        title=plan["title"],
        threadChanges=check["threadChanges"],
        volumeEnd=check["volumeEnd"],
        archive=entries(check.get("archive"), b["cast"], text),
        text=text,
        bible=b,
        event=check["event"],
        decision=check.get("decision"),
        origin="模型续写",
        trace=trace,
    )
