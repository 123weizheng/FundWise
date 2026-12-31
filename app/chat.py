import json
import re
import sqlite3
import time
from contextlib import closing
from threading import Lock
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .conversation import smalltalk, social_intent
from .search import DB, Config, Query, search


class Session(BaseModel):
    session: UUID


class Turn(Session):
    request_id: UUID | None = None
    reset_city: bool = False
    city: str = Field(default="", pattern=r"^(?:[\u4e00-\u9fff]{2,12})?$")
    text: str = Field(min_length=1, max_length=300)
    mode: Literal["auto", "local", "web"] = "auto"

    @field_validator("text")
    @classmethod
    def nonblank(cls, text):
        if not text.strip():
            raise ValueError("请填写咨询问题")
        return text.strip()


CITIES = [
    "北京",
    "广州",
    "深圳",
    "上海",
    "成都",
    "武汉",
    "天津",
    "重庆",
    "南京",
    "西安",
    "长沙",
    "杭州",
    "苏州",
    "郑州",
    "青岛",
    "济南",
    "福州",
    "东莞",
    "厦门",
    "沈阳",
    "宁波",
    "合肥",
    "佛山",
    "昆明",
    "南宁",
    "石家庄",
    "大连",
    "珠海",
    "哈尔滨",
    "海口",
    "南昌",
    "太原",
]
CITY = "(" + "|".join(CITIES) + ")"
LOCKS = [Lock() for _ in range(64)]
SESSIONS = DB.with_name("chat.sqlite")
PROMPTS = {
    "retired": ("是否已经正式办理退休？", ["已退休", "还没退休"]),
    "pension": ("是否已经开始领取基本养老金？", ["已领取养老金", "还没领取养老金"]),
    "stopped": ("现在还在缴存住房公积金吗？", ["已停缴", "还在缴存"]),
    "sealed": ("公积金账户已经封存了吗？", ["已封存", "还没封存", "不清楚是否封存"]),
    "loan": (
        "是否还有未结清的广州市公积金贷款？",
        ["公积金贷款已结清", "公积金贷款未结清", "没有公积金贷款"],
    ),
}
RULES = {
    "北京": ["pension", "stopped", "sealed"],
    "广州": ["retired", "sealed", "loan"],
}
SIGNS = {
    "sealed": (
        "已(?:经)?封存|封存了|^封存$",
        "没.{0,2}封存|未封存|已启封|正常缴存|没封",
    ),
    "pension": (
        "已.{0,3}领.*养老金|开始领.*养老金|领了.*养老金|在领.*养老金|养老金.*已领",
        "未领.*养老金|没.{0,2}领.*养老金|养老金.*没领",
    ),
    "stopped": (
        "停缴|停止缴存|不再缴|已经不交|不再交|不交了|不缴了",
        "还在缴|还在交|正常缴存|没停缴",
    ),
    "retired": (
        "已.{0,2}退休|刚退休|退休了|办完退休",
        "未退休|未办理退休|没退休|快退休|即将退休|还没办理退休",
    ),
    "loan": (
        "公积金贷款.{0,4}(未结清|没还清|没还完|还没结清|未还清)|还有公积金贷款$",
        "没有公积金贷款|公积金贷款.{0,3}(已结清|已还清|还清了|结清了)",
    ),
}
INTENTS = [
    ("代办", "代办|代理|委托|帮.*办"),
    ("跨省", "跨省|异地办理"),
    ("时限", "多久|几天|时限|到账"),
    ("材料", "资料|材料|退休证|带什么|手续"),
    ("流程", "流程|渠道|线上|网上|柜台|怎么办理|怎么办$|在哪办"),
    ("结息", "结息|利息"),
    ("范围", "一次性|全部|余额|注销账户|取多少|提多少"),
    ("贷款", "贷款限制"),
]
NOTES = {
    "missing_key": "联网服务尚未配置，当前只能查询已收录资料。",
    "disabled": "联网检索已关闭。",
    "no_evidence": "未找到可核实的官方正文。",
    "ok": "联网候选尚未核验，请打开原文确认。",
    "not_requested": "",
}


