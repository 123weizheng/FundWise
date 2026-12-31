"""Refresh public documents, preserve the last usable files and rebuild the index."""

import argparse
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.search import rebuild

from .collect import REGIONS, build
from .fetch_cities import CACHE, CAT, fetch, read, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", nargs="+", help="地区简称，如 成都 广州")
    parser.add_argument(
        "--offline", action="store_true", help="不联网，只从现有城市文件重建索引"
    )
    args = parser.parse_args()
    cities = [name.removesuffix("市") for name in args.city or []]
    unknown = set(cities) - set(REGIONS.values())
    if unknown:
        parser.error(f"请使用 regions.json 中的地区名：{unknown}")
    if not args.offline:
        entries = sources()
        urls = list(
            dict.fromkeys(
                url
                for code, items in entries.items()
                if not cities or REGIONS[code] in cities
                for url in items
            )
        )
        if not urls:
            parser.error(
                "所选城市暂无来源，请先在 knowledge/catalog/links.json 补充官网链接"
            )
        print(f"刷新 {len(urls)} 个链接", flush=True)
        CACHE.mkdir(exist_ok=True, parents=True)
        with (
            httpx.Client(
                timeout=12,
                headers={
                    "User-Agent": "HousingFundPolicyIndex/1.0 (public policy research)"
                },
            ) as client,
            ThreadPoolExecutor(max_workers=8) as pool,
        ):
            for _ in pool.map(lambda url: fetch(url, client, True), urls):
                pass
        build(cities)
        warnings = {
            k: v
            for k, v in read(CAT / "review.json").items()
            if not cities or k in cities
        }
        if warnings:
            print("请检查 knowledge/catalog/review.json", warnings)
    print("已重建索引", rebuild())


if __name__ == "__main__":
    main()
