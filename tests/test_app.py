import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.search import Config, Query, rebuild, search


@pytest.fixture()
def lookup(tmp_path):
    db = tmp_path / "test.sqlite"
    rebuild(db)

    def run(city="北京", query="退休材料", mode="auto", handler=None, cfg=None):
        return search(
            Query(city=city, query=query, mode=mode),
            cfg or Config(key="test"),
            db,
            httpx.MockTransport(handler or (lambda r: pytest.fail("不应联网"))),
        )

    return run


def test_local(lookup):
    assert lookup()["local"][0]["city"] == "北京"
    assert lookup("广州市", "有房贷")["local"][0]["topic"] == "贷款"
    assert not lookup("未收录地区", mode="local")["local"]
    assert lookup("未收录地区", cfg=Config())["web_status"] == "missing_key"
    assert (
        lookup(mode="web", cfg=Config(key="test", enabled=False))["web_status"]
        == "disabled"
    )


URL = "https://gjj.beijing.gov.cn/example"


def test_web(lookup):
    calls = []

    def handle(r):
        assert r.headers["authorization"] == "Bearer test"
        calls.append(r.url.path)
        data = json.loads(r.content)
        if r.url.path.endswith("search"):
            assert (
                "张三" not in data["query"]
                and "site:gjj.beijing.gov.cn" in data["query"]
            )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"url": "https://gjj.beijing.gov.cn.evil.cn/a"},
                        {"url": URL, "snippet": "不作为依据"},
                    ]
                },
            )
        assert data == {"url": URL}
        return httpx.Response(
            200, json={"title": "北京住房公积金", "content": "测试正文"}
        )

    a = lookup(query="张三 最新退休材料", handler=handle)
    assert calls == ["/v1/tools/search", "/v1/tools/fetch"]
    assert a["local"] and a["web_candidates"][0]["content"] == "测试正文"


def test_skip_fetch(lookup):
    def handler(r):
        assert r.url.path.endswith("/search")
        return httpx.Response(
            200, json={"results": [{"url": URL, "content": "北京公积金测试"}]}
        )

    assert lookup(mode="web", handler=handler)["web_status"] == "ok"


@pytest.mark.parametrize("code", [401, 402, 429, 500])
def test_error(lookup, code):
    a = lookup(query="最新材料", handler=lambda r: httpx.Response(code))
    assert a["local"] and a["web_status"] == f"http_{code}"


def test_timeout(lookup):
    def fail(r):
        raise httpx.ReadTimeout("timeout")

    assert lookup(query="最新材料", handler=fail)["web_status"] == "timeout"


def test_http():
    with TestClient(app) as client:
        assert client.get("/health").json()["index_rows"] >= 4
        assert client.post(
            "/search", json={"city": "北京", "query": "退休证", "mode": "local"}
        ).json()["local"]
        assert (
            client.post(
                "/search", json={"city": "http://x", "query": "材料"}
            ).status_code
            == 422
        )


def test_deepagent(lookup):
    from app.agent import ChatOpenAI, retrieve

    count = []

    def model(r):
        data = json.loads(r.content)
        count.append([t["function"]["name"] for t in data["tools"]])
        msg = {"role": "assistant", "content": "完成"}
        if len(count) == 1:
            msg.update(
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "lookup_policy", "arguments": "{}"},
                    }
                ]
            )
        return httpx.Response(
            200,
            json={
                "id": "mock",
                "object": "chat.completion",
                "created": 1,
                "model": "deepseek-flash",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls" if len(count) == 1 else "stop",
                        "message": msg,
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(model)) as mock:
        llm = ChatOpenAI(
            model="deepseek-flash", api_key="test", http_client=mock, max_retries=0
        )
        r = retrieve(
            Query(city="北京", query="材料"),
            Config(),
            model=llm,
            lookup=lambda q, c: lookup(),
        )
    assert r["agent_status"] == "tool_called" and len(count) == 2, (r, count)
    assert set(count[0]) == {"lookup_policy"}, count


def test_missing_topic(lookup):
    def handler(r):
        assert "冻结" in json.loads(r.content)["query"]
        return httpx.Response(200, json={"results": []})

    a = lookup(query="冻结材料", handler=handler)
    assert a["local_missing"] == ["冻结"] and a["web_status"] == "no_evidence"
    assert a["local"][0]["topic"] == "材料"


def test_bad_response(lookup):
    assert (
        lookup(mode="web", handler=lambda r: httpx.Response(200, text="<html>"))[
            "web_status"
        ]
        == "invalid_response"
    )


def test_missing_model_key(lookup):
    from app.agent import retrieve

    a = retrieve(
        Query(city="北京", query="材料"), Config(), lookup=lambda q, c: lookup()
    )
    assert a["agent_status"] == "missing_key" and a["local"]
