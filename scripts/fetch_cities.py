"""Fetch public source HTML and PDF. No model API or credentials."""

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock
from urllib.parse import urljoin, urlsplit

import httpx

from app.search import ROOT, official

CAT = ROOT / "knowledge/catalog"
CACHE = ROOT / "data/cities"
HOSTS = {}
GUARD = Lock()


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def sources():
    links = {}
    for file in sorted(CAT.glob("links*.json")):
        for code, urls in read(file).items():
            links[code] = list(dict.fromkeys(links.get(code, []) + urls))
    for code, doc in read(CAT / "reviewed.json").items():
        if doc["url"] not in links.setdefault(code, []):
            links[code].insert(0, doc["url"])
    for prefix, doc in read(CAT / "regional.json").items():
        for code in read(CAT / "regions.json"):
            if code.startswith(prefix) and doc["url"] not in links.setdefault(code, []):
                links[code].append(doc["url"])
    return links


def cachefile(url):
    return CACHE / (hashlib.sha256(url.encode()).hexdigest() + ".html")


def fetch(url, client, refresh=False):
    path = cachefile(url)
    meta = path.with_suffix(".json")
    if path.exists() and not refresh:
        return
    if not refresh and read(meta).get("error"):
        return
    record = {
        "url": url,
        "checked": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    try:
        link = url
        for _ in range(4):
            if not official(link):
                raise ValueError("non-official redirect")
            host = urlsplit(link).hostname
            with GUARD:
                lock = HOSTS.setdefault(host, Lock())
            with lock:
                time.sleep(0.45)
                with client.stream("GET", link) as res:
                    if res.is_redirect:
                        link = urljoin(link, res.headers["location"])
                        continue
                    res.raise_for_status()
                    if not any(
                        x in res.headers.get("content-type", "").lower()
                        for x in ("html", "pdf")
                    ):
                        raise ValueError("unsupported type")
                    buf = bytearray()
                    for chunk in res.iter_bytes():
                        buf.extend(chunk)
                        if len(buf) > 8000000:
                            raise ValueError("size limit")
            if len(buf) < 400:
                raise ValueError("empty")
            record.update(final=link, sha256=hashlib.sha256(buf).hexdigest())
            tmp = path.with_suffix(".part")
            tmp.write_bytes(buf)
            tmp.replace(path)
            break
        else:
            raise ValueError("redirect limit")
    except httpx.HTTPStatusError as exc:
        record["error"] = str(exc.response.status_code)
    except (httpx.HTTPError, ValueError, UnicodeError) as exc:
        record["error"] = type(exc).__name__
    if record.get("error") and path.exists():
        save(path.with_suffix(".failure"), record)
        return
    path.with_suffix(".failure").unlink(missing_ok=True)
    save(meta, record)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", nargs="+")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    regions = read(CAT / "regions.json")
    CACHE.mkdir(exist_ok=True, parents=True)
    batches = []
    for code, urls in sources().items():
        if args.city and regions.get(code) not in args.city:
            continue
        urls.sort(key=lambda u: 0 if "gjj" in u.split("/")[2] else 1)
        batches.append(urls[: args.limit])
    jobs = list(
        dict.fromkeys(
            row[i] for i in range(args.limit) for row in batches if len(row) > i
        )
    )
    print("pages", len(jobs), flush=True)
    with (
        httpx.Client(
            timeout=7,
            headers={
                "User-Agent": "HousingFundPolicyIndex/1.0 (public policy research)"
            },
        ) as client,
        ThreadPoolExecutor(max_workers=min(20, args.workers)) as pool,
    ):
        for _ in pool.map(lambda url: fetch(url, client, args.refresh), jobs):
            pass
    print("cached", sum(cachefile(u).exists() for u in jobs))


if __name__ == "__main__":
    main()
