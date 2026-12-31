"""Build local city policy extracts from downloaded government pages."""

import argparse
import csv
import re
import subprocess
from collections import Counter
from datetime import date
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.search import ROOT, official

from .fetch_cities import CAT, cachefile, read, save, sources

OUT = ROOT / "knowledge/cities"
REGIONS = read(CAT / "regions.json")


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def parse(path):
    file = path.with_suffix(".parsed")
    if file.exists() and file.stat().st_mtime >= path.stat().st_mtime:
        return read(file)
    raw = path.read_bytes()
    if raw.startswith(b"%PDF"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-f", "1", "-l", "100", "-enc", "UTF-8", str(path), "-"],
                capture_output=True,
                timeout=12,
                check=True,
            )
            text = clean(proc.stdout.decode())
        except (OSError, subprocess.SubprocessError, UnicodeError):
            text = ""
        item = {
            "site": "",
            "title": text[:44],
            "header": text[:550],
            "footer": text[-250:],
            "body": text,
            "published": "",
        }
        save(file, item)
        return item
    try:
        html = raw.decode("utf-8")
    except UnicodeError:
        html = raw.decode("gb18030", "replace")
    soup = BeautifulSoup(html, "html.parser")
    meta = {
        m.get("name", "").lower(): clean(m.get("content", ""))
        for m in soup.find_all("meta")
    }
    title = meta.get("articletitle") or (
        clean(soup.title.get_text()) if soup.title else ""
    )
    site = meta.get("sitename", "")
    for el in soup.select(
        "script,style,nav,footer,header,select,iframe,form script,noscript,svg,.footer,.header,.nav,.breadcrumb,.share"
    ):
        el.decompose()
    page = clean(soup.get_text(" ", strip=True))
    candidates = soup.select(
        "article,.TRS_Editor,.content_article,#zoomcon,#zoom,#zoomtext,.article-content,.article_content,.pages_content,#UCAP-CONTENT,.zwxl-article,.viewContent,.main-text,.detail-content,#articleContent,#contentText,.wzcontent,.content_detail,.TRS_PreAppend"
    )
    body = next(
        (
            s
            for e in candidates
            if len(s := clean(e.get_text(" ", strip=True))) > 80
            and "退休" in s
            and "公积金" in s
        ),
        page,
    )
    pub = meta.get("pubdate") or meta.get("publishdate") or ""
    match = re.search(r"(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})", pub or page[:1100])
    published = ""
    if match:
        try:
            published = date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    item = {
        "title": title,
        "site": site,
        "body": body,
        "published": published,
        "header": page[:1200],
        "footer": page[-450:],
    }
    save(file, item)
    return item


