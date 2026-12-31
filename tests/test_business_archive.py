"""Protect the source package against case/answer drift without external calls."""

import hashlib
import json

from scripts.evaluate_business import BASE, cases


def test_paired_archive():
    suite = list(cases())
    assert len({case["id"] for case in suite}) == len(suite) >= 50
    assert {"正例", "反例", "对抗", "更正", "复问"} <= {c["kind"] for c in suite}
    reviews = [
        json.loads(line) for line in (BASE / "review.jsonl").read_text().splitlines()
    ]
    mapping = {(r["id"], r["arm"]): r for r in reviews}
    assert len(mapping) == len(reviews) == 2 * len(suite)
    for case in suite:
        assert case["expected"] and case["references"]
        models = set()
        for arm in ("agent", "baseline"):
            key = case["id"]
            raw = (BASE / "run" / f"{key}-{arm}.json").read_bytes()
            assert mapping[key, arm]["sha256"] == hashlib.sha256(raw).hexdigest()
            result = json.loads(raw)
            models.add(result["model"])
            assert (result["id"], result["arm"]) == (key, arm)
            assert [t["question"] for t in result["turns"]] == case["questions"]
            assert all(t["answer"].strip() for t in result["turns"])
        assert len(models) == 1
