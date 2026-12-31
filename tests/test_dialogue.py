import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app import dialogue
from app.chat import Turn
from app.main import app
from app.search import Config, rebuild


def test_agent_selects_both_tools_and_streams(monkeypatch):
    rebuild()
    requests = []

    def provider(req):
        body = json.loads(req.content)
        requests.append(body)
        assert body["stream"]
        assert {t["function"]["name"] for t in body["tools"]} == {
            "local_policy",
            "web_policy",
        }
        turn = len(requests)

        def frame(delta, finish=None):
            return (
                "data: "
                + json.dumps(
                    {
                        "id": f"mock-{turn}",
                        "object": "chat.completion.chunk",
                        "created": 1,
                        "model": "deepseek-flash",
                        "choices": [
                            {"index": 0, "delta": delta, "finish_reason": finish}
                        ],
                    }
                )
                + "\n\n"
            )

        data = frame({"role": "assistant"})
        if turn <= 2:
            name, args = (
                ("web_policy", {"city": "北京", "query": "新办事指南"})
                if turn == 1
                else ("local_policy", {"city": "北京"})
            )
            data += frame(
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": f"call_{turn}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ]
                }
            )
            data += frame({}, "tool_calls")
        else:
            data += (
                frame({"content": "根据资料"})
                + frame({"content": "可以这样办。"})
                + frame({}, "stop")
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=data + "data: [DONE]\n\n",
        )

    def web(cfg, city, tags, *, query):
        assert query == "新办事指南" and city == "北京"
        return [
            {
                "title": "北京公积金",
                "content": "联网摘要",
                "url": "https://gjj.beijing.gov.cn/",
            }
        ], "ok"

    monkeypatch.setattr(dialogue, "online", web)
    monkeypatch.setattr(dialogue, "cache_candidates", lambda rows: None)
    turn = Turn(session=uuid4(), text="我的情况怎么处理？")
    tokens, steps = [], []
    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        llm = ChatOpenAI(
            model="deepseek-flash", api_key="test", http_client=client, max_retries=0
        )
        result = dialogue.generate(
            turn,
            Config(),
            [{"role": "user", "content": turn.text}],
            tokens.append,
            llm,
            progress=steps.append,
        )
    assert [(s["tool"], s["status"]) for s in steps] == [
        ("web", "running"),
        ("web", "ok"),
        ("local", "running"),
        ("local", "ok"),
    ]
    assert result["steps"] == steps[1::2]
    assert steps[1]["count"] == 1 and steps[3]["count"] > 0
    assert len(requests) == 3
    context = json.dumps(requests[-1]["messages"], ensure_ascii=False)
    assert "联网摘要" in context and "基本养老金" in context
    assert tokens == ["根据资料", "可以这样办。"]
    assert "".join(tokens) == result["answer"]
    assert result["sources"] and result["candidates"]


def test_default_chat_context_and_retry(monkeypatch):
    monkeypatch.setattr(Config, "read", lambda: Config(key=SecretStr("dummy")))
    calls = []

    def fake(turn, cfg, history, emit, progress=None):
        calls.append(history.copy())
        if emit:
            progress({"tool": "web", "status": "running"})
            progress({"tool": "web", "status": "no_evidence", "count": 0})
            emit("模型")
            emit("答复")
        return {
            "answer": "模型答复",
            "sources": [{"title": "本地", "excerpt": "政策内容"}],
            "candidates": [],
        }

    monkeypatch.setattr(dialogue, "generate", fake)
    with TestClient(app) as c:
        p = {"session": str(uuid4()), "request_id": str(uuid4()), "text": "你好"}
        events = [
            json.loads(line) for line in c.post("/chat/stream", json=p).iter_lines()
        ]
        assert [s["progress"]["status"] for s in events[:2]] == [
            "running",
            "no_evidence",
        ]
        assert events[2:-1] == [{"delta": "模型"}, {"delta": "答复"}]
        assert c.post("/chat", json=p).json() == events[-1]["result"]
        assert len(calls) == 1
        p.update(text="申请条件是什么", request_id=str(uuid4()))
        c.post("/chat", json=p)
        assert calls[1][0]["content"] == "你好"
        assert "政策内容" in calls[1][1]["content"]
        assert calls[1][-1]["content"] == p["text"]
        p.update(reset_city=True, request_id=str(uuid4()))
        c.post("/chat", json=p)
        assert len(calls[-1]) == 1


@pytest.mark.parametrize("text", ["你好", "北京办理材料"])
def test_missing_key_never_uses_templates(monkeypatch, text):
    monkeypatch.setattr(Config, "read", lambda: Config())
    with TestClient(app) as c:
        payload = {"session": str(uuid4()), "text": text}
        assert c.post("/chat", json=payload).status_code == 503
        assert "error" in c.post("/chat/stream", json=payload).json()


@pytest.mark.parametrize(
    ("city", "topic", "terms"),
    [
        ("广州", "转移", ["稳定缴存满半年", "冻结", "贷款"]),
        ("广州", "代办", ["成年子女", "出生证明", "委托书"]),
        ("广州", "离职", ["非本市户籍", "退休"]),
        ("北京", "跨省", ["异地", "个人网上业务平台"]),
        ("全国", "单位灭失", ["清算组织", "封存"]),
        ("全国", "养老金", ["养老保险", "公积金"]),
        ("科左中旗", "结息", ["6月30日", "销户"]),
        ("张掖", "冻结", ["司法冻结", "不可以"]),
        ("常州", "风险", ["不收取", "手续费", "官方"]),
    ],
)
def test_retirement_evidence(tmp_path, city, topic, terms):
    from app.search import Query, official, search

    db = tmp_path / "evidence.sqlite"
    rebuild(db)
    rows = search(Query(city=city, query=topic, mode="local"), Config(), db)["local"]
    assert rows and all(official(r["url"]) for r in rows)
    assert all(any(term in r["content"] for r in rows) for term in terms)
