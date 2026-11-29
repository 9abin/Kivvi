"""OpenAI 키 읽기 (core.llm.openai_key): 환경 변수가 .env보다 앞선다."""
import pytest

from core import llm


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text('# 설명\nOTHER=1\nOPENAI_API_KEY = "from-file"\n', encoding="utf-8")
    monkeypatch.setattr(llm, "ENV_FILE", path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    return path


def test_reads_the_key_from_the_env_file_without_quotes(env_file):
    assert llm.openai_key() == "from-file"


def test_environment_variable_wins_even_when_empty(env_file, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", " from-env ")
    assert llm.openai_key() == "from-env"
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert llm.openai_key() == ""


def test_missing_file_and_variable_give_empty_key(env_file):
    env_file.unlink()
    assert llm.openai_key() == ""