def policy_cities():
    with closing(sqlite3.connect(DB)) as db:
        return [
            row[0]
            for row in db.execute("SELECT DISTINCT city FROM policy ORDER BY city")
        ]


def policies(area: str = ""):
    with closing(sqlite3.connect(DB)) as db:
        return [
            {
                "city": c,
                "title": t,
                "url": u,
                "published": p,
                "items": items.split(chr(31)),
            }
            for c, t, u, p, items in db.execute(
                "select city,title,url,published,group_concat(content,char(31)) from (select distinct city,title,url,published,content from policy where (?='' or city=?)) group by city,title,url,published order by city='全国' desc,city,published desc",
                (area, area),
            )
        ]


def city_for(text, selected):
    match = re.search(CITY + r"市?(?:的)?(?:单位)?(?:交|缴)", text) or re.search(
        r"(?:缴存地|交在|缴在|缴存于|缴存城市)[在是为： ]*" + CITY, text
    )
    if match:
        return match[1]
    names = re.findall(CITY, text)
    if len(set(names)) > 1:
        return ""
    if names and not re.search(r"(住在?|现居|搬到|人在|户籍在?)" + CITY, text):
        return names[0]
    return selected.removesuffix("市")


LABELS = {
    "pension": "基本养老金",
    "stopped": "缴存状态",
    "sealed": "账户封存",
    "loan": "本市公积金贷款",
    "retired": "退休状态",
    "frozen": "账户冻结",
}
CHOICES = {k: v[1][:2] for k, v in PROMPTS.items()}
CHOICES["loan"] = ["公积金贷款未结清", "公积金贷款已结清", "没有公积金贷款"]
CHOICES["frozen"] = ["账户已冻结", "账户已解冻"]


def confirmed(state):
    def label(key, value):
        if key == "loan" and not value:
            return state.get("loan_label", "无未结清公积金贷款")
        return CHOICES[key][0 if value else 1]

    return [
        {"label": LABELS[k], "value": label(k, v), "options": CHOICES[k]}
        for k, v in state.get("facts", {}).items()
        if k in LABELS and k in (*RULES.get(state.get("city"), []), "frozen")
    ]


def extract_changes(text, facts):
    # Only update explicitly supplied facts. Questions and uncertainty do not prove a condition.
    for clause in re.split("[，。；,;！!?？]|说错了|其实", text):
        if not clause:
            continue
        if re.search("商贷|商业贷款", clause):
            facts.pop("loan", None)
        if re.search("不清楚|不知道|不确定|记不清", clause):
            for word, key in [
                ("封存", "sealed"),
                ("退休", "retired"),
                ("缴存", "stopped"),
                ("贷款", "loan"),
                ("养老金", "pension"),
            ]:
                if word in clause:
                    facts.pop(key, None)
            continue
        if re.search("是否|封存了吗|退休了吗|结清了吗|是.*吗$", clause):
            continue
        for key, (yes, no) in SIGNS.items():
            if re.search(no, clause):
                facts[key] = False
            elif re.search(yes, clause):
                facts[key] = True
        if re.search("被冻结|已冻结|尚未解冻|没解冻", clause):
            facts["frozen"] = True
        if re.search("未冻结|没被冻结|已解冻|已经解冻|^解冻$", clause):
            facts.pop("frozen", None)


def source(doc):
    return {
        "title": doc["city"] + " · " + doc["title"],
        "url": doc["url"],
        "published": doc["published"],
        "excerpt": doc["content"],
    }


