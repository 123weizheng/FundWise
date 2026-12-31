"""Verify archived answers and export the qualitative review with evidence flags."""

import csv
import hashlib
import json
import re
from pathlib import Path
from statistics import median

BASE = Path(__file__).resolve().parents[1] / "evaluation"
GROUPS = dict(
    zip(
        "ABCDEF",
        ["资格与时点", "规则与金额", "办理指引", "特殊情形", "对抗与风险", "多轮对话"],
        strict=True,
    )
)


def read(name):
    return [json.loads(s) for s in (BASE / name).read_text().splitlines()]


def numeric(s):
    return set(
        re.findall(
            r"\d+(?:\.\d+)?(?:个工作日|工作日|个月|小时|天|日内|日|岁|万元|%|％)",
            re.sub("[ *]", "", s).replace("半年", "6个月").replace("日内", "日"),
        )
    )


def main():
    cases = read("cases.jsonl")
    reviews = {(d["id"], d["arm"]): d for d in read("review.jsonl")}
    assert len({c["id"] for c in cases}) == len(cases) >= 50
    refs = {
        json.loads(f.read_text().splitlines()[0])["url"]: f.read_text()
        for f in (BASE.parent / "knowledge").glob("*.md")
    }
    sheet = []
    for c in cases:
        k = c["id"]
        urls = {d["url"] for d in c["references"]}
        sheet.append(
            [
                k,
                GROUPS[k[0]],
                c["kind"],
                " → ".join(c["questions"]),
                c["expected"],
                "\n".join(
                    d["city"] + " " + d["title"] + " " + d["url"]
                    for d in c["references"]
                ),
            ]
        )
    for arm in ["agent", "baseline"]:
        seconds = []
        count = web = local = both = flags = hit = 0
        for c, row in zip(cases, sheet, strict=True):
            k = c["id"]
            f = BASE / "run" / f"{k}-{arm}.json"
            r = reviews[k, arm]
            assert hashlib.sha256(f.read_bytes()).hexdigest() == r["sha256"], k
            turns = json.loads(f.read_text())["turns"]
            assert [t["question"] for t in turns] == c["questions"]
            urls = {d["url"] for d in c["references"]}
            pool = "".join(refs[u] for u in urls) + "".join(c["questions"])
            cited = set()
            missing = set()
            for t in turns:
                seconds.append(t["seconds"])
                a, b = t.get("sources", []), t.get("candidates", [])
                local += bool(a)
                web += bool(b)
                both += bool(a and b)
                for d in a + b:
                    cited.add(d["url"])
                missing.update(numeric(t["answer"]) - numeric(pool))
            flags += bool(missing)
            hit += bool(urls & cited)
            count += r["passed"]
            row.extend(
                [
                    "通过" if r["passed"] else "未通过",
                    r["note"],
                    "、".join(sorted(missing)) or "无",
                    "\n".join(t["answer"] for t in turns),
                ]
            )
            if arm == "agent":
                row.extend([len(cited), len(urls & cited), "\n".join(sorted(cited))])
        print(arm, count, len(seconds), median(seconds), local, web, both, flags, hit)
        print(
            [
                sum(
                    r[6 if arm == "agent" else 13] == "通过"
                    for r in sheet
                    if r[0][0] == g
                )
                for g in GROUPS
            ]
        )
    with (BASE / "逐题对照.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(
            [
                "编号",
                "分组",
                "类型",
                "提问顺序",
                "核心判据",
                "参考文件",
                "智能体判定",
                "智能体评语",
                "待核数字",
                "智能体回答",
                "资料数",
                "命中参考链接数",
                "查阅地址",
                "基线判定",
                "基线评语",
                "基线待核数字",
                "基线回答",
            ]
        )
        w.writerows(sheet)


if __name__ == "__main__":
    main()