def candidate(code, url):
    path = cachefile(url)
    record = read(path.with_suffix(".json"))
    if record.get("error") or not path.exists():
        return None
    final = record["final"]
    if not official(final):
        return None
    doc = parse(path)
    title, site, body, pub = [doc[k] for k in ("title", "site", "body", "published")]
    name = REGIONS[code]
    region = "海南省" if code.startswith("46") else name
    if code == "2202":
        region = "吉林市"
    identity = site + title + doc["header"] + doc["footer"]
    host = urlsplit(final).hostname
    if host in {
        "www.ndrc.gov.cn",
        "www.mohurd.gov.cn",
        "www.mof.gov.cn",
        "zwfw-new.hunan.gov.cn",
        "www.jiwei.gov.cn",
        "szgjj.hebei.gov.cn",
    }:
        return None
    for domain, owner in {
        "wuhu": "芜湖",
        "linyi": "临沂",
        "huangshi": "黄石",
        "nanjing": "南京",
        "fuzhou": "福州",
        "pds": "平顶山",
        "zhengzhou": "郑州",
        "xuchang": "许昌",
        "xlgl": "锡林郭勒盟",
        "changchun": "长春",
        "changzhou": "常州",
        "yueyang": "岳阳",
        "yichang": "宜昌",
        "zibo": "淄博",
        "luan": "六安",
    }.items():
        if f".{domain}.gov.cn" in host and name != owner:
            return None
    if title in {"住房公积金管理条例", "辽宁省住房公积金管理规定"} or re.search(
        "^(购买|租赁|大修|建造|偿还|出境|死亡)|省直住房|信用中国|关于修改《住房公积金管理条例》|政府信息公开指南|权责清单",
        title,
    ):
        return None
    if (
        "国务院关于修改《住房公积金管理条例》" in body[:1100]
        or "国务院批准的其他住房消费情形" in body
        and title.startswith("信息公开专栏")
    ):
        return None
    if re.search("征求意见稿|送审稿|公示稿|征求公众意见", body[:550]):
        return None
    if region not in identity and region not in body:
        return None
    center = bool(
        re.search("gjj|housefund|housingfund", host)
        or re.search("公积金(管理)?中心", site)
    )
    agency = bool(
        re.search(
            re.escape(region) + r"(?:市|州|地区)?(?:住房)?公积金(?:管理)?中心",
            identity + body,
        )
    )
    if (
        center
        and region not in site + title
        and not agency
        and region not in doc["footer"]
    ):
        return None
    if not center and not agency and region not in title + site:
        return None
    if (
        not title
        or len(title) > 145
        or re.search(
            "租赁自住住房提取|为困难群众|国务院关于修改|已关闭|数字赋能|集中清理|无感办新闻|实事项目|政府信息公开年报|典型案例|党史|全市通办 可自选|加快推进|年度报告|决算|预算|机构职能|招考|招聘|征求意见|废止|拟稿|草案|已失效|统计公报|招标|年度工作|事项清单|目录清单|公示名单|建议.*答复|留言详情|领导信箱|信件详情|局长信箱|投诉|信访|互动交流|人大代表|政府工作报告",
            title,
        )
    ):
        return None
    if re.search("已失效|已废止|失效日期[:：] ?20[12][0-5]|本文件废止", body[:600]):
        return None
    if pub and (pub < "2018" or pub > date.today().isoformat()):
        return None
    if (
        "公积金" not in body
        or "提取" not in body
        or "退休" not in body
        or len(body) < 65
    ):
        return None
    if re.search(
        r"留言人|来信人|来信内容|反映人|咨询人姓名|信件编号|网民留言|回复单位[:：]|来信标题",
        body,
    ):
        return None
    spans = []
    for m in re.finditer("退休", body):
        i = m.start()
        around = body[max(0, i - 135) : i + 200]
        if "提取" not in around or not re.search("公积金|销户|封存|退休证", around):
            continue
        if re.search(
            "退休提取占|延迟退休年龄|聘用|退休人员管理|退休提取额|法定退休年龄.{0,15}贷款期限",
            around,
        ):
            continue
        if not re.search(
            "申请|办理|可以|可提取|封存|退休证|身份证|销户|材料|提取条件|提取范围|退休证明|账户余额|应提供|银行卡",
            around,
        ):
            continue
        score = sum(
            k in around
            for k in (
                "销户",
                "封存",
                "退休证",
                "身份证",
                "退休证明",
                "银行卡",
                "申请",
                "账户",
                "办理",
                "材料",
                "提取住房公积金",
                "退休提取",
                "退休的",
                "退休人员",
                "可提取",
            )
        )
        if re.search("离退休|退休提取|退休销户|离休、退休|离、退休", around):
            score += 3
        spans.append((score, i))
    if not spans:
        return None
    best, pos = max(spans)
    if best < 4:
        return None
    if "退休" not in title and "公积金" not in title and not agency and not center:
        return None
    if not center and "公积金" not in title and not agency:
        return None
    if not re.search("退休|提取|公积金|办事指南", title) and best < 7:
        return None
    start = max(0, pos - 90)
    if (
        "退休" in title
        and len(body) < 1750
        and len(body) > 100
        and "首页" not in body[:150]
    ):
        start = 0
    end = min(len(body), pos + (1150 if "退休" in title else 520))
    if start:
        h = re.search("[。；！？]", body[start : pos - 25])
        if h:
            start += h.end()
    txt = body[start:end]
    if start:
        boundary = list(
            re.finditer(
                r"(?:（[一二三四五六七八九十]+）|第[一二三四五六七八九十百]+条|[一二三四五六七八九十]+、)\s*(?:职工|缴存人)?(?:离休、?|离、?)?\s*退休",
                txt[: pos - start + 6],
            )
        )
        if boundary:
            start += boundary[-1].start()
            txt = body[start:end]

    txt = re.split(
        "扫一扫在手机|上一篇[:：]|下一篇[:：]|主办单位[:：]|网站标识码|主办[:：]|关闭窗口|【打印|网站地图|分享到微信|相关链接[:：]|版权所有|附件下载[:：]",
        txt,
    )[0]
    txt = re.sub(r"\s+([，。、：；])", r"\1", txt)
    txt = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)|\d{17}[0-9Xx]", "[已隐去号码]", txt)
    if len(re.findall(r"20[12]\d-\d\d-\d\d", txt)) >= 4 or txt.count("办事指南") >= 4:
        return None
    if not re.search(
        r"退休.{0,40}(?:提取|条件|证明|办理|证|封存|公积金|申请|销户)|(?:离休|离、|封存|公积金|提取).{0,16}退休",
        txt,
    ):
        return None
    if not re.search(
        "退休证|身份证|退休证明|退休材料|封存|可申请|可以提取|账户余额|存储余额|销户|提取条件|申请材料|退休审批|办理渠道|线上办理|原件|缴存人|离休、退休的|离、退休的",
        txt,
    ):
        return None
    if len(txt) < 55 or "退休" not in txt or "提取" not in txt:
        return None
    if end < len(body):
        txt += "…"
    if start:
        txt = "…" + txt
    if "## " in txt:
        txt = txt.replace("## ", "")
    if (
        code == "5101"
        and "第二十五条 离休、退休提取" in body
        and "第二十六条 完全丧失" in body
    ):
        title = title.split("第一章")[0].strip()
        txt = body[
            body.index("第二十五条 离休、退休提取") : body.index("第二十六条 完全丧失")
        ].strip()
    if code == "5203" and "遵义市住房公积金管理办法" in body:
        title = "遵义市住房公积金管理办法"
    if code == "4401" and "离休、退休人员提取线上操作指引" in title:
        txt = body[:1700]
    if code == "5001" and "重庆公积金全额提取的情形" in txt:
        txt = txt[txt.index("重庆公积金全额提取的情形") :].split("出国、出境定居")[0]
    if code == "1201" and "（2）问： 职工死亡" in txt:
        txt = txt.split("（2）问： 职工死亡")[0]
    if re.search(r"男.{0,5}60周岁|男.{0,5}六十周岁|女.{0,5}55周岁", txt):
        txt = "【年龄数字仅为原文记载，须核对渐进式延迟退休和当地最新免证要求】" + txt
    source = "公积金中心网站" if center else "政府门户或部门网站"
    if code.startswith("46"):
        source = "海南省级资料"
    points = (
        (12 if center else 4 if agency else 0)
        + (9 if "退休" in title else 0)
        + (4 if "提取" in title else 0)
        + best
        + (int(pub[:4]) - 2022 if pub else -4)
    )
    return {
        "city": name,
        "title": title,
        "url": final,
        "published": pub or "发布日期待核实",
        "source": source,
        "checked": record["checked"],
        "sha256": record["sha256"],
        "origin": url,
        "score": points,
        "excerpt": txt,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", nargs="+")
    args = parser.parse_args()
    build(args.city)


def build(cities=None):
    links = sources()
    seen = read(CAT / "exclude.json")
    reviewed = read(CAT / "reviewed.json")
    regional = read(CAT / "regional.json")
    changed = {}
    for code, name in REGIONS.items():
        if cities and name not in cities:
            continue
        docs = []
        for url in links.get(code, []):
            if url in seen.get(code, []) or url in {
                d["url"] for d in regional.values()
            }:
                continue
            doc = candidate(code, url)
            if doc:
                docs.append(doc)
        docs.sort(key=lambda x: x["score"], reverse=True)
        path = OUT / (name + ".json")
        previous = read(path).get("documents", [])
        if code in reviewed:
            docs = [{**reviewed[code], "city": name, "kind": "核对摘要"}]
        elif (
            previous
            and not docs
            and previous[0]["source"] != "仅省级参考"
            and previous[0]["url"] not in seen.get(code, [])
        ):
            docs = previous[:1]
        if code[:2] in regional:
            docs = docs[:1] + [{**regional[code[:2]], "city": name, "kind": "省级摘要"}]
        else:
            docs = docs[:1]
        for doc in docs:
            meta = cachefile(doc.get("origin", doc["url"]))
            current = read(meta.with_suffix(".json"))
            if current.get("sha256") and current["sha256"] != doc.get("sha256"):
                changed[name] = "原网页有变化，请复核摘要"
            if current.get("error") or meta.with_suffix(".failure").exists():
                changed[name] = f"{doc['title']}：最近抓取失败，保留原摘录"
        if docs:
            save(path, {"code": code, "city": name, "documents": docs})
        elif previous:
            save(ROOT / "data" / "withdrawn" / path.name, read(path))
            path.unlink()
    save(
        CAT / "review.json",
        {
            **{
                n: v
                for n, v in read(CAT / "review.json").items()
                if cities and n not in cities
            },
            **changed,
        },
    )
    status = {}
    counts = Counter()
    for code, name in REGIONS.items():
        current = read(OUT / (name + ".json"))
        status[name] = {
            "code": code,
            "candidates": len(links.get(code, [])),
            "state": "待补采",
        }
        if current:
            d = current["documents"][0]
            status[name].update(
                state=d["source"],
                url=d["url"],
                published=d["published"],
                title=d["title"],
            )
        counts[status[name]["state"]] += 1
    save(CAT / "coverage.json", status)
    with (CAT / "城市覆盖清单.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "地区代码",
                "地区",
                "资料来源",
                "标题",
                "日期或版本",
                "来源地址",
                "本地文件",
                "更新提示",
            ]
        )
        warnings = read(CAT / "review.json")
        for name, entry in status.items():
            row = [
                entry["code"],
                name,
                entry["state"],
                entry.get("title", ""),
                entry.get("published", ""),
                entry.get("url", ""),
                f"cities/{name}.json" if "url" in entry else "",
                warnings.get(name, ""),
            ]
            writer.writerow(
                ["'" + v if v.startswith(("=", "+", "-", "@")) else v for v in row]
            )
    print(counts)


if __name__ == "__main__":
    main()
