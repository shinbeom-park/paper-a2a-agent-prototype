"""논문 리서치 에이전트를 A2A 규격(a2a-sdk 1.x, 스펙 1.0 JSON-RPC)으로 엽니다.

실행: python a2a_server.py   ->  http://localhost:9999
에이전트 카드: http://localhost:9999/.well-known/agent-card.json
"""

from __future__ import annotations

import asyncio
import os

import uvicorn
from a2a.helpers import get_message_text, new_data_part, new_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentProvider, AgentSkill
from starlette.applications import Starlette

from research_agent import ResearchAgent, format_result

HOST = os.getenv("A2A_HOST", "127.0.0.1")
PORT = int(os.getenv("A2A_PORT", "9999"))
PUBLIC_URL = os.getenv("A2A_PUBLIC_URL", f"http://{HOST}:{PORT}")
RPC_PATH = "/a2a/jsonrpc"


def build_agent_card() -> AgentCard:
    return AgentCard(
        name="Paper Research Agent (prototype)",
        description=(
            "논문 DB(OpenAlex 등 설정한 데이터 소스)를 검색해 근거 요약, 인용 번호, 출처를 돌려줍니다. "
            "논문 원문은 반환하지 않습니다(서지정보·초록 범위)."
        ),
        supported_interfaces=[AgentInterface(url=PUBLIC_URL + RPC_PATH, protocol_binding="JSONRPC", protocol_version="1.0")],
        provider=AgentProvider(organization="개인 프로토타입", url="https://example.invalid"),
        version="0.1.0",
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain", "application/json"],
        skills=[
            AgentSkill(
                id="paper_research",
                name="논문 근거 리서치",
                description="질문을 받아 논문 DB에서 관련 논문을 찾고, 근거 요약과 [번호] 인용, 출처 목록을 돌려준다.",
                tags=["research", "citation", "korean-papers"],
                examples=["소상공인 AI 도입 장벽 근거 찾아줘"],
            )
        ],
    )


class PaperResearchExecutor(AgentExecutor):
    def __init__(self):
        self.agent = ResearchAgent()

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        question = get_message_text(context.message).strip()
        result = await asyncio.to_thread(self.agent.answer, question)
        msg = new_message(
            parts=[new_text_part(format_result(result), media_type="text/plain"),
                   new_data_part(result, media_type="application/json")],
            context_id=context.context_id,
        )
        await event_queue.enqueue_event(msg)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("이 프로토타입은 취소를 지원하지 않습니다.")


def build_app() -> Starlette:
    card = build_agent_card()
    handler = DefaultRequestHandler(agent_executor=PaperResearchExecutor(), task_store=InMemoryTaskStore(), agent_card=card)
    routes = create_agent_card_routes(card) + create_jsonrpc_routes(handler, rpc_url=RPC_PATH)
    return Starlette(routes=routes)


if __name__ == "__main__":
    uvicorn.run(build_app(), host=HOST, port=PORT)
