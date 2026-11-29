"""조항 직접 편집 API. 규정 · 관계 · 의미 검색 색인을 DB에서 읽고 검토 초안과 검토 기록을 DB에 저장한다 (core.store).

영향 분석은 평가한 파이프라인(pipeline.impact_pipeline.run_pipeline)을 그대로 쓴다:
개정 영향 온톨로지 경로 · 개정문 낱말 일치(판단 모델로 거름) + 의미 검색(luna가 고름) → 첫 화면 10개 + 더 보기.
"""

import hashlib
import os
import re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from core import store
from amendment.amend import AmendError, article_edit_amendment, build_changeset
from pipeline.cand_state import found_by
from core.llm import openai_key

ROOT = Path(__file__).resolve().parents[1]
ANSWER_LIMIT = 3   # 검토 문장은 첫 화면 앞 3개만 만든다(응답 시간)
DECIDE_TIMEOUT = 90   # 판단 모델 · luna(60초 × 2) · 검토 문장을 합쳐 브라우저 제한(edit-review.js REVIEW_TIMEOUT_MS)보다 짧게


def _reg(reg_id):
    if not isinstance(reg_id, str) or not reg_id.isascii() or not reg_id.isdecimal():
        raise AmendError("규정을 선택해 주세요.")
    reg = store.regulation(reg_id)
    if reg is None:
        raise AmendError("파싱한 규정을 찾지 못했습니다.")
    return reg


def _version(article):
    return hashlib.sha256(article["text"].encode("utf-8")).hexdigest()


def catalog(reg_id=""):
    if reg_id:
        reg = _reg(reg_id)
        sections = [{"label": "부칙" + (f" ({a['date']})" if a.get("date") else ""), "text": a.get("text", "")}
                    for a in reg.get("addenda", [])]
        sections += [{"label": f"{a['kind']} {a['number']} {a['title']}".strip(), "text": a["text"]}
                     for a in reg.get("appendices", [])]
        return {"name": reg["name"], "preamble": reg.get("preamble") or [],
                "articles": [{k: a[k] for k in ("id", "label", "title", "text", "deleted")} |
                             {"version": _version(a), "chapter": a.get("chapter") or ""} for a in reg["articles"]],
                "sections": sections}
    return {"regulations": [{"id": r["reg_id"], "name": r["name"]} for r in sorted(store.regulation_names(), key=lambda r: r["name"])]}


@lru_cache(maxsize=1)
def rag_backend():
    from pipeline.impact_view import make_rag
    from search.vectors import load_model

    meta = store.index_meta()
    if meta is None:
        raise FileNotFoundError("의미 검색 색인 없음")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    # 판단 모델이 GPU를 쓰면 의미 검색 모델은 CPU로 둔다. 8GB GPU에 둘 다 올리면 판단 단계가 수 분으로 늘어난다
    device = "cpu" if os.environ.get("IMPACT_DECIDE_PYTHON") else None
    encoder = load_model(meta["model"], device)
    encoder.max_seq_length = 512   # 평가와 같다
    return make_rag(encoder, store.PgIndex())


def _candidate(state, ctx, regs):
    node = ctx.nodes.get(state.id, {})
    return {"id": state.id, "regulation": regs.get(node.get("reg"), {}).get("name", ""),
            "label": node.get("label", state.id), "title": node.get("title", ""), "tier": state.tier,
            "group": "규칙 후보" if state.route == "decide" else "의미 검색 후보",
            "paths": found_by(state.paths), "evidence": state.evidence, "answer": state.answer.get("text", ""),
            "text": ctx.unit_text.get(state.id, "")}


