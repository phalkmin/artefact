"""Fake API clients so agent tests never hit the network."""

from types import SimpleNamespace


class Block(SimpleNamespace):
    def model_dump(self, **kwargs):
        return dict(vars(self))


def text_response(text, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[Block(type="text", text=text)])


def tool_use_response(name, args, id="tool_1"):
    return SimpleNamespace(stop_reason="tool_use", content=[Block(type="tool_use", id=id, name=name, input=args)])


class FakeClaude:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        # copy messages: the agent mutates the list after the call
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


def chat_text(text):
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=text, tool_calls=None))])


class ToolCall(SimpleNamespace):
    def model_dump(self, **kwargs):
        return {"id": self.id, "type": self.type, "function": vars(self.function), **self.extra}


def chat_tool_call(name, arguments, id="call_1", extra=None):
    call = ToolCall(id=id, type="function", function=SimpleNamespace(name=name, arguments=arguments), extra=extra or {})
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason="tool_calls", message=SimpleNamespace(content=None, tool_calls=[call]))])


class FakeOpenAI:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)
