"""Run paired fictional cases on localhost and the same model without retrieval."""

import json
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from app.agent import configured_model
from app.search import Config

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "evaluation"


def cases():
    for line in (BASE / "cases.jsonl").read_text().splitlines():
        yield json.loads(line)


def run(pair):
    case, arm = pair
    key = case["id"] + "-" + arm
    path = BASE / "rerun" / (key + ".json")
    if path.exists():
        return
    cfg = Config.read()
    model = configured_model(cfg) if arm == "baseline" else None
    history = []
    turns = []
    session = str(uuid.uuid4())
    try:
        for q in case["questions"]:
            start = time.monotonic()
            if model:
                history.append(("human", q))
                a = model.invoke(history).content
                history.append(("ai", a))
                result = {"answer": a}
            else:
                response = httpx.post(
                    "http://127.0.0.1:8765/chat",
                    json={
                        "session": session,
                        "text": q,
                        "request_id": str(uuid.uuid4()),
                    },
                    timeout=150,
                    trust_env=False,
                )
                response.raise_for_status()
                result = response.json()
            assert result["answer"]
            turns.append(
                dict(question=q, seconds=round(time.monotonic() - start, 2), **result)
            )
        path.write_text(
            json.dumps(
                {"id": case["id"], "arm": arm, "model": cfg.model, "turns": turns},
                ensure_ascii=False,
                indent=2,
            )
        )
        print(key, "ok", flush=True)
    except Exception as e:  # noqa: BLE001
        print(
            key,
            type(e).__name__,
            getattr(getattr(e, "response", None), "status_code", ""),
            flush=True,
        )


if __name__ == "__main__":
    (BASE / "rerun").mkdir(exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        list(
            pool.map(
                run,
                [
                    (c, a)
                    for c in cases()
                    if not sys.argv[1:] or c["id"] in sys.argv[1:]
                    for a in ["agent", "baseline"]
                ],
            )
        )
