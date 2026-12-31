import json

import httpx

from app.search import ROOT, Config, Query, official, rebuild, search
from scripts import fetch_cities


def test_index_and_local_documents(tmp_path):
    folder = ROOT / "knowledge"
    db = tmp_path / "test.db"
    rebuild(db)
    coverage = json.loads((folder / "catalog/coverage.json").read_text())
    names = {p.stem for p in (folder / "cities").glob("*.json")}
    assert names == {
        city for city, info in coverage.items() if info["state"] != "待补采"
    }
    for name in names:
        pack = json.loads((folder / "cities" / f"{name}.json").read_text())
        assert pack["code"] == coverage[name]["code"]
        assert pack["city"] == name and pack["documents"]
        for doc in pack["documents"]:
            assert doc["city"] == name and official(doc["url"])
            assert doc["checked"] and doc["published"] and "退休" in doc["excerpt"]
    for name, term in [
        ("上海市", "退休"),
        ("深圳", "封存"),
        ("成都", "账户"),
        ("杭州", "线上"),
    ]:
        rows = search(Query(city=name, query="退休提取", mode="local"), Config(), db)[
            "local"
        ]
        assert rows and all(r["city"] == name.removesuffix("市") for r in rows)
        assert any(term in r["content"] for r in rows)


def test_refresh_failure_keeps_original(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_cities, "CACHE", tmp_path)
    url = "https://gjj.beijing.gov.cn/test"
    file = fetch_cities.cachefile(url)
    file.write_bytes(b"last good page")
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(503))
    ) as client:
        fetch_cities.fetch(url, client, True)
    assert file.read_bytes() == b"last good page"
    assert fetch_cities.read(file.with_suffix(".failure"))["error"] == "503"