def analysis_backends():
    notices = {}

    def optional(name, run, fallback):
        if run is None:
            return None

        def call(*args):
            if name in notices:
                return fallback
            try:
                return run(*args)
            except Exception:
                notices[name] = f"{name} 호출에 실패해 이 단계를 건너뛰었습니다."
                return fallback

        return call

    try:
        rag = optional("의미 검색", rag_backend(), [])
    except FileNotFoundError:
        rag = None
        notices["의미 검색"] = "의미 검색 색인이 없어 이 단계를 건너뛰었습니다."
    except Exception:
        rag = None
        notices["의미 검색"] = "의미 검색 색인이나 임베딩 모델을 불러오지 못했습니다."

    luna = writer = None
    if not openai_key():
        notices["Luna"] = "OPENAI_API_KEY가 설정되지 않아 Luna 선별과 검토 문장 생성을 건너뛰었습니다."
    else:
        try:
            from openai import OpenAI
            from pipeline.luna_rerank import luna_call

            model = "gpt-5.6-luna"
            luna = luna_call(model, timeout=60, attempts=1, max_retries=0)   # 후보 50개를 두 번 묻기 때문에 제한 시간을 길게 둔다
            client = OpenAI(api_key=openai_key(), timeout=8, max_retries=0)

            def writer(prompt):
                response = client.chat.completions.create(
                    model=model, messages=[{"role": "user", "content": prompt}],
                    reasoning_effort="low", max_completion_tokens=600,
                )
                return response.choices[0].message.content or ""
        except Exception:
            notices["Luna"] = "Luna 클라이언트를 준비하지 못했습니다."

    return rag, luna, writer, notices


def submit(body):
    from amendment.change_query import analyze
    from pipeline.decide_runner import subprocess_scorer
    from pipeline.impact_pipeline import run_pipeline
    from pipeline.impact_view import ImpactContext

    try:
        reg = _reg(body.get("reg_id"))
        article = next((a for a in reg["articles"] if a["id"] == body.get("article_id") and not a.get("deleted")), None)
        if article is None:
            raise AmendError("편집할 본문 조항을 선택해 주세요.")
        if body.get("version") != _version(article):
            raise AmendError("현행 원문이 바뀌었습니다. 조항을 다시 불러온 뒤 수정해 주세요.")
        edited = body.get("edited")
        if not isinstance(edited, str):
            raise AmendError("수정 문안을 입력해 주세요.")
        amendment = article_edit_amendment(article, edited, reg=reg)
        cid = f"edit-{uuid4().hex}"
        draft, revised_reg = build_changeset(reg, amendment, cid, title=f"{article['label']} 직접 편집")
        revised = next(a for a in revised_reg["articles"] if a["_origin"] == article["id"])
    except AmendError as exc:
        return {"error": str(exc)}

    regs = store.regulations()
    regs[reg["reg_id"]] = reg
    nodes, edges = store.graph()
    if not nodes:
        return {"error": "조항 검색 메타데이터가 없습니다. scripts/db_load.py로 적재해 주세요."}
    ctx = ImpactContext.from_parts(regs, nodes, edges)
    try:
        rag, luna, writer, notices = analysis_backends()
        cq = analyze(reg, amendment, cid)
        if cq.kind == "분석 실패":
            return {"error": cq.error or "개정문을 분석하지 못했습니다."}
        if rag is not None:   # 의미 검색 색인에는 그래프에 없는 단위(전문 · 항목 등)도 있다. 화면에 못 그리므로 거른다
            search = rag
            rag = lambda q, k: [a for a in search(q, k) if a in ctx.nodes and a in ctx.unit_text]  # noqa: E731
        scorer = subprocess_scorer(ROOT, reg, amendment, cid, timeout=DECIDE_TIMEOUT)
        if scorer is None:
            notices["판단 모델"] = "판단 모델 환경(IMPACT_DECIDE_PYTHON · IMPACT_DECIDE_MODEL)이 없어 규칙 후보를 거르지 않고 모두 표시했습니다."

        def lv(inputs):
            try:
                return scorer(inputs)
            except Exception:
                notices["판단 모델"] = "판단 모델 호출에 실패해 규칙 후보를 거르지 않고 모두 표시했습니다."
                return {}

        def luna_failed(exc):
            notices["Luna"] = "Luna 선별이 제한 시간 안에 완료되지 않았거나 호출에 실패해 검색 순서로 후보를 표시했습니다."

        res = run_pipeline(ctx, regs, reg["reg_id"], amendment, cid, rag=rag, lv=lv if scorer else None,
                           luna=luna, writer=None, on_luna_error=luna_failed)
        if res["error"]:
            return {"error": res["error"]}
        reranked = luna is not None and "Luna" not in notices
        first, more = res["first"], res["more"]
        if reranked and writer and first:
            from pipeline.answer_writer import write_answers

            def write_candidate(candidate):
                write_answers([candidate], amendment, res["change_text"], ctx.nodes, writer)

            with ThreadPoolExecutor(max_workers=3) as pool:
                list(pool.map(write_candidate, first[:ANSWER_LIMIT]))
            if any(s.answer.get("error") for s in first[:ANSWER_LIMIT]):
                notices["검토 문장 생성"] = "일부 검토 문장을 생성하지 못해 후보의 발견 경로와 근거를 표시했습니다."
            elif len(first) + len(more) > ANSWER_LIMIT:
                notices["검토 문장 생성"] = f"상위 {ANSWER_LIMIT}개 후보에만 검토 문장을 생성하며, 나머지 후보는 발견 경로와 근거를 표시합니다."
        shown = first + more
        response = {
            "id": cid, "regulation": reg["name"],
            "article": f"{article['label']} → {revised['label']}" if revised["label"] != article["label"] else article["label"],
            "candidates": [_candidate(s, ctx, regs) for s in shown], "first_n": len(first),
            "options": {"온톨로지 경로": True,
                        "의미 검색": rag is not None and "의미 검색" not in notices,
                        "규칙 판단 모델": scorer is not None and "판단 모델" not in notices,
                        "Luna 리랭킹": reranked, "검토 문장 생성": any(s.answer.get("checked") for s in shown)},
            "notices": list(notices.values()),
        }
    except Exception as exc:
        return {"error": f"영향 분석을 완료하지 못했습니다 ({type(exc).__name__}). 색인과 모델 설정을 확인해 주세요."}
    store.save_draft(draft)
    return response


