"""Shared Deep Agents configuration and standalone retrieval diagnostic."""

from threading import Lock

from deepagents import (
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    create_deep_agent,
    register_harness_profile,
)
from langchain_openai import ChatOpenAI

from .search import ROOT, search, topics


def configured_model(cfg, model=None):
    if model is None:
        model = ChatOpenAI(
            model=cfg.model,
            api_key=cfg.key,
            base_url=cfg.base,
            temperature=0.1,
            timeout=35,
            max_retries=0,
            extra_body={"thinking": {"type": "disabled"}},
        )
    register_harness_profile(
        "openai:" + cfg.model,
        HarnessProfile(
            general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
            excluded_tools=frozenset(
                {
                    "execute",
                    "delete",
                    "write_file",
                    "edit_file",
                    "ls",
                    "glob",
                    "grep",
                    "read_file",
                    "write_todos",
                    "task",
                }
            ),
        ),
    )
    return model


def retrieve(q, cfg, model=None, lookup=search):
    guard = Lock()

    def lookup_policy():
        """按当前请求指定的缴存地、主题和联网策略检索政策。无需传参，只调用一次。"""
        with guard:
            if not result:
                result.update(lookup(q, cfg))
        return {
            "local_count": len(result["local"]),
            "web_count": len(result["web_candidates"]),
            "web_status": result["web_status"],
        }

    result = {}
    if not cfg.key.get_secret_value() and model is None:
        return dict(lookup(q, cfg), agent_status="missing_key")
    model = configured_model(cfg, model)
    kind = next(
        (tag for tag in topics(q.query) if tag in ("材料", "代办", "时限", "流程")),
        "条件",
    )
    guide = (
        ROOT / "skills" / ("guide" if kind != "条件" else "eligibility") / "SKILL.md"
    ).read_text()
    agent = create_deep_agent(
        model=model,
        tools=[lookup_policy],
        system_prompt=guide
        + "\n仅调用一次 lookup_policy 检索当前问题，不要回答政策问题。调用后回复完成。",
    )
    state = "tool_called"
    try:
        agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": f"查询{q.city}公积金政策：{'、'.join(topics(q.query))}",
                    }
                ]
            },
            config={"recursion_limit": 10},
        )
        if not result:
            state = "no_tool_call"
    except Exception as err:  # noqa: BLE001 - third party model errors fall back to direct lookup
        state = "model_error_" + type(err).__name__
    return dict(result or lookup(q, cfg), agent_status=state)
