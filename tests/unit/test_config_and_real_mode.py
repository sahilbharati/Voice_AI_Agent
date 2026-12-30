"""Config .env loading + Real-mode (LangChain) extraction path, with a fake LLM.

The fake stands in for ChatGoogleGenerativeAI so the LangChain structured-output
code path is exercised without a real API key. The live Gemini call itself can
only be verified with a real key.
"""
import os
import sys
import types

from voice_agent.agents.detail import DetailExtraction, real_extract
from voice_agent.config import get_settings


def test_settings_load_dotenv(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("LLM_MODE=real\nGEMINI_API_KEY=test-key-123\n", encoding="utf-8")
    monkeypatch.delenv("LLM_MODE", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    import voice_agent.config as config_module
    monkeypatch.setattr(config_module, "ENV_FILE", tmp_path / ".env")
    try:
        settings = get_settings()
        assert settings.llm_mode == "real"
        assert settings.gemini_api_key == "test-key-123"
    finally:
        os.environ.pop("LLM_MODE", None)
        os.environ.pop("GEMINI_API_KEY", None)


def _fake_google_genai(llm_instance):
    module = types.ModuleType("langchain_google_genai")
    module.ChatGoogleGenerativeAI = lambda **kwargs: llm_instance
    return module


def test_real_extract_uses_langchain_structured_output(monkeypatch):
    expected = DetailExtraction(appliance="washing machine", problem="Washing machine not draining",
                                landmark="near station", preferred_slot_raw="tomorrow morning",
                                time_window="morning", urgency="normal", confidence=0.9)

    class FakeLLM:
        def with_structured_output(self, schema):
            assert schema is DetailExtraction
            return self

        def invoke(self, messages):
            assert "problem:" in messages[0].content
            return expected

    monkeypatch.setitem(sys.modules, "langchain_google_genai", _fake_google_genai(FakeLLM()))
    result = real_extract({"problem": "My fridge is not cooling", "landmark": "near station",
                           "slot": "tomorrow morning"}, api_key="test", model="fake-model")
    assert result.appliance == "washing_machine"  # canonicalised from "washing machine"
    assert result.problem == expected.problem


def test_real_extract_falls_back_to_mock_on_failure(monkeypatch):
    class BrokenLLM:
        def with_structured_output(self, schema):
            return self

        def invoke(self, messages):
            raise RuntimeError("no network / bad key")

    monkeypatch.setitem(sys.modules, "langchain_google_genai", _fake_google_genai(BrokenLLM()))
    result = real_extract({"problem": "My fridge is not cooling", "landmark": "near station",
                           "slot": "tomorrow morning"}, api_key="bad", model="fake-model")
    assert result.appliance == "refrigerator"  # Mock parser fallback still returns sane JSON
    assert result.confidence > 0.8
