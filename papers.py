"""논문 데이터의 공통 모양(Paper)과 가짜(mock) 데이터.

모든 데이터 소스 어댑터(sources.py)는 이 Paper 목록을 돌려줍니다.
키가 없거나 인터넷 없이 시험할 때는 mock_search가 같은 모양의 가짜 논문을 돌려줍니다.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field


@dataclass
class Paper:
    id: str
    title: str
    authors: list[str] = field(default_factory=list)
    publisher: str = ""
    publication: str = ""
    year: str = ""
    url: str = ""
    abstract: str = ""  # 공개 API가 초록 본문을 주지 않으면 빈 값
    is_mock: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _text(el: ET.Element | None, *paths: str) -> str:
    if el is None:
        return ""
    for p in paths:
        found = el.find(p)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def parse_paper_xml(xml_text: str) -> list[Paper]:
    """논문 목록 XML에서 Paper 목록을 뽑습니다. 태그 이름이 조금 달라도 버티도록 여러 후보를 봅니다."""
    root = ET.fromstring(xml_text)
    papers: list[Paper] = []
    for i, item in enumerate(root.iter("item")):
        authors = [
            (a.findtext("name") or a.text or "").strip()
            for a in item.iter("author")
        ]
        yymm = _text(item, "issue/yymm", "yymm", "pub_date")
        papers.append(
            Paper(
                id=_text(item, "id", "node_id") or f"mock-{i + 1}",
                title=_text(item, "title"),
                authors=[a for a in authors if a],
                publisher=_text(item, "publisher/name", "publisher"),
                publication=_text(item, "publication/name", "publication"),
                year=yymm[:4],
                url=_text(item, "link_url", "linkUrl", "url"),
                abstract=_text(item, "abstract", "abstract_ko", "abstracts/abstract"),
            )
        )
    return papers


# ---------------- 가짜(mock) 응답 ----------------
# 실제 논문이 아닙니다. 형식 확인용으로 지어낸 데이터이며, 화면에도 [가짜 데이터]로 표시됩니다.

MOCK_XML = """<?xml version="1.0" encoding="UTF-8"?>
<root><result><items>
<item><id>MOCK-001</id><title>소상공인의 AI 기술 도입 장벽에 관한 탐색적 연구</title>
 <authors><author><name>가상저자A</name></author><author><name>가상저자B</name></author></authors>
 <publisher><name>가상 소상공인학회</name></publisher><publication><name>가상 중소기업연구</name></publication>
 <issue><yymm>2025.06</yymm></issue><link_url>https://example.invalid/mock/001</link_url>
 <abstract>소상공인 300명 설문에서 AI 도입을 막는 요인으로 비용 부담, 활용 방법을 모름, 효과 불확실성이 상위로 나타났다고 가정한 예시 초록이다.</abstract></item>
<item><id>MOCK-002</id><title>외식업 자영업자의 디지털 전환 인식과 교육 수요</title>
 <authors><author><name>가상저자C</name></author></authors>
 <publisher><name>가상 외식경영학회</name></publisher><publication><name>가상 외식경영연구</name></publication>
 <issue><yymm>2024.11</yymm></issue><link_url>https://example.invalid/mock/002</link_url>
 <abstract>외식업 자영업자 인터뷰를 바탕으로 디지털 도구 사용 시간 부족과 교육 접근성이 전환의 걸림돌이라고 정리한 예시 초록이다.</abstract></item>
<item><id>MOCK-003</id><title>중소기업 AI 도입 의사결정 요인: 기술·조직·환경 관점</title>
 <authors><author><name>가상저자D</name></author><author><name>가상저자E</name></author></authors>
 <publisher><name>가상 경영정보학회</name></publisher><publication><name>가상 경영정보연구</name></publication>
 <issue><yymm>2025.02</yymm></issue><link_url>https://example.invalid/mock/003</link_url>
 <abstract>기술·조직·환경(TOE) 틀로 중소기업의 AI 도입 요인을 분석해 경영자 인식과 내부 인력 부족이 핵심 변수라고 본 예시 초록이다.</abstract></item>
<item><id>MOCK-004</id><title>소상공인 정책자금과 스마트상점 지원사업의 효과 분석</title>
 <authors><author><name>가상저자F</name></author></authors>
 <publisher><name>가상 정책학회</name></publisher><publication><name>가상 정책분석</name></publication>
 <issue><yymm>2023.09</yymm></issue><link_url>https://example.invalid/mock/004</link_url>
 <abstract>스마트상점 지원사업 참여 점포와 비참여 점포를 비교해 지원 후에도 활용이 이어지지 않는 문제를 다룬 예시 초록이다.</abstract></item>
<item><id>MOCK-005</id><title>생성형 AI 챗봇의 고객 응대 품질 평가</title>
 <authors><author><name>가상저자G</name></author></authors>
 <publisher><name>가상 서비스경영학회</name></publisher><publication><name>가상 서비스연구</name></publication>
 <issue><yymm>2025.08</yymm></issue><link_url>https://example.invalid/mock/005</link_url>
 <abstract>생성형 AI 챗봇의 응답 정확도와 고객 만족도를 측정한 예시 초록이다.</abstract></item>
<item><id>MOCK-006</id><title>제조 현장 스마트팩토리 도입의 인력 요인</title>
 <authors><author><name>가상저자H</name></author></authors>
 <publisher><name>가상 산업공학회</name></publisher><publication><name>가상 산업공학연구</name></publication>
 <issue><yymm>2022.12</yymm></issue><link_url>https://example.invalid/mock/006</link_url>
 <abstract>스마트팩토리 도입 과정에서 현장 인력의 숙련도와 교육 체계가 성과를 가른다고 본 예시 초록이다.</abstract></item>
</items></result></root>"""

_STOP = {"찾아줘", "찾아", "근거", "알려줘", "관련", "논문", "자료", "대한", "있는", "해줘", "좀"}


def _keywords(query: str) -> list[str]:
    words = re.findall(r"[가-힣A-Za-z0-9]+", query)
    out = []
    for w in words:
        w = re.sub(r"(은|는|이|가|을|를|의|에|에서|과|와|로|으로)$", "", w)
        if len(w) >= 2 and w not in _STOP:
            out.append(w)
    return out


def mock_search(query: str, count: int = 10) -> list[Paper]:
    papers = parse_paper_xml(MOCK_XML)
    kws = _keywords(query)

    def score(p: Paper) -> int:
        hay = f"{p.title} {p.abstract}"
        return sum(hay.count(k) for k in kws)

    ranked = sorted((p for p in papers if score(p) > 0), key=score, reverse=True)
    for p in ranked:
        p.is_mock = True
    return ranked[:count]