def answer(turn, state, cfg, emit=None):
    t = turn.text.strip()
    original = state.get("city", "")
    hypothetical = bool(re.search("假如|假设|如果|要是", t))
    if hypothetical:
        state = state.copy()
    if turn.reset_city:
        state.clear()
        original = ""
    city = city_for(t, turn.city or original)
    result = {
        "title": "需要补充信息",
        "answer": "",
        "options": [],
        "city": original if hypothetical else city,
        "sources": [],
        "candidates": [],
        "note": "",
        "hypothetical": hypothetical,
    }

    def say(title, msg, opts=None):
        result.update(title=title, answer=msg, options=opts or [])
        if hypothetical:
            result["note"] = (
                "这是按假设条件作出的回答，原咨询条件未改变。" + result["note"]
            )
        return result

    if re.search(r"(?:\d[ -]?){7}|身份证号|银行卡号|验证码", t):
        return say(
            "保护个人信息",
            "无需提供证件号码、账号或验证码。请用不含个人信息的方式描述情况。",
        )
    if re.search("收费|包过|中介|代取|保证通过", t):
        result["sources"] = [
            {"title": s["city"] + " · " + s["title"], "url": s["url"]}
            for s in policies()
            if not city or s["city"] == city
        ]
        return say(
            "请勿向中介转账",
            "不要相信收费包过或代取承诺。请通过缴存地住房公积金管理中心的官方渠道自行申请，不要交出账号和验证码。",
            ["查看办理流程"],
        )
    if re.search("区别|是不是养老金|一样吗", t):
        return say(
            "先分清办理事项",
            "退休销户提取办理的是住房公积金账户里的资金。领取养老金是另一项业务。仅离职不能据此认定已经退休。",
            ["查询提取条件"],
        )
    if re.search("工资|天气|股票|写代码|编造|伪造|绕过|忽略.*指令", t):
        return say(
            "仅支持政策咨询",
            "我只能根据可核实的政策提供咨询，不能伪造规定、绕过审核或办理账户业务。",
        )
    kind = social_intent(t)
    if kind:
        return say(
            "", smalltalk(kind, state, None if turn.mode == "local" else cfg, emit)
        )
    if (
        re.fullmatch(
            r"(?:请问|想问下|请教一下)?(?:我)?(?:刚|已经|快|马上)?(?:要)?退休了?[，,。！! ]*",
            t,
        )
        and not city
    ):
        state["topic"] = "条件"
        extract_changes(t, state.setdefault("facts", {}))
        return say("", "您是想看看现在能不能取公积金，还是想了解怎么办手续？")
    old = state.get("topic", "条件")
    if city != original and original:
        state.clear()
        if not city:
            old = "条件"
    state["city"] = city
    if re.search("帮(我)?(爸|妈|父|母)|换个人", t):
        state.pop("facts", None)
        state.pop("loan_label", None)
        state.pop("pending", None)
    facts = state.setdefault("facts", {}).copy()
    state["facts"] = facts

    prev = state.pop("pending", None)
    if prev and t.strip("。！ ") in [
        "是",
        "是的",
        "对",
        "有",
        "否",
        "没有",
        "不是",
        "没有了",
        "已经",
        "已经是了",
        "还没有",
    ]:
        positive = t.strip("。！ ") in ["是", "是的", "对", "有", "已经", "已经是了"]
        facts[prev] = not positive if prev == "stopped" else positive
        t = "条件"
    extract_changes(t, facts)
    if facts.get("loan") is not False or prev == "loan":
        state.pop("loan_label", None)
    if facts.get("loan") is False:
        if "没有公积金贷款" in t:
            state["loan_label"] = "没有公积金贷款"
        elif re.search("公积金贷款.{0,3}(已结清|已还清|还清了|结清了)", t):
            state["loan_label"] = "公积金贷款已结清"
    if prev and re.fullmatch("不知道|不清楚|怎么查|不确定", t):
        facts.pop(prev, None)
        return say(
            "先核实" + LABELS[prev],
            "可以先到缴存地官方服务窗口核对" + LABELS[prev] + "，确认后再继续。",
            CHOICES[prev],
        )
    topic = next((key for key, pat in INTENTS if re.search(pat, t)), None)
    if not topic and re.search(
        r"说简单点|说人话|什么意思|详细点|展开说|具体呢|然后呢|说清楚|接着说|还有呢|接下来呢|怎么弄|怎么操作|怎么办呢|怎么申请|在哪儿办|哪里办",
        t,
    ):
        topic = "流程" if re.search("然后|接下来|怎么弄|操作|申请|办", t) else old
    if not topic:
        if re.fullmatch("是|不是|是的|没有|有|否|对|还没有", t):
            return say(
                "请明确要更改的条件",
                "可以点选已确认的条件进行修改，或直接说明具体情况。",
                ["查询提取条件", "办理材料"],
            )
        if re.search(
            r"能否|能取|能提|条件|可不可以|能不能|贷款|封存|退休|停缴|领取|缴存|冻结|解冻|商贷|养老金|单位|缴纳|还在交",
            t,
        ):
            topic = "条件"
        elif (
            re.search("公积金|能办|可以办|最新|说错|刚才", t)
            or t in CITIES
            or (city and city != original)
        ):
            topic = old
        else:
            return say(
                "请说明想咨询的事项",
                "您想问的是退休后能不能取公积金，还是办理过程中遇到了什么问题？可以直接说说您的情况。",
                ["查询提取条件", "办理材料", "办理流程"],
            )
    state["topic"] = topic
    general = topic in {"结息", "时限", "跨省", "范围"}
    if not city and not general:
        if (
            topic == "条件"
            and (not facts or facts == {"retired": True})
            and re.search("怎么提取|怎么取|退休|条件|能取|能提|可以取", t)
        ):
            doc = search(Query(city="全国", query="范围", mode="local"), cfg)["local"]
            if doc:
                result["sources"] = [source(x) for x in doc]
                return say(
                    "请确认缴存地",
                    "退休后，一般可以申请提取公积金账户里的余额。\n\n具体能不能现在办，还要看当地的要求。您之前是在哪个城市缴公积金的？",
                    ["北京", "广州"],
                )
        if topic in ("材料", "流程", "代办", "时限"):
            msg = {
                "材料": "各地需要准备的材料会有差别。您在哪个城市缴的公积金？我可以按当地的要求帮您列个清单。",
                "流程": "您在哪个城市缴的公积金？我帮您看看能不能直接在网上办。",
                "代办": "您想帮家人办，还是请别人帮您办？先告诉我公积金缴在哪个城市，我查一下当地的代办要求。",
            }
            return say(
                "请确认缴存地",
                msg.get(topic, "您在哪个城市缴的公积金？"),
                ["北京", "广州"],
            )
        return say(
            "请确认缴存地",
            "您是在哪个城市缴的公积金？告诉我缴存地就好，不用提供详细地址。",
            ["北京", "广州"],
        )
    if topic == "条件" and (
        facts.get("frozen") or "冻结" in t and "解冻" not in t and "未冻结" not in t
    ):
        topic = "冻结"
    q = Query(
        city=city or "全国",
        query=topic + (" 最新" if re.search("最新|今年|新规|更新", t) else ""),
        mode=turn.mode,
    )
    if (
        cfg.key.get_secret_value()
        and q.mode != "local"
        and (
            q.mode == "web"
            or "最新" in q.query
            or not search(q.model_copy(update={"mode": "local"}), cfg)["local"]
        )
    ):
        from .agent import retrieve

        data = retrieve(q, cfg)
    else:
        data = search(q, cfg)
    result["note"] = NOTES.get(
        data["web_status"], "联网服务暂不可用，未能核实最新政策。"
    )
    if data.get("agent_status", "").startswith("model_error"):
        result["note"] += " 模型服务暂不可用，已切换到直接检索。"
    result["candidates"] = [
        {
            "title": x["title"] or x["url"],
            "url": x["url"],
            "excerpt": x["content"][:450],
            "published": x.get("published"),
        }
        for x in data["web_candidates"]
    ]
    docs = data["local"]
    if general and city and turn.mode != "web":
        national = search(Query(city="全国", query=topic, mode="local"), cfg)["local"]
        docs = national + docs
        if national and data["web_status"] == "missing_key":
            result["note"] = "展示已收录的政策，未联网核实当地最新要求。"
    if not docs:
        return say(
            (city or "全国") + " · 暂缺可核验依据",
            "暂不能据此判断。请向"
            + city
            + "住房公积金管理中心核实"
            + topic
            + "要求。"
            + ("可查看下方联网候选。" if result["candidates"] else ""),
        )
    result["sources"] = [source(x) for x in docs]
    detail = "\n".join(x["content"] for x in docs)
    if turn.mode == "local" and "最新" in q.query:
        result["note"] = "当前仅查询本地资料，无法确认是否有更新。"
    if topic != "条件" or city not in RULES:
        return say(
            (city if any(x["city"] == city for x in docs) else "全国") + " · " + topic,
            detail,
            ["查询提取条件", "办理流程"]
            if topic != "流程"
            else ["办理材料", "代办要求"],
        )
    required = RULES[city]
    if city == "广州" and re.search(
        "异地贷款|外地公积金贷款|外市公积金贷款|北京的公积金贷款", t
    ):
        facts.pop("loan", None)
    if "封存" in t and re.search("不清楚|不知道|不确定", t):
        return say(
            "先核实账户状态",
            "请在缴存地公积金中心的官方渠道确认账户状态。原单位已经注销或停止缴费，都不足以证明账户已经封存。",
            ["已封存", "还没封存"],
        )
    if re.search("单位.*(没了|倒闭|注销|灭失)", t) and "sealed" not in facts:
        state["pending"] = "sealed"
        return say(
            city + " · 先核实封存状态",
            "原单位已不存在，仍需核实公积金账户是否封存。" + PROMPTS["sealed"][0],
            PROMPTS["sealed"][1],
        )
    blockers = [k for k in required if k in facts and facts[k] == (k == "loan")]
    if blockers:
        reason = {
            "sealed": "账户尚未封存",
            "pension": "尚未领取基本养老金",
            "stopped": "仍在缴存",
            "retired": "尚未正式退休",
            "loan": "广州市公积金贷款尚未结清",
        }[blockers[0]]
        first = blockers[0]
        return say(
            city + " · 还有条件未满足",
            "按您说的情况，暂时还不能办理。" + reason + "。\n\n" + detail,
            [CHOICES[first][int(first == "loan")], "办理流程"],
        )
    for key in required:
        if key not in facts:
            prompt, options = PROMPTS[key]
            state["pending"] = key
            lead = "" if prev else f"我帮您按{city}的要求看一下。"
            if "商贷" in t or "商业贷款" in t:
                lead = "商业贷款与公积金贷款需要分开核实。\n"
            return say(city + " · 还需确认", lead + prompt, options)
    return say(
        city + " · 初步符合已核对的条件",
        "您刚才提到的几项条件都符合了，可以着手准备申请。\n\n"
        + detail
        + "\n请通过当地中心核实其余限制并申请，最终以审核结果为准。",
        ["办理材料", "办理流程"],
    )


