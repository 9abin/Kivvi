"""인용 간선의 상태 분류와 출발 · 도착 노드 ID. 지식 그래프(kg)가 쓴다."""

from __future__ import annotations


SUSPECT = {"missing_article", "missing_item", "missing_chapter", "missing_appendix", "deleted_target",
           "title_mismatch", "name_mismatch", "unknown_regulation"}
SKIP = {"addendum_history"}
LAW_STATUS = {"law_pending", "external_rule"}


def src_node(e: dict) -> str:
    """간선의 출발 노드 ID (항·호 ID를 조 ID로 올린다. 별표·별지는 그대로)."""
    return e["src"].rsplit("-", 3)[0] if e["src_kind"] in ("본문", "부칙") else e["src"]


def target_node(e: dict) -> str:
    """간선의 도착 노드 ID. 법령 조문은 「법령명 제N조」."""
    if e["status"] in LAW_STATUS:
        ref = e.get("target_ref") or {}
        return e["target_doc"] + (f" 제{ref['jo']}조" + (f"의{ref['br']}" if ref.get("br") else "") if ref.get("jo") else "")
    return e.get("target_id") or e.get("target_reg") or e.get("target_doc") or ""
