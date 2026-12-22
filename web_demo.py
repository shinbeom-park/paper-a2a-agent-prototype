"""시연용 웹 화면: 대화창에 질문하면 실제 경로(MCP -> A2A -> 논문 저장소)로 답과 출처를 받아 보여 줍니다.

실행: python web_demo.py          ->  http://127.0.0.1:8000 이 브라우저에 열림
      (A2A 에이전트 a2a_server.py도 같이 켜고, 끝낼 때 같이 끔. Ctrl+C로 종료)

흐름
  브라우저 -> 이 서버(/api/ask)
          -> MCP 클라이언트로 mcp_server.py 연결, 도구 paper_research_detail 호출   (Claude 앱이 하는 일)
          -> mcp_server.py가 A2A로 논문 에이전트(a2a_server.py)에 일을 맡김
          -> 에이전트 안의 Claude가 검색어 만들기 -> 논문 저장소 검색 -> 고르기 -> 근거 답
          <- 돌아오는 것은 답, [번호] 인용, 출처(서지정보)뿐. 원문은 나오지 않음
"""

from __future__ import annotations

import env_loader  # noqa: F401  (.env 읽기)

import inspect
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from mcp.client.client import Client
from mcp.client.stdio import StdioServerParameters
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

HERE = Path(__file__).parent
PY = sys.executable
A2A_URL = os.getenv("A2A_AGENT_URL", "http://127.0.0.1:9999")
WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.getenv("WEB_PORT", "8000"))
TOOL_NAME = "paper_research_detail"
MAX_QUESTION = 300

STATE: dict = {"a2a_proc": None, "card": None}


def fetch_card(timeout: float = 2.0) -> dict | None:
    try:
        r = httpx.get(A2A_URL + "/.well-known/agent-card.json", timeout=timeout)
        if r.status_code == 200:
            return r.json()
    except httpx.HTTPError:
        pass
    return None


def start_agent() -> None:
    """A2A 에이전트가 이미 떠 있으면 그대로 쓰고, 없으면 켬."""
    card = fetch_card()
    if card is None:
        STATE["a2a_proc"] = subprocess.Popen(
            [PY, str(HERE / "a2a_server.py")], cwd=HERE, env=os.environ.copy(),
            stdout=subprocess.DEVNULL, stderr=None,
        )
        deadline = time.time() + 30
        while card is None and time.time() < deadline:
            if STATE["a2a_proc"].poll() is not None:
                raise RuntimeError("a2a_server.py가 바로 꺼졌습니다. 위에 찍힌 오류를 확인하세요.")
            time.sleep(0.5)
            card = fetch_card()
    if card is None:
        raise RuntimeError(f"A2A 에이전트({A2A_URL})가 30초 안에 뜨지 않았습니다.")
    STATE["card"] = card


def stop_agent() -> None:
    proc = STATE.get("a2a_proc")
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_config() -> dict:
    """화면에 보여 줄 실행 설정(키 값은 절대 넣지 않고, 있는지만)."""
    source = (os.getenv("PAPER_SOURCE") or "openalex").lower()
    replay = bool(os.getenv("OPENALEX_REPLAY_FILE")) and source == "openalex"
    llm = "mock" if os.getenv("USE_MOCK_LLM") == "1" else (
        "claude" if (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")) else "mock")
    return {"source": source, "source_replay": replay, "llm": llm}


async def call_chain(question: str) -> dict:
    """Claude 앱 자리에서 MCP 서버에 붙어 도구를 부름. 매 질문마다 새로 연결해 실제 MCP 흐름을 그대로 탐."""
    t0 = time.time()
    params = StdioServerParameters(command=PY, args=[str(HERE / "mcp_server.py")], env=os.environ.copy(), cwd=str(HERE))
    kwargs = {}
    if "read_timeout_seconds" in inspect.signature(Client.__init__).parameters:  # mcp 버전마다 다를 수 있어 확인
        kwargs["read_timeout_seconds"] = float(os.getenv("A2A_TIMEOUT", "180")) + 30
    async with Client(params, **kwargs) as mcp:
        tools = [t.name for t in (await mcp.list_tools()).tools]
        if TOOL_NAME not in tools:
            raise RuntimeError(f"MCP 서버에 {TOOL_NAME} 도구가 없습니다. mcp_server.py를 새 버전으로 바꿨는지 확인하세요.")
        result = await mcp.call_tool(TOOL_NAME, {"question": question})
    raw = "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = {"ok": True, "text": raw, "data": None}
    payload["trace"] = {
        "mcp_server": "mcp_server.py (stdio)",
        "mcp_tools": tools,
        "mcp_tool_called": TOOL_NAME,
        "agent_name": (STATE.get("card") or {}).get("name", ""),
        "agent_url": A2A_URL,
        "total_seconds": round(time.time() - t0, 1),
    }
    return payload


async def index(request: Request):
    return HTMLResponse((HERE / "web" / "index.html").read_text(encoding="utf-8"))


async def info(request: Request):
    card = STATE.get("card") or {}
    return JSONResponse({
        "agent_name": card.get("name", ""),
        "agent_skills": [s.get("name", s.get("id")) for s in card.get("skills", [])],
        "agent_url": A2A_URL,
        "config": run_config(),
    })


async def ask(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "요청 형식이 잘못됐습니다."}, status_code=400)
    question = str(body.get("question", "")).strip()[:MAX_QUESTION]
    if not question:
        return JSONResponse({"ok": False, "error": "질문을 입력해 주세요."}, status_code=400)
    try:
        payload = await call_chain(question)
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"}, status_code=502)
    payload["config"] = run_config()
    return JSONResponse(payload)


@asynccontextmanager
async def lifespan(app):
    yield
    stop_agent()


app = Starlette(
    routes=[Route("/", index), Route("/api/info", info), Route("/api/ask", ask, methods=["POST"])],
    lifespan=lifespan,
)


def main() -> None:
    cfg = run_config()
    print("논문 근거 에이전트 시연 화면 (개인 프로토타입 · 공개 논문(OpenAlex) 기반)")
    print(f"1) A2A 논문 에이전트 확인/실행: {A2A_URL}")
    start_agent()
    print(f"   -> {STATE['card'].get('name')}")
    src = cfg["source"] + (" (녹화본 재생)" if cfg["source_replay"] else "")
    llm = "Claude API" if cfg["llm"] == "claude" else "규칙 기반 예시 (Claude 키 없음)"
    print(f"   논문 저장소: {src} / 답 생성: {llm}")
    url = f"http://{WEB_HOST}:{WEB_PORT}"
    print(f"2) 웹 화면: {url}   (끝내려면 Ctrl+C)")
    if os.getenv("NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(app, host=WEB_HOST, port=WEB_PORT, log_level="warning")
    finally:
        stop_agent()


if __name__ == "__main__":
    main()
