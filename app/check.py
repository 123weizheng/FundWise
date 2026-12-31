"""Opt-in live check: only synthetic public queries."""

import sys

import httpx

from .search import Config, Query, rebuild, search


def main():
    cfg = Config.read()
    print("本地索引", rebuild())
    q = Query(city="北京", query="退休提取需要什么材料")
    hit = search(q, cfg)
    print("本地命中", len(hit["local"]), hit["web_status"])
    if "--live" not in sys.argv:
        return 0
    if not cfg.enabled or not cfg.key.get_secret_value():
        print("请配置 DEEPSEEK_API_KEY 并启用 ENABLE_WEB_SEARCH")
        return 2
    from .agent import retrieve

    live = retrieve(q.model_copy(update={"mode": "web"}), cfg)
    print(
        "Agent",
        live["agent_status"],
        "搜索",
        live["web_status"],
        "候选",
        len(live["web_candidates"]),
    )
    for item in live["web_candidates"]:
        print(item["title"], item["url"])
    try:
        r = httpx.post(
            cfg.base + "/" + cfg.fetch_path.lstrip("/"),
            json={"url": hit["local"][0]["url"]},
            headers={"Authorization": "Bearer " + cfg.key.get_secret_value()},
            timeout=10,
        )
        print("抓取", r.status_code)
        return (
            0
            if live["agent_status"] == "tool_called"
            and live["web_status"] == "ok"
            and r.is_success
            and r.json().get("content")
            else 1
        )
    except (httpx.HTTPError, ValueError, IndexError):
        print("抓取未成功，请检查网关与知识库")
        return 1


if __name__ == "__main__":
    sys.exit(main())
