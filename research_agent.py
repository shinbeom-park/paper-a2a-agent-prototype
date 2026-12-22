"""작은 "논문 리서치 에이전트"(OpenAlex·KCI 등 데이터 소스 공용): 질문 -> 검색 -> 논문 선정 -> 근거 기반 답·인용·출처.

원문(본문)은 읽지도 돌려주지도 않습니다. 공개 API로 받는 서지정보와 초록(있을 때)만 씁니다.
ANTHROPIC_API_KEY(또는 `ant auth login`)가 없으면 Claude 대신 규칙 기반 mock으로 답합니다.
"""

from __future__ import annotations

import env_loader  # noqa: F401  (.env 읽기)

import json
import os
import re
import sys

from papers import Paper, _keywords
from sources import get_source

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
SCOPE_NOTE = (
    "이 답은 {label}에서 받은 서지정보와 초록만 근거로 했습니다. "
    "논문 원문은 이 에이전트 밖으로 내보내지 않으며, 원문은 각 출처 링크에서 확인할 수 있습니다."
)


def _shorten(q: str, max_words: int = 3) -> str:
    """긴 검색어는 앞 단어 몇 개만 남김(모든 단어가 맞아야 하는 검색이라 길면 0건이 됨)."""
    q = q.replace(",", " ").strip()
    words = q.split()
    return q if q.isascii() and len(words) <= 4 else " ".join(words[:max_words])


