"""처음부터 끝까지 한 번 돌리는 시연.

Claude(MCP 클라이언트 역할) -> mcp_server.py(MCP 도구) -> a2a_server.py(A2A 에이전트) -> 논문 소스
실행: python demo.py ["질문"]
"""

from __future__ import annotations

import env_loader  # noqa: F401  (.env 읽기)

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters

HERE = Path(__file__).parent
PY = sys.executable
QUESTION = " ".join(sys.argv[1:]) or "소상공인 AI 도입 장벽 근거 찾아줘"
A2A_URL = os.getenv("A2A_AGENT_URL", "http://127.0.0.1:9999")


def wait_for_card(timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(A2A_URL + "/.well-known/agent-card.json", timeout=2)
            if r.status_code == 200:
                return r.json()
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError("A2A 서버가 뜨지 않았습니다")


async def main():
    a2a = subprocess.Popen([PY, str(HERE / "a2a_server.py")], cwd=HERE, env=os.environ.copy(),
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        card = wait_for_card()
        print(f"1) A2A 에이전트 카드 확인: {card['name']} / 스킬: {[s['id'] for s in card['skills']]}")
        params = StdioServerParameters(command=PY, args=[str(HERE / "mcp_server.py")], env=os.environ.copy(), cwd=str(HERE))
        async with Client(params) as mcp:
            tools = await mcp.list_tools()
            names = [t.name for t in tools.tools]
            print(f"2) MCP 도구 목록: {names}")
            print(f"3) MCP 도구 호출: paper_research(\"{QUESTION}\")\n")
            result = await mcp.call_tool("paper_research", {"question": QUESTION})
            text = "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")
            print(text)
            (HERE / "demo_output.txt").write_text(f"질문: {QUESTION}\n\n{text}\n", encoding="utf-8")
    finally:
        a2a.terminate()
        a2a.wait(timeout=10)


if __name__ == "__main__":
    asyncio.run(main())
