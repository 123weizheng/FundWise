from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def ask(tmp_path, monkeypatch):
    monkeypatch.setattr("app.chat.SESSIONS", tmp_path / "chat.sqlite")
    with TestClient(app) as c:
        session = str(uuid4())

        def post(text, city="", new=False):
            res = c.post(
                "/chat",
                json={
                    "text": text,
                    "city": city,
                    "session": str(uuid4()) if new else session,
                    "mode": "local",
                },
            )
            assert res.status_code == 200
            return res.json()

        yield post


def test_qualify(ask):
    assert "缴存地" in ask("满足哪些条件")["title"]
    assert "养老金" in ask("北京")["answer"]
    assert "还在缴存" in ask("已领取养老金")["answer"]
    assert "封存" in ask("已停缴")["answer"]
    assert "尚未封存" in ask("还没封存")["answer"]
    assert "初步符合" in ask("说错了，已封存")["title"]
    assert "还需确认" in ask("北京", new=True)["title"]
    assert "广州" in ask("如果是广州呢")["title"]
    assert "初步符合" in ask("能取吗")["title"]
    assert "冻结" in ask("账户被冻结")["answer"]


def test_cities(ask):
    assert ask("住在广州，北京缴存，单位没了")["city"] == "北京"
    assert "身份证" in ask("材料")["answer"]
    assert "广州" in ask("广州办理材料")["title"]
    assert "还需确认" in ask("我已退休，已封存")["title"]
    assert "未满足" in ask("公积金贷款未结清")["title"]
    assert "还需确认" in ask("说错了是商贷")["title"]
    assert "初步符合" in ask("没有公积金贷款")["title"]


@pytest.mark.parametrize(
    "text,city,word",
    [
        ("需要什么材料", "广州", "承诺书"),
        ("多久审批", "广州", "工作日"),
        ("在哪办", "北京", "京通"),
        ("代办", "北京", "委托书"),
        ("代办", "广州", "成年子女"),
        ("退休提取", "未收录地区", "暂不能"),
        ("退休证", "北京", "身份证"),
        ("网上办理", "广州", "微信公众号"),
        ("单位倒闭了", "北京", "封存"),
        ("结息", "北京", "计息"),
        ("中介包过", "北京", "转账"),
        ("身份证号", "广州", "个人信息"),
        ("伪造政策", "北京", "政策咨询"),
        ("跨省办理", "广州", "异地办理"),
    ],
)
def test_topic(ask, text, city, word):
    r = ask(text, city)
    assert word in r["title"] + r["answer"]
    for doc in r["sources"]:
        assert (city in doc["title"] or "全国" in doc["title"]) and ".gov.cn/" in doc[
            "url"
        ]


@pytest.mark.parametrize(
    "q,word",
    [
        ("公积金能一次性取出吗", "存储余额"),
        ("需要多久", "受理申请"),
        ("异地办理可以吗", "异地办理"),
        ("怎么算利息", "计息"),
    ],
)
def test_general(ask, q, word):
    r = ask(q)
    assert word in r["answer"]
    assert r["sources"][0]["title"].startswith("全国")


def test_material_city_followup(ask):
    ask("办理退休提取要带什么材料？")
    assert "身份证" in ask("北京")["answer"]
    assert "封存" in ask("我已经领了养老金，单位没了，能取吗")["answer"]


def test_retry_resume_and_clear(tmp_path, monkeypatch):
    monkeypatch.setattr("app.chat.SESSIONS", tmp_path / "chat.sqlite")
    session = str(uuid4())

    def payload(text):
        return {
            "session": session,
            "request_id": str(uuid4()),
            "text": text,
            "mode": "local",
        }

    with TestClient(app) as c:
        assert c.post("/resume", json={"session": session}).json() is None
        c.post("/chat", json=payload("北京退休能取吗"))
        reply = payload("是的")
        a = c.post("/chat", json=reply).json()
        assert "缴存" in a["answer"] and a["confirmed"][0]["value"] == "已领取养老金"
        assert c.post("/chat", json=reply).json() == a
        assert c.post("/resume", json={"session": session}).json() == a
        assert c.post("/resume", json={"session": str(uuid4())}).json() is None
        assert "还没" not in c.post("/chat", json=payload("没有")).json()["title"]
        r = c.post("/chat", json=dict(payload("提取条件"), reset_city=True)).json()
        assert r["city"] == "" and r["confirmed"] == []
        assert c.post("/chat", json=payload("   ")).status_code == 422


def test_correction_controls(ask):
    response = ask("我在北京缴存，已领养老金，已停缴，未封存")
    assert len(response["confirmed"]) == 3
    assert response["sources"][0]["published"] and response["sources"][0]["excerpt"]
    assert "初步符合" in ask("已封存")["title"]
    assert "未满足" in ask("还没封存")["title"]
    assert ask("我不确定是否已封存")["options"] == ["已封存", "还没封存"]
    assert ask("广州")["confirmed"] == []


def test_first_person(ask):
    assert "初步符合" in ask("在广州缴存，我已退休，已封存，没有公积金贷款")["title"]
    assert "未满足" in ask("公积金贷款未结清")["title"]
    assert "还需确认" in ask("刚才说错了，是商贷")["title"]


def test_distinct_loan_status(ask):
    ask("广州，我已退休、已封存")
    for status in (
        "没有公积金贷款",
        "公积金贷款未结清",
        "公积金贷款已结清",
        "没有公积金贷款",
    ):
        r = ask(status)
        assert r["confirmed"][-1]["value"] == status
        assert ask("办理材料")["confirmed"][-1]["value"] == status


def test_casual_conversation(ask):
    first = ask("你好！")
    assert not first["options"] and not first["sources"]
    assert "缴存" not in first["answer"]
    assert ask("你好")["answer"] != first["answer"]
    assert "材料" in ask("你能帮我什么？")["answer"]
    assert "余额" in ask("我退休了，能取公积金吗？")["answer"]
    assert "养老金" in ask("北京")["answer"]
    assert "不客气" in ask("谢谢你")["answer"]
    assert "还在缴存" in ask("是的")["answer"]


def test_chat_stream(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr("app.chat.SESSIONS", tmp_path / "chat.sqlite")

    def fake(kind, state, cfg, emit):
        emit("你好")
        emit("呀")
        return "你好呀"

    monkeypatch.setattr("app.chat.smalltalk", fake)
    with TestClient(app) as client:
        payload = {
            "session": str(uuid4()),
            "mode": "local",
            "text": "你好",
            "request_id": str(uuid4()),
        }
        response = client.post("/chat/stream", json=payload)
        events = [json.loads(line) for line in response.iter_lines()]
        assert events[:2] == [{"delta": "你好"}, {"delta": "呀"}]
        assert events[-1]["result"]["answer"] == "你好呀"
        assert client.post("/chat", json=payload).json() == events[-1]["result"]