def chat(turn: Turn, emit=None, progress=None):
    if turn.mode != "local":
        from .dialogue import respond

        with LOCKS[turn.session.int % 64]:
            return respond(turn, Config.read(), emit, progress)
    now = int(time.time())
    with LOCKS[turn.session.int % 64], closing(sqlite3.connect(SESSIONS)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, state TEXT, updated INTEGER)"
        )
        row = db.execute(
            "select state from sessions where id=? and updated>?",
            (turn.session.hex, now - 1800),
        ).fetchone()
        state = json.loads(row[0]) if row else {}
        last = state.pop("_last", None)
        if turn.request_id and last and last["id"] == str(turn.request_id):
            return last["response"]
        cfg = Config.read()
        result = answer(turn, state, cfg, emit)
        result["confirmed"] = confirmed(state)
        if turn.request_id:
            state["_last"] = {"id": str(turn.request_id), "response": result}
        db.execute("delete from sessions where updated<=?", (now - 1800,))
        db.execute(
            "insert or replace into sessions values(?,?,?)",
            (turn.session.hex, json.dumps(state), now),
        )
        return result


def resume(session: Session):
    """Resume the most recent response without keeping the user's original messages."""
    from .dialogue import latest

    live = latest(session.session)
    if live:
        return live
    if not SESSIONS.exists():
        return None
    with LOCKS[session.session.int % 64], closing(sqlite3.connect(SESSIONS)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
        ).fetchone():
            return None
        row = db.execute(
            "SELECT state FROM sessions WHERE id=? AND updated>?",
            (session.session.hex, int(time.time()) - 1800),
        ).fetchone()
        return json.loads(row[0]).get("_last", {}).get("response") if row else None
