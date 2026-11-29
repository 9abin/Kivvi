"""OpenAI API 키 읽기와 답변 문장을 쓰는 모델 호출."""

from __future__ import annotations

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def openai_key() -> str:
    """환경 변수 OPENAI_API_KEY, 없으면 .env의 값. 둘 다 없으면 빈 문자열."""
    value = os.environ.get("OPENAI_API_KEY")
    if value is None and ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            name, sep, rest = line.partition("=")
            if sep and name.strip() == "OPENAI_API_KEY":
                value = rest
    return (value or "").strip().strip("\"'")


def api_chat(model: str, messages: list[dict], timeout: int = 180, max_tokens: int = 3000) -> str:
    """보내는 것은 공개 규정 문장과 개정 내용뿐."""
    from openai import OpenAI

    c = OpenAI(api_key=openai_key(), timeout=max(timeout, 120))
    r = c.chat.completions.create(model=model, messages=messages, reasoning_effort="low", max_completion_tokens=max_tokens)
    return r.choices[0].message.content or ""
