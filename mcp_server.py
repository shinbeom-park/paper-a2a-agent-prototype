"""Claude에 붙이는 얇은 MCP 서버: MCP 도구 호출 -> A2A 에이전트 호출 -> 결과 전달.

로컬(Claude Code·Claude Desktop):  python mcp_server.py            (stdio)
원격(claude.ai 커스텀 커넥터):      python mcp_server.py --http     (Streamable HTTP, /mcp)
"""

from __future__ import annotations

import env_loader  # noqa: F401  (.env 읽기)

import json
import logging
import os
import sys
import time
import uuid

import httpx
from a2a.client import ClientConfig, create_client
from a2a.helpers import get_stream_response_text
from a2a.types import Message, Part, Role, SendMessageRequest
from mcp.server.mcpserver import MCPServer

A2A_AGENT_URL = os.getenv("A2A_AGENT_URL", "http://127.0.0.1:9999")
# 논문 검색 + Claude 답 생성까지 기다릴 시간(초). 기본 httpx 대기 시간(5초)으로는 부족해서 늘림.
A2A_TIMEOUT = float(os.getenv("A2A_TIMEOUT", "180"))

for noisy in ("httpx", "a2a"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

mcp = MCPServer(
    name="paper-research",
    instructions="논문 근거가 필요한 리서치 질문에 paper_research 도구를 쓰세요. 답에 붙은 [번호]와 출처를 그대로 사용자에게 보여 주세요.",
)


def _to_plain(obj):
    """A2A 응답 객체(protobuf/pydantic/튜플)를 dict·list로 바꿈. 구조화된 결과(JSON 부분)를 꺼내려고 씀."""
    if obj is None:
        return None
    if isinstance(obj, (dict, list, str, int, float, bool)):
        return obj
    if isinstance(obj, tuple):
        return [_to_plain(x) for x in obj]
    if hasattr(obj, "DESCRIPTOR"):
        try:
            from google.protobuf.json_format import MessageToDict

            return MessageToDict(obj)
        except Exception:
            pass
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump(mode="json")
        except Exception:
            pass
    return None


def _find_result(obj):
    """응답 안에서 에이전트가 넣은 결과 dict(answer + sources)를 찾음."""
    if isinstance(obj, dict):
        if "answer" in obj and "sources" in obj:
            return obj
        values = obj.values()
    elif isinstance(obj, list):
        values = obj
    else:
        return None
    for v in values:
        found = _find_result(v)
        if found is not None:
            return found
    return None


async def _send_to_agent(question: str) -> tuple[str, dict | None]:
    """A2A 에이전트에 질문을 보내고 (사람이 읽을 텍스트, 구조화된 결과)를 돌려줌."""
    timeout = httpx.Timeout(A2A_TIMEOUT, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as http:
        client = await create_client(A2A_AGENT_URL, client_config=ClientConfig(streaming=False, httpx_client=http))
        request = SendMessageRequest(
            message=Message(role=Role.ROLE_USER, message_id=str(uuid.uuid4()), parts=[Part(text=question)])
        )
        text, data = "", None
        async for resp in client.send_message(request):
            text = get_stream_response_text(resp) or text
            data = _find_result(_to_plain(resp)) or data
        return text or "에이전트가 빈 답을 돌려줬습니다.", data


async def ask_a2a_agent(question: str) -> str:
    text, _ = await _send_to_agent(question)
    return text


def _error_text(e: Exception) -> str:
    cause = e.__cause__ or e
    return (
        f"논문 에이전트 호출 실패: {type(e).__name__}: {e}"
        + (f" (원인: {type(cause).__name__}: {cause})" if cause is not e else "")
        + f"\n점검: a2a_server.py가 켜져 있는지, {A2A_TIMEOUT:.0f}초 안에 답이 오는지, .env의 키가 맞는지 확인하세요."
    )


@mcp.tool()
async def paper_research(question: str) -> str:
    """논문 DB(OpenAlex 등)에서 질문의 근거를 찾아 요약, [번호] 인용, 출처 목록을 돌려줍니다. 논문 원문은 주지 않습니다."""
    try:
        return await ask_a2a_agent(question)
    except Exception as e:  # 실패해도 사용자에게 짧은 이유만 보여 줌
        return _error_text(e)


@mcp.tool()
async def paper_research_detail(question: str) -> str:
    """paper_research와 같은 일을 하고, 화면에 출처 카드로 그릴 수 있게 구조화된 결과(JSON 문자열)로 돌려줍니다. 웹 시연 화면(web_demo.py)이 씁니다."""
    t0 = time.time()
    try:
        text, data = await _send_to_agent(question)
    except Exception as e:
        return json.dumps({"ok": False, "error": _error_text(e)}, ensure_ascii=False)
    return json.dumps(
        {
            "ok": True,
            "text": text,
            "data": data,
            "agent_url": A2A_AGENT_URL,
            "protocol": "A2A JSON-RPC (SendMessage)",
            "agent_seconds": round(time.time() - t0, 1),
        },
        ensure_ascii=False,
    )


if __name__ == "__main__":
    if "--http" in sys.argv:
        mcp.run("streamable-http", host=os.getenv("MCP_HOST", "127.0.0.1"), port=int(os.getenv("MCP_PORT", "8000")))
    else:
        mcp.run()