def clean_markdown(text: str) -> str:
    """답 본문에 섞인 마크다운 기호(**굵게**, __굵게__, # 제목)를 지워 평문으로 만듦."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text, flags=re.S)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    return text.replace("**", "")


def _claude_available() -> bool:
    if os.getenv("USE_MOCK_LLM") == "1":
        return False
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


class ResearchAgent:
    def __init__(self, source=None):
        self.source = source or get_source()
        self.use_claude = _claude_available()
        self._client = None
        if self.use_claude:
            import anthropic

            self._client = anthropic.Anthropic()

    # ---------- 1. 검색어 만들기 ----------
    def make_queries(self, question: str) -> list[str]:
        """질문 문장을 그대로 검색하지 않고, 짧은 검색어 여러 개로 나눔."""
        if not self.use_claude:
            kws = _keywords(question)
            if not kws:
                return [question]
            qs = [" ".join(kws[:3])] + [f"{kws[0]} {k}" for k in kws[1:]]
            return list(dict.fromkeys(qs))[:5]
        data = self._json_call(
            "질문을 학술 DB 검색어 4~6개로 바꿔라. 이 DB는 검색어의 모든 단어가 제목이나 초록에 다 들어 있어야 찾으므로 "
            "각 검색어는 짧게, 단어 2개(많아야 3개)로 한다. 예: '소상공인 AI', '소상공인 인공지능', '자영업자 디지털', '중소기업 AI 도입'. "
            "'장벽', '요인', '근거', '효과' 같은 추상어는 붙이지 말고 대상(누가)과 주제(무엇)만 넣어라. "
            "같은 뜻의 다른 표현(AI/인공지능, 소상공인/자영업자)과 한 단계 넓은 대상(예: 소상공인→중소기업)도 하나씩 넣어라. "
            "영어 검색어가 도움이 되면 1개까지 추가한다(예: 'small business AI adoption').",
            question,
            {
                "type": "object",
                "properties": {"queries": {"type": "array", "items": {"type": "string"}}},
                "required": ["queries"],
                "additionalProperties": False,
            },
            max_tokens=1024,
        )
        qs = [_shorten(q) for q in data.get("queries", []) if q.strip()]
        return list(dict.fromkeys(qs))[:6] or [question]

    def broaden(self, queries: list[str]) -> list[str]:
        """1차 검색이 비거나 너무 적을 때: 검색어마다 앞 두 단어(대상+주제)만 남겨 다시 찾음."""
        out = []
        for q in queries:
            words = q.split()
            if q.isascii():
                out.append(q)  # 영어 검색어는 언어 제한 없이 다시 찾음(search에서 처리)
            elif len(words) >= 2:
                out.append(" ".join(words[:2]))
        return [q for q in dict.fromkeys(out)]

    # ---------- 2. 검색 (여러 검색어 결과를 합치고 중복 제거) ----------
    def search(self, queries: list[str], per_query: int = 10) -> list[Paper]:
        seen: dict[str, Paper] = {}
        for q in queries:
            try:
                any_lang = getattr(self.source, "search_all_languages", None)
                hits = any_lang(q, per_query) if (q.isascii() and any_lang) else self.source.search(q, per_query)
                for p in hits:
                    seen.setdefault(p.id or p.title, p)
            except Exception as e:  # 검색어 하나가 실패해도 나머지로 진행
                print(f"검색 실패({q}): {e}", file=sys.stderr)
        return list(seen.values())[:30]

    # ---------- 2-1. 관련도로 다시 고르기 (동떨어진 논문 버리기) ----------
    def rerank(self, question: str, papers: list[Paper], keep: int = 8) -> list[Paper]:
        if not papers:
            return []
        if not self.use_claude:
            kws = [k.lower() for k in _keywords(question)]
            scored = []
            for p in papers:
                text = f"{p.title} {p.abstract}".lower()
                hits = sum(1 for k in kws if k in text)
                if hits >= 2:
                    scored.append((hits, p))
            scored.sort(key=lambda x: -x[0])
            return [p for _, p in scored[:keep]]
        catalog = [{"id": p.id, "title": p.title, "abstract": (p.abstract or "")[:600]} for p in papers]
        data = self._json_call(
            "각 논문이 질문에 근거로 쓸 만한지 0~3점으로 매겨라. "
            "3: 질문의 대상과 주제를 직접 다룸, 2: 대상이나 주제 중 하나가 같고 근거로 쓸 수 있음, "
            "1: 느슨하게 관련, 0: 다른 분야. 제목·초록에 적힌 것만 보고 판단한다.",
            f"질문: {question}\n\n논문 목록(JSON):\n{json.dumps(catalog, ensure_ascii=False)}",
            {
                "type": "object",
                "properties": {
                    "scores": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"paper_id": {"type": "string"}, "score": {"type": "integer"}},
                            "required": ["paper_id", "score"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["scores"],
                "additionalProperties": False,
            },
        )
        by_id = {p.id: p for p in papers}
        ranked = sorted((s for s in data.get("scores", []) if s["paper_id"] in by_id and s["score"] >= 2),
                        key=lambda s: -s["score"])
        return [by_id[s["paper_id"]] for s in ranked[:keep]]

    # ---------- 3. 선정 + 4. 답 ----------
    def answer(self, question: str, max_papers: int = 3) -> dict:
        queries = self.make_queries(question)
        found = self.search(queries)
        papers = self.rerank(question, found)
        if len(papers) < 2:  # 근거가 비거나 너무 적으면 한 번 더 넓게 찾음
            extra = [q for q in self.broaden(queries) if q not in queries]
            if extra:
                queries = queries + extra
                more = self.search(extra)
                ids = {p.id or p.title for p in found}
                found = found + [p for p in more if (p.id or p.title) not in ids]
                papers = self.rerank(question, found)
        if not papers:
            msg = (f"검색어 {len(queries)}개({', '.join(queries)})로 {len(found)}편을 찾았지만, "
                   "질문에 근거로 쓸 만큼 관련된 논문은 없었습니다. 질문을 더 구체적으로 바꾸거나 다른 논문 DB로 찾아봐야 합니다.")
            return self._result(question, queries, msg, [], found)

        if self.use_claude:
            answer, cited = self._claude_answer(question, papers, max_papers)
        else:
            answer, cited = self._mock_answer(question, papers, max_papers)
        return self._result(question, queries, answer, cited, papers)

    def _mock_answer(self, question, papers, k):
        picked = papers[:k]
        lines = [f"[Claude 키가 없어 규칙으로 만든 예시 답] '{question}'에 대해 관련 있는 {len(papers)}편 중 {len(picked)}편을 근거로 정리했습니다."]
        for i, p in enumerate(picked, 1):
            gist = p.abstract[:200] if p.abstract else f"「{p.title}」 (초록이 없어 제목으로만 골랐습니다)"
            lines.append(f"{i}. {gist} [{i}]")
        return "\n".join(lines), [(p, "질문 핵심어와 제목·초록이 겹침") for p in picked]

    def _claude_answer(self, question, papers, k):
        catalog = [
            {"id": p.id, "title": p.title, "authors": p.authors, "publication": p.publication,
             "year": p.year, "abstract": p.abstract or None}
            for p in papers
        ]
        system = (
            "너는 학술 데이터베이스의 리서치 에이전트다. 아래 논문 목록(제목·초록)에 적힌 내용만 근거로 답한다. "
            "목록 밖 지식, 추측한 수치, 존재하지 않는 논문은 쓰지 않는다. "
            f"질문에 가장 도움이 되는 논문을 최대 {k}편 고르고, 답의 각 주장 끝에 [번호]로 인용한다. "
            "초록이 없는 논문은 제목에서 알 수 있는 범위만 말하고 그 한계를 밝힌다. 답은 한국어로 짧게."
        )
        data = self._json_call(
            system,
            f"질문: {question}\n\n논문 목록(JSON):\n{json.dumps(catalog, ensure_ascii=False)}",
            {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"paper_id": {"type": "string"}, "why": {"type": "string"}},
                            "required": ["paper_id", "why"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["answer", "citations"],
                "additionalProperties": False,
            },
        )
        by_id = {p.id: p for p in papers}
        cited = [(by_id[c["paper_id"]], c["why"]) for c in data.get("citations", []) if c["paper_id"] in by_id]
        return data.get("answer", ""), cited[:k]

    def _json_call(self, system: str, user: str, schema: dict, max_tokens: int = 4096) -> dict:
        resp = self._client.beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError("모델이 이 요청에 답하지 않았습니다(refusal).")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)

    def _result(self, question, queries, answer, cited, papers) -> dict:
        sources = []
        for i, (p, why) in enumerate(cited, 1):
            sources.append({
                "n": i, "id": p.id, "title": p.title, "authors": p.authors,
                "publication": p.publication, "publisher": p.publisher, "year": p.year,
                "url": p.url, "why": why, "is_mock": p.is_mock,
            })
        return {
            "question": question,
            "queries": queries,
            "answer": clean_markdown(answer),
            "sources": sources,
            "searched_count": len(papers),
            "queries_used": queries,
            "mode": {"source": self.source.name,
                     "source_data": "mock" if self.source.is_mock else ("replay" if getattr(self.source, "replayed", False) else "live"),
                     "llm": "claude" if self.use_claude else "mock"},
            "scope_note": SCOPE_NOTE.format(label=self.source.label),
        }


def format_result(r: dict) -> str:
    """사람이 읽을 텍스트(인용 번호 + 출처 목록)."""
    out = [r["answer"], "", "출처"]
    for s in r["sources"]:
        tag = " [가짜 데이터]" if s.get("is_mock") else ""
        authors = ", ".join(s["authors"]) or "저자 정보 없음"
        parts = [f"{authors} ({s['year']})", s["title"], s["publication"], s["url"]]
        out.append(f"[{s['n']}] " + ". ".join(x for x in parts if x) + tag)
    out += ["", f"검색어: {', '.join(r['queries'])}", r["scope_note"], f"(실행 모드: 소스={r['mode']['source']}/{r['mode']['source_data']}, 답 생성={r['mode']['llm']})"]
    return "\n".join(out)


if __name__ == "__main__":
    import sys

    q = " ".join(sys.argv[1:]) or "소상공인 AI 도입 장벽 근거 찾아줘"
    print(format_result(ResearchAgent().answer(q)))

