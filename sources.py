"""논문 데이터 소스 어댑터. 환경변수 PAPER_SOURCE 하나로 바꿔 끼웁니다.

  PAPER_SOURCE=openalex  (기본값, 키 없이 실제 검색. 한국어 논문만 거름)
  PAPER_SOURCE=kci       (KCI_API_KEY 필요. 없으면 mock)
  PAPER_SOURCE=mock      (가짜 데이터)

모든 어댑터는 같은 모양(Paper 목록)을 돌려주고, 서지정보와 초록까지만 다룹니다.
원문(본문)은 어떤 어댑터도 가져오지 않습니다. 받은 결과는 저장하지 않고 답할 때만 씁니다.
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

from papers import Paper, _keywords, mock_search

HERE = Path(__file__).parent


class MockSource:
    name = "mock"
    label = "가짜 데이터"
    is_mock = True

    def search(self, query: str, count: int = 10) -> list[Paper]:
        return mock_search(query, count)


# ---------------- OpenAlex (키 없이 동작) ----------------
OPENALEX_URL = "https://api.openalex.org/works"
OPENALEX_SELECT = "id,doi,title,publication_year,language,authorships,primary_location,abstract_inverted_index"


def _abstract_from_inverted(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = sorted((i, w) for w, idxs in inv.items() for i in idxs)
    return " ".join(w for _, w in pos)


def parse_openalex_work(w: dict) -> Paper:
    loc = w.get("primary_location") or {}
    src = (loc.get("source") or {})
    return Paper(
        id=(w.get("id") or "").rsplit("/", 1)[-1],
        title=w.get("title") or "",
        authors=[a["author"]["display_name"] for a in (w.get("authorships") or []) if a.get("author")],
        publisher=src.get("host_organization_name") or "",
        publication=src.get("display_name") or "",
        year=str(w.get("publication_year") or ""),
        url=w.get("doi") or loc.get("landing_page_url") or w.get("id") or "",
        abstract=_abstract_from_inverted(w.get("abstract_inverted_index")),
    )


class OpenAlexSource:
    """OpenAlex 실제 검색. OPENALEX_API_KEY는 선택(없어도 하루 소량 무료).

    OPENALEX_REPLAY_FILE을 지정하면 네트워크 대신 녹화해 둔 실제 응답을 씁니다
    (이 프로토타입을 만든 작업 환경은 api.openalex.org 직접 연결이 막혀 있어서 씀).
    """

    name = "openalex"
    label = "OpenAlex"
    is_mock = False

    def __init__(self):
        self.api_key = os.getenv("OPENALEX_API_KEY") or None
        self.language = os.getenv("OPENALEX_LANGUAGE", "ko")
        self.replay_file = os.getenv("OPENALEX_REPLAY_FILE") or None
        self.replayed = bool(self.replay_file)

    def search(self, query: str, count: int = 10, any_language: bool = False) -> list[Paper]:
        if self.replay_file:
            return self._replay(query, count)
        # 본문 전체가 아니라 제목·초록에서만 찾게 해서 엉뚱한 논문이 덜 섞이게 함
        q = query.replace(",", " ").replace("|", " ").strip()
        filters = [f"title_and_abstract.search:{q}"]
        if self.language and not any_language:
            filters.insert(0, f"language:{self.language}")
        params = {"filter": ",".join(filters), "per-page": count, "select": OPENALEX_SELECT}
        if self.api_key:
            params["api_key"] = self.api_key
        r = httpx.get(OPENALEX_URL, params=params, timeout=20)
        r.raise_for_status()
        return [parse_openalex_work(w) for w in r.json().get("results", [])]

    def search_all_languages(self, query: str, count: int = 10) -> list[Paper]:
        """영어 검색어용: 한국어 논문 제한 없이 찾음."""
        return self.search(query, count, any_language=True)

    def _replay(self, query: str, count: int) -> list[Paper]:
        data = json.loads((HERE / self.replay_file).read_text(encoding="utf-8") if not os.path.isabs(self.replay_file)
                          else Path(self.replay_file).read_text(encoding="utf-8"))
        works = {w["id"]: w for rec in data["recorded"] for w in rec["response"]["results"]}
        kws = _keywords(query)
        scored = []
        for w in works.values():
            text = (w.get("title") or "").lower()
            s = sum(text.count(k.lower()) for k in kws)
            if s:
                scored.append((s, w))
        scored.sort(key=lambda x: -x[0])
        return [parse_openalex_work(w) for _, w in scored[:count]]


# ---------------- KCI (한국연구재단, 키 필요) ----------------
# [확인 필요] 아래 주소와 파라미터 이름은 KCI 포털 오픈API 안내를 직접 보지 못하고
# 공개된 KCI 연동 사례에서 확인한 것입니다. 키를 받으면 KCI 포털 오픈API 화면의 예시 URL과 맞춰 보세요.
KCI_URL = os.getenv("KCI_SEARCH_URL", "https://open.kci.go.kr/po/openapi/openApiSearch.kci")


def _first(el: ET.Element, *tags: str) -> str:
    for t in tags:
        found = el.find(f".//{t}")
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def parse_kci_xml(xml_text: str) -> list[Paper]:
    root = ET.fromstring(xml_text)
    out = []
    for rec in root.iter("record"):
        authors = [a.text.strip() for a in rec.iter("author") if a.text and a.text.strip()]
        out.append(Paper(
            id=_first(rec, "article-id", "articleId") or next((e.get("article-id") for e in rec.iter() if e.get("article-id")), ""),
            title=_first(rec, "article-title", "title"),
            authors=authors,
            publisher=_first(rec, "publisher-name", "publisher"),
            publication=_first(rec, "journal-name", "journal"),
            year=_first(rec, "pub-year", "pubYear")[:4],
            url=_first(rec, "url", "link"),
            abstract=_first(rec, "abstract"),
        ))
    return out


class KCISource:
    name = "kci"
    label = "KCI"

    def __init__(self):
        self.key = os.getenv("KCI_API_KEY") or None
        self.is_mock = not self.key

    def search(self, query: str, count: int = 10) -> list[Paper]:
        if not self.key:
            return mock_search(query, count)
        params = {"apiCode": "articleSearch", "key": self.key, "title": query, "displayCount": count}
        r = httpx.get(KCI_URL, params=params, timeout=20)
        r.raise_for_status()
        return parse_kci_xml(r.text)


SOURCES = {"openalex": OpenAlexSource, "kci": KCISource, "mock": MockSource}


def get_source(name: str | None = None):
    name = (name or os.getenv("PAPER_SOURCE") or "openalex").lower()
    if name not in SOURCES:
        raise ValueError(f"PAPER_SOURCE는 {', '.join(SOURCES)} 중 하나여야 합니다: {name}")
    return SOURCES[name]()
