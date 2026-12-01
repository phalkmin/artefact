from emporio import cli
from emporio.agent import ClaudeAgent
from emporio.data import load_store
from tests.fakes import FakeClaude, text_response


def test_save_load_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "CONVERSATIONS_DIR", tmp_path)
    msgs = [{"role": "user", "content": "oi"}]
    cli.save("abc", "openai", msgs)
    assert cli.load("abc") == ("openai", msgs)


def test_markdown_shows_tool_calls_not_results():
    msgs = [
        {"role": "user", "content": "Que horas abre?"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "get_policy", "input": {"topic": "hours"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "SECRET"}]},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Às 9h!"}]},
    ]
    md = cli.to_markdown(msgs)
    assert "**Cliente:** Que horas abre?" in md and 'get_policy({"topic": "hours"})' in md
    assert "**Assistente:** Às 9h!" in md and "SECRET" not in md


def test_markdown_openai_format():
    msgs = [
        {"role": "user", "content": "Que horas abre?"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "get_policy", "arguments": '{"topic": "hours"}'}}]},
        {"role": "tool", "tool_call_id": "1", "content": "SECRET"},
        {"role": "assistant", "content": "Às 9h!"},
    ]
    md = cli.to_markdown(msgs)
    assert 'get_policy({"topic": "hours"})' in md and "**Assistente:** Às 9h!" in md and "SECRET" not in md


def test_resumed_history_is_sent_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "CONVERSATIONS_DIR", tmp_path)
    history = [
        {"role": "user", "content": "oi"},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "sig"}, {"type": "text", "text": "Olá!"}]},
    ]
    cli.save("abc", "anthropic", history)
    _, messages = cli.load("abc")
    client = FakeClaude([text_response("Claro!")])
    ClaudeAgent(load_store(), client).reply(messages, "e o endereço?")
    assert client.calls[0]["messages"][:2] == history


class BrokenAgent:
    def reply(self, messages, text):
        messages.append({"role": "user", "content": text})
        messages.append({"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "x", "input": {}}]})
        raise RuntimeError("network down")


def test_failed_turn_is_rolled_back():
    messages = [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "Olá!"}]
    assert cli.turn(BrokenAgent(), messages, "e aí?").startswith("[erro")
    assert messages == [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "Olá!"}]