# ---- 검토 저장 · 검토 내역 -------------------------------------------------------------
# 규정 원문은 건드리지 않는다. 분석할 때 저장한 초안(changeset)에 검토(review, impact)를 하나 더 붙인다.
_CID = re.compile(r"edit-[0-9a-f]{32}")


def _text(value, limit):
    return value[:limit] if isinstance(value, str) else ""


def save_review(body):
    cid = body.get("id")
    if not isinstance(cid, str) or not _CID.fullmatch(cid):
        return {"error": "검토 번호가 올바르지 않습니다."}
    if not store.draft_exists(cid):
        return {"error": "분석 결과를 찾지 못했습니다. 영향 분석을 다시 실행해 주세요."}
    items = body.get("items")
    if not isinstance(items, list) or len(items) > 300:
        return {"error": "저장할 검토 항목이 올바르지 않습니다."}
    clean = [{"id": _text(it.get("id"), 80), "regulation": _text(it.get("regulation"), 100), "label": _text(it.get("label"), 60),
              "title": _text(it.get("title"), 100), "reason": _text(it.get("reason"), 2000), "done": bool(it.get("done")),
              "note": _text(it.get("note"), 500), "badge": _text(it.get("badge"), 100), "quote": _text(it.get("quote"), 600),
              "text": _text(it.get("text"), 3200)} for it in items if isinstance(it, dict)]
    record = {"id": cid, "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "regulation": _text(body.get("regulation"), 100), "article": _text(body.get("article"), 100),
              "before": _text(body.get("before"), 20000), "after": _text(body.get("after"), 20000),
              "total": len(clean), "done": sum(1 for it in clean if it["done"]), "items": clean}
    store.save_review(record)
    return {"ok": True, "saved_at": record["saved_at"], "total": record["total"], "done": record["done"]}


def history(cid=""):
    if cid:
        if not _CID.fullmatch(cid):
            return {"error": "검토 번호가 올바르지 않습니다."}
        return store.review(cid) or {"error": "저장된 검토가 없습니다."}
    return {"items": store.reviews()}


def delete_review(body):
    """저장한 검토만 지운다. 분석 초안(changeset)은 그대로 둔다."""
    cid = body.get("id")
    if not isinstance(cid, str) or not _CID.fullmatch(cid):
        return {"error": "검토 번호가 올바르지 않습니다."}
    if not store.delete_review(cid):
        return {"error": "저장된 검토가 없습니다."}
    return {"ok": True}
