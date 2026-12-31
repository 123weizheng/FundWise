import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from queue import Queue

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .chat import Turn, chat, policies, resume
from .search import DB, ROOT, Config, Query, rebuild, search


@asynccontextmanager
async def lifespan(app):
    rebuild()
    yield


app = FastAPI(title="FundWise 金策助手", version="0.2.0", lifespan=lifespan)


@app.get("/health")
def health():
    cfg = Config.read()
    with closing(sqlite3.connect(DB)) as db:
        count = db.execute("SELECT count(*) FROM policy").fetchone()[0]
    return {
        "index_rows": count,
        "configured": bool(cfg.key.get_secret_value()),
        "web_enabled": cfg.enabled,
    }


@app.post("/search")
def query_policy(q: Query):
    """按缴存地查询公开资料。local 仅本地，auto 按需联网，web 仅联网。"""
    return search(q, Config.read())


@app.post("/agent/search")
def agent_search(q: Query):
    """Deep Agents 工具调用联调。只输入公开问题，请勿提供个人资料。"""
    cfg = Config.read()
    if q.mode == "local":
        return dict(search(q, cfg), agent_status="local_only")
    from .agent import retrieve

    return retrieve(q, cfg)


app.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")


@app.get("/", include_in_schema=False)
def frontend():
    return FileResponse(ROOT / "app/static/index.html")


app.get("/policies")(policies)


@app.post("/chat")
def respond(turn: Turn):
    return chat(turn)


app.post("/resume")(resume)

pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="consultation")


@app.post("/chat/stream")
def stream_chat(turn: Turn):
    def events():
        updates = Queue()

        def produce():
            try:
                response = chat(
                    turn,
                    lambda text: updates.put({"delta": text}),
                    lambda step: updates.put({"progress": step}),
                )
                updates.put({"result": response})
            except HTTPException as exc:
                updates.put({"error": exc.detail})
            except Exception:  # noqa: BLE001 - terminate the stream without exposing provider errors
                updates.put({"error": "请求未完成，请重试。"})

        pool.submit(produce)
        while True:
            update = updates.get()
            yield json.dumps(update, ensure_ascii=False) + "\n"
            if "result" in update or "error" in update:
                break

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
