import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/policy.sqlite"
TOPICS = {
    "单位灭失": "原单位注销 清算组织 封存",
    "区别": "住房公积金 退休 离职",
    "离职": "解除劳动关系 封存",
    "转移": "异地转移接续",
    "风险": "违规提取 免费 中介",
    "收款": "收款银行账户",
    "限制": "提取限制",
    "养老金": "基本养老金",
    "贷款": "公积金贷款 未结清",
    "封存": "个人账户 封存",
    "材料": "办理材料",
    "代办": "代办 委托",
    "冻结": "账户 冻结",
    "跨省": "跨省通办",
    "流程": "办理流程",
    "时限": "办理时限",
    "范围": "提取范围 销户",
    "结息": "结息",
    "条件": "申请条件",
}
SITES = {"北京": "gjj.beijing.gov.cn", "广州": "gjj.gz.gov.cn", "深圳": "zjj.sz.gov.cn"}
ALIASES = {
    "房贷": "贷款",
    "还贷": "贷款",
    "退休证": "材料",
    "资料": "材料",
    "手续": "材料",
    "多久": "时限",
    "几天": "时限",
    "怎么办理": "流程",
    "能取": "条件",
    "利息": "结息",
}


class Config(BaseModel):
    key: SecretStr = SecretStr("")
    base: str = "https://api.deepseek.com"
    model: str = "deepseek-flash"
    enabled: bool = True
    search_path: str = "/v1/tools/search"
    fetch_path: str = "/v1/tools/fetch"

    @classmethod
    def read(cls):
        env = {**dotenv_values(ROOT / ".env"), **os.environ}
        cfg = cls(
            key=env.get("DEEPSEEK_API_KEY", "").strip(),
            base=env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
            model=env.get("DEEPSEEK_MODEL", "deepseek-flash"),
            enabled=env.get("ENABLE_WEB_SEARCH", "true"),
            search_path=env.get("SEARCH_PATH", "/v1/tools/search"),
            fetch_path=env.get("FETCH_PATH", "/v1/tools/fetch"),
        )
        u = urlsplit(cfg.base)
        if u.scheme != "https" or not u.hostname or u.username or u.query or u.fragment:
            raise ValueError("网关须为 HTTPS 根地址")
        return cfg


class Query(BaseModel):
    city: str = Field(pattern=r"^[\u4e00-\u9fff]{2,12}$", examples=["北京"])
    query: str = Field(min_length=1, max_length=300, examples=["退休提取要什么材料"])
    mode: Literal["local", "auto", "web"] = "auto"


def official(url):
    try:
        u = urlsplit(url)
        return (
            u.scheme == "https"
            and u.username is None
            and u.port in (None, 443)
            and bool(re.fullmatch(r"[a-z0-9.-]+\.gov\.cn", u.hostname or ""))
            and "\\" not in url
        )
    except ValueError:
        return False


