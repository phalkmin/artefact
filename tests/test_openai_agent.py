import json

from emporio.data import load_store
from emporio.openai_agent import OpenAIAgent
from tests.fakes import FakeOpenAI, chat_text, chat_tool_call

store = load_store()


def test_tool_loop():
    client = FakeOpenAI([chat_tool_call("get_policy", '{"topic": "hours"}'), chat_text("Abrimos às 9h!")])
    messages = []
    assert OpenAIAgent(store, client).reply(messages, "Que horas abre?") == "Abrimos às 9h!"
    assert messages[2]["role"] == "tool" and "09:00" in messages[2]["content"]
    assert client.calls[0]["messages"][0]["role"] == "system"
    assert all(m["role"] != "system" for m in messages)
    assert json.dumps(messages)


def test_invalid_arguments_json():
    client = FakeOpenAI([chat_tool_call("get_policy", "{not json"), chat_text("ok")])
    messages = []
    assert OpenAIAgent(store, client).reply(messages, "x") == "ok"
    assert "error" in json.loads(messages[2]["content"])


def test_tools_converted():
    client = FakeOpenAI([chat_text("oi")])
    OpenAIAgent(store, client).reply([], "oi")
    names = {t["function"]["name"] for t in client.calls[0]["tools"]}
    assert names == {"search_products", "get_order_status", "get_policy"}


def test_provider_extras_on_tool_calls_are_kept():
    # Gemini rejects the next request unless the tool call's thought signature is sent back
    extra = {"extra_content": {"google": {"thought_signature": "abc"}}}
    client = FakeOpenAI([chat_tool_call("get_policy", '{"topic": "hours"}', extra=extra), chat_text("ok")])
    messages = []
    OpenAIAgent(store, client).reply(messages, "x")
    assert messages[1]["tool_calls"][0]["extra_content"] == extra["extra_content"]


def test_request_history_is_bounded_but_transcript_is_not():
    client = FakeOpenAI([chat_text("ok")])
    messages = [
        {"role": "user", "content": "old" * 15000},
        {"role": "assistant", "content": "old answer"},
    ]
    OpenAIAgent(store, client).reply(messages, "new")
    assert client.calls[0]["messages"][1:] == [{"role": "user", "content": "new"}]
    assert messages[:2] == [
        {"role": "user", "content": "old" * 15000},
        {"role": "assistant", "content": "old answer"},
    ]
    assert messages[-1] == {"role": "assistant", "content": "ok"}
