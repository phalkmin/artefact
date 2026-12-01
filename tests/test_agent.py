import json
from datetime import datetime

import pytest

from emporio.agent import (
    FALLBACK_TEXT,
    MODEL,
    REFUSAL_TEXT,
    ClaudeAgent,
    bounded_history,
    build_system_prompt,
    select_provider,
)
from emporio.data import load_store
from tests.fakes import FakeClaude, text_response, tool_use_response

store = load_store()


def test_tool_loop_runs_tool_and_returns_text():
    client = FakeClaude([tool_use_response("get_policy", {"topic": "hours"}), text_response("Abrimos às 9h!")])
    messages = []
    assert ClaudeAgent(store, client).reply(messages, "Que horas abre?") == "Abrimos às 9h!"
    tool_result = messages[2]["content"][0]
    assert tool_result["type"] == "tool_result" and "09:00" in tool_result["content"]
    assert json.dumps(messages)  # serializable


def test_bad_tool_call_does_not_crash():
    client = FakeClaude([tool_use_response("nope", {}), text_response("ok")])
    assert ClaudeAgent(store, client).reply([], "oi") == "ok"


def test_refusal_returns_friendly_text():
    client = FakeClaude([text_response("", stop_reason="refusal")])
    assert ClaudeAgent(store, client).reply([], "x") == REFUSAL_TEXT


def test_step_limit():
    client = FakeClaude([tool_use_response("get_policy", {"topic": "hours"})] * 20)
    assert ClaudeAgent(store, client).reply([], "x") == FALLBACK_TEXT


def test_request_shape():
    client = FakeClaude([text_response("oi")])
    ClaudeAgent(store, client).reply([], "oi")
    kw = client.calls[0]
    assert kw["model"] == MODEL and kw["output_config"] == {"effort": "low"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]


def test_system_prompt_has_date_and_rules():
    p = build_system_prompt(datetime(2026, 12, 1, 10, 30))
    assert "01/12/2026" in p and "terça-feira" in p and "(67) 3341-4444" in p


@pytest.mark.parametrize("env,expected", [
    ({"ANTHROPIC_API_KEY": "x"}, "anthropic"),
    ({"LLM_API_KEY": "x"}, "openai"),
    ({"ANTHROPIC_API_KEY": "x", "LLM_API_KEY": "y"}, "anthropic"),
    ({"ANTHROPIC_API_KEY": "x", "LLM_PROVIDER": "openai"}, "openai"),
])
def test_select_provider(env, expected):
    assert select_provider(env) == expected


def test_select_provider_without_keys():
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        select_provider({})


def test_return_window_only_for_delivered_orders():
    p = build_system_prompt(datetime(2026, 12, 1, 10, 30))
    assert 'status "delivered"' in p and '"shipped"' in p


def test_bounded_history_drops_oldest_interactions_without_mutating_transcript():
    messages = [
        {"role": "user", "content": "old" * 100},
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "recent question"},
        {"role": "assistant", "content": "recent answer"},
        {"role": "user", "content": "current question"},
    ]
    original = list(messages)
    result = bounded_history(messages, max_chars=220)
    assert result == messages[2:]
    assert result is not messages
    assert messages == original


def test_bounded_history_keeps_current_tool_exchange_intact():
    messages = [
        {"role": "user", "content": "old" * 1000},
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "current question"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "get_policy", "input": {"topic": "hours"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "hours"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "done"}]},
    ]
    assert bounded_history(messages, max_chars=500) == messages[2:]


def test_bounded_history_always_keeps_current_interaction():
    messages = [{"role": "user", "content": "current"}]
    assert bounded_history(messages, max_chars=1) == messages


def test_request_history_is_bounded_but_transcript_is_not():
    client = FakeClaude([text_response("ok")])
    messages = [
        {"role": "user", "content": "old" * 15000},
        {"role": "assistant", "content": [{"type": "text", "text": "old answer"}]},
    ]
    ClaudeAgent(store, client).reply(messages, "new")
    assert client.calls[0]["messages"] == [{"role": "user", "content": "new"}]
    assert messages[:2] == [
        {"role": "user", "content": "old" * 15000},
        {"role": "assistant", "content": [{"type": "text", "text": "old answer"}]},
    ]
    assert messages[-1]["content"] == [{"type": "text", "text": "ok"}]
