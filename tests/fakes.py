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