def rebuild(db=DB, folder=ROOT / "knowledge"):
    rows = []
    for path in sorted(folder.glob("*.md")):
        meta, *chunks = path.read_text().strip().split("\n## ")
        m = json.loads(meta)
        if not official(m["url"]) or not chunks:
            raise ValueError(path.name)
        for chunk in chunks:
            tags, body = chunk.split("\n", 1)
            for tag in tags.split():
                if tag not in TOPICS or not body.strip():
                    raise ValueError(path.name)
                rows.append(
                    (m["city"], tag, m["title"], m["url"], m["published"], body.strip())
                )
    existing = {(row[0], row[3]) for row in rows}
    for path in sorted((folder / "cities").glob("*.json")):
        pack = json.loads(path.read_text())
        if path.stem != pack["city"]:
            raise ValueError(path.name)
        for doc in pack["documents"]:
            if (
                doc["city"] != path.stem
                or not official(doc["url"])
                or not doc["excerpt"].strip()
            ):
                raise ValueError(path.name)
            if (doc["city"], doc["url"]) in existing:
                continue
            existing.add((doc["city"], doc["url"]))
            label = f"【{doc['source']} · {doc.get('kind', '自动摘录')} · {doc['checked'][:10]} 采集 · 请核对原文及效力】"
            rows.append(
                (
                    doc["city"],
                    "城市摘录",
                    doc["title"],
                    doc["url"],
                    doc["published"],
                    label + doc["excerpt"],
                )
            )
    if not rows:
        raise ValueError("知识库为空")
    db.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(db)) as con, con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS policy(city,topic,title,url,published,content)"
        )
        con.execute("CREATE INDEX IF NOT EXISTS policy_by_area ON policy(city)")
        con.execute("DELETE FROM policy")
        con.executemany("INSERT INTO policy VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def online(cfg, city, tags, transport=None, *, query=None):
    if not cfg.enabled:
        return [], "disabled"
    if not cfg.key.get_secret_value():
        return [], "missing_key"
    domain = SITES.get(city, "gov.cn")
    keywords = " ".join(TOPICS[t] for t in tags)
    term = f"{city} 住房公积金 退休 销户提取 {keywords} site:{domain}"
    if query:
        term = f"{city} 住房公积金 {query} site:{domain}"
    hits = []
    try:
        with httpx.Client(
            transport=transport,
            timeout=8,
            follow_redirects=False,
            headers={"Authorization": "Bearer " + cfg.key.get_secret_value()},
        ) as client:

            def post(path, payload):
                response = client.post(cfg.base + "/" + path.lstrip("/"), json=payload)
                response.raise_for_status()
                return response.json()

            data = post(
                cfg.search_path, {"query": term, "count": 5, "need_content": True}
            )
            if not isinstance(data.get("results"), list):
                return [], "invalid_response"
            budget = 2
            seen = set()
            for row in data["results"][:5]:
                url = row.get("url")
                if not isinstance(url, str) or not official(url) or url in seen:
                    continue
                seen.add(url)
                if city in SITES and urlsplit(url).hostname != domain:
                    continue
                body = row.get("content") or ""
                title = row.get("title") or ""
                if not body.strip() and budget:
                    budget -= 1
                    page = post(cfg.fetch_path, {"url": url})
                    body = page.get("content") or ""
                    title = page.get("title") or title
                if not body.strip() or "公积金" not in title + body:
                    continue
                if city != "全国" and city not in SITES and city not in title + body:
                    continue
                hits.append(
                    {
                        "title": title,
                        "url": url,
                        "published": row.get("date"),
                        "content": body[:4000],
                        "truncated": len(body) > 4000,
                    }
                )
        return hits, "ok" if hits else "no_evidence"
    except httpx.HTTPStatusError as e:
        return hits, f"http_{e.response.status_code}"
    except httpx.TimeoutException:
        return hits, "timeout"
    except httpx.RequestError:
        return hits, "unreachable"
    except (TypeError, ValueError, AttributeError):
        return hits, "invalid_response"


def topics(query):
    tags = [t for t in TOPICS if t in query]
    tags += [v for k, v in ALIASES.items() if k in query and v not in tags]
    return list(dict.fromkeys(tags)) or ["条件"]


def cache_candidates(web, db=DB):
    if web:
        with (
            closing(sqlite3.connect(db.with_name("candidates.sqlite"))) as cache,
            cache,
        ):
            cache.execute(
                "CREATE TABLE IF NOT EXISTS candidates(url TEXT PRIMARY KEY, document TEXT, fetched INTEGER)"
            )
            cache.executemany(
                "INSERT OR REPLACE INTO candidates VALUES(?,?,?)",
                [
                    (i["url"], json.dumps(i, ensure_ascii=False), int(time.time()))
                    for i in web
                ],
            )


def search(q, cfg, db=DB, transport=None):
    city = q.city.removesuffix("市")
    tags = topics(q.query)
    local = []
    if q.mode != "web":
        with closing(sqlite3.connect(db)) as con:
            con.row_factory = sqlite3.Row
            extracts = []
            for row in con.execute("SELECT * FROM policy WHERE city=?", (city,)):
                if row["topic"] in tags:
                    local.append(dict(row))
                elif row["topic"] == "城市摘录" and any(
                    tag in row["content"] or tag == "条件" for tag in tags
                ):
                    extracts.append(dict(row))
            if not local:
                local = extracts
    missing = [t for t in tags if not any(r["topic"] == t for r in local)]
    latest = bool(re.search("最新|今年|新规|现在|变动|更新|调整", q.query))
    web, status = [], "not_requested"
    if q.mode == "web" or (q.mode == "auto" and (missing or latest)):
        web, status = online(cfg, city, tags if latest else missing, transport)
        cache_candidates(web, db)
    return {
        "city": city,
        "topics": tags,
        "local": local,
        "local_missing": missing,
        "web_candidates": web,
        "web_status": status,
        "notice": "当地政策示例仅作检索参考，联网候选尚未核验，不代表当前资格结论。",
    }


if __name__ == "__main__":
    print(f"已导入 {rebuild()} 条主题索引")
