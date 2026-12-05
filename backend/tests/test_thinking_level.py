"""AI-19: the Shopper tool loop sends the configured Gemini thinking level (no network)."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from google.genai import types

from daraji_backend.agent import llm as llm_mod
from daraji_backend.agent.llm import GeminiLLM


class CapturingModels:
    def __init__(self):
        self.configs: list = []

    async def generate_content(self, *, model, contents, config):
        self.configs.append(config)
        part = types.Part(text="კარგი")
        return NS(candidates=[NS(content=types.Content(role="model", parts=[part]), finish_reason=NS(name="STOP"))])


async def _chat_config(monkeypatch, level):
    settings = NS(LLM_CHAT_THINKING=level) if level is not None else NS()
    monkeypatch.setattr(llm_mod, "settings", settings)
    llm = GeminiLLM(model="gemini-test", api_key="k", retry_delay=0, timeout=5)
    models = CapturingModels()
    llm._client = NS(aio=NS(models=models))
    await llm.chat(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    return models.configs[-1]


@pytest.mark.parametrize(
    ("level", "expected"),
    [("low", types.ThinkingLevel.LOW), ("minimal", types.ThinkingLevel.MINIMAL),
     ("medium", types.ThinkingLevel.MEDIUM), ("HIGH", types.ThinkingLevel.HIGH)],
)  # fmt: skip
async def test_chat_sends_the_configured_thinking_level(monkeypatch, level, expected):
    config = await _chat_config(monkeypatch, level)
    assert config.thinking_config is not None and config.thinking_config.thinking_level == expected


async def test_default_without_the_setting_is_low(monkeypatch):
    config = await _chat_config(monkeypatch, None)
    assert config.thinking_config.thinking_level == types.ThinkingLevel.LOW


@pytest.mark.parametrize("level", ["", "  "])
async def test_empty_level_omits_thinking_config(monkeypatch, level):
    config = await _chat_config(monkeypatch, level)
    assert config.thinking_config is None
