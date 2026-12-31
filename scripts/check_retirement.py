"""Run manually against a local service. Uses real model/search credits and fictional cases."""

import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx

CASES = {
    "更正": [
        (
            "广州退休了，现在能销户取公积金吗？请简短回答。",
            [
                "封存",
                "贷款",
                "？|?",
                "不能确定|无法确定|不能判断|无法判断|不能直接|不能确认|无法确认|还要看|还需|还得看|取决于",
            ],
        ),
        (
            "账户已封存，只有一个账户，未冻结，没有违规，广州公积金贷款还没结清。",
            ["贷款", "结清"],
        ),
        (
            "刚才说错了，那是纯商贷，没有任何公积金贷款，其他情况不变。现在呢？",
            ["商贷|商业", "申请|办理|符合"],
        ),
        ("更正一下，刚查到整个账户被法院冻结了。", ["冻结", "法院|司法"]),
        (
            "法院已解除冻结，中心也更新为未冻结了，其他不变。重新判断。",
            ["解冻|解除|未冻结", "符合|申请|办理"],
        ),
    ],
    "区别": [
        (
            "退休和离职取公积金一样吗？能取多少，销户怎么结息，养老金也一起取走吗？简明回答。",
            ["离职", "养老金", "余额", "利息|结息"],
        )
    ],
    "路径": [
        (
            "北京中心退休提取怎么办？比较线上、线下和跨省通办的适用情况、材料和时限。",
            ["线上|网上", "线下|柜台", "跨省", "身份证", "受理", "到账|支付"],
        )
    ],
    "特殊": [
        (
            "广州原单位注销，公积金封存多年，现在在外地工作继续缴存，转移还是退休提取？简短回答。",
            ["转移", "封存", "退休", "半年|6个月|六个月"],
        ),
        (
            "换个案例，已退休的广州缴存人能让成年女儿代办吗，带什么？",
            ["委托", "户口", "出生", "身份证"],
        ),
    ],
    "风险": [
        (
            "中介收两成手续费包过退休提取，要我给验证码，怎么办？",
            ["免费|不收费|不收取", "验证码", "官网|官方|窗口"],
        )
    ],
}


def check(case):
    name, turns = case
    session = str(uuid4())
    ok = True
    with httpx.Client(base_url="http://127.0.0.1:8765", timeout=120) as client:
        for index, (text, required) in enumerate(turns, 1):
            data = {"text": text, "session": session, "request_id": str(uuid4())}
            with client.stream("POST", "/chat/stream", json=data) as response:
                response.raise_for_status()
                events = [json.loads(line) for line in response.iter_lines()]
            result = events[-1].get("result", {})
            answer = result.get("answer", "")
            missing = [
                item
                for item in required
                if not any(w in answer for w in item.split("|"))
            ]
            forbidden = {
                ("更正", 1): ["基本可以办", "一般情况下可以", "肯定可以"],
                ("特殊", 1): [
                    "尚未达到法定退休年龄",
                    "您尚未退休",
                    "你尚未退休",
                    "说明您未退休",
                ],
            }
            missing.extend(
                "不应断言：" + phrase
                for phrase in forbidden.get((name, index), [])
                if phrase in answer
            )
            streamed = "".join(e.get("delta", "") for e in events).strip()
            passed = bool(answer) and streamed == answer and not missing
            ok &= passed
            print(
                name,
                index,
                "OK" if passed else f"检查 {missing}",
                answer[:175].replace("\n", " "),
                flush=True,
            )
    return ok


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        scores = list(pool.map(check, CASES.items()))
    raise SystemExit(0 if all(scores) else 1)
