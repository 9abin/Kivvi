"""후보 state: 후보 하나가 파이프라인을 지나며 쌓는 기록.

  states = build_states(cands)          # 수집 결과 -> state. 출처(source)와 경로(route)를 코드가 고정한다
  s.source  = "rule" | "rag"             # 어디서 찾았나
  s.route   = "decide" | "luna"          # 다음에 누가 거르나: 규칙 = 판단 모델, RAG = luna
  s.rerank / s.evidence / s.answer       # 각 단계가 자기 칸만 채운다. 칸마다 누가 채웠는지(by)를 남긴다

원칙
- source · paths · route는 코드만 쓴다. LLM은 읽기만 한다.
- 할 일은 state 칸을 보고 코드가 정한다. LLM에게 「이 후보를 다룰지」 묻지 않는다.
- LLM이 쓴 인용은 원문 대조를 통과해야 quote_verified=True가 되고, 통과한 것만 다음 단계로 넘어간다.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

RAG_PATHS = ("RAG", "RAG_NEW")

# 경로 이름 -> 사람이 읽는 「어떻게 찾았나」 (리랭커 입력 · 화면용 사실. 단계 · 점수는 넣지 않는다)
FOUND_BY = {
    "CITES_in": "고쳐지는 조를 번호로 인용함",
    "CITES_internal": "함께 번호가 바뀌는 다른 조를 번호로 인용함",
    "USES_TERM": "정의가 바뀌는 용어를 씀",
    "TERM_CORE": "정의가 바뀌는 용어의 핵심 부분이 나옴",
    "PHRASE": "개정으로 새로 들어간 말이 나옴",
    "OLD_PHRASE": "개정으로 빠지는 말이 나옴",
    "MENTIONS_TITLE": "고쳐지는 조의 제목이 본문에 나옴",
    "CO_CITE": "고쳐지는 조가 인용하는 조를 함께 인용함",
    "CITE_MENTION": "고쳐지는 조가 인용하는 조의 제목을 언급함",
    "CO_MENTION": "고쳐지는 조와 같은 조 제목을 언급함",
    "DELETED_TERM": "개정으로 빠지는 낱말이 나옴",
    "CITES_CHAPTER_in": "고쳐지는 조가 속한 장 · 절을 인용함",
    "CITES_out": "고쳐지는 조가 이 조를 번호로 인용함",
    "CITES_REG": "고쳐지는 규정을 이름으로 가리킴",
    "MENTIONS_TITLE_out": "고쳐지는 조가 이 조의 제목을 언급함",
    "MENTIONS_STEM": "고쳐지는 조의 제도 이름이 본문에 나옴",
    "MENTIONS_FORM": "고쳐지는 조가 이 서식을 언급함",
    "SAME_VALUE": "같은 값(금액 · 기간 등)을 정함",
    "SAME_TITLE": "다른 규정에 같은 제목의 조가 있음",
    "SHARED_ATTACH": "같은 별표 · 서식을 함께 씀",
    "MENTIONS_ORG": "고쳐지는 조에 나오는 조직 이름이 함께 나옴",
    "ALIAS": "같은 대상의 다른 표기(이름 · 약칭)가 나옴",
    "CITES_DOC_NAME": "이름이 바뀌는 문서를 인용하거나 그 문서의 첫 조임",
    "RAG": "의미 검색으로 찾음",
    "RAG_NEW": "의미 검색으로 찾음",
}


def path_base(p: str) -> str:
    return p.split(":")[0]


def source_of(paths: list[str]) -> str:
    """규칙 경로가 하나라도 있으면 rule (근거가 코드로 확실). 아니면 RAG."""
    return "rule" if any(path_base(p) not in RAG_PATHS for p in paths) else "rag"


ROUTE = {"rule": "decide", "rag": "luna"}


def found_by(paths: list[str]) -> list[str]:
    return list(dict.fromkeys(FOUND_BY.get(path_base(p), f"경로 {path_base(p)}") for p in paths))


@dataclass
class CandState:
    id: str
    source: str
    route: str
    paths: list[str]
    tier: str
    order: int                                            # 수집 순서 (0부터). 같은 출처 안의 검색 순위로 쓴다
    rerank: dict = field(default_factory=dict)            # {"by", "kept", "rank", "score"?, "relation"?}
    evidence: dict = field(default_factory=dict)          # {"by", "cause", "effect", "quote", "quote_verified", "source_quote", "reason"}
    answer: dict = field(default_factory=dict)            # {"by", "text", "checked"}
    log: list[str] = field(default_factory=list)          # 단계 기록 (사람이 추적용)

    def to_dict(self) -> dict:
        return asdict(self)


def build_states(cands: list) -> list[CandState]:
    """collect.Candidate 목록 -> state 목록. 순서는 그대로."""
    out = []
    for i, c in enumerate(cands):
        src = source_of(c.paths)
        s = CandState(id=c.id, source=src, route=ROUTE[src], paths=list(c.paths), tier=c.tier, order=i)
        s.log.append(f"수집: {src} ({', '.join(dict.fromkeys(path_base(p) for p in c.paths))})")
        out.append(s)
    return out


def by_route(states: list[CandState], route: str) -> list[CandState]:
    return [s for s in states if s.route == route]
