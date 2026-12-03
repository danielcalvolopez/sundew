import copy
import itertools
from types import SimpleNamespace

from anthropic.types.beta import BetaMessage, BetaTextBlock, BetaToolUseBlock, BetaUsage

_ids = itertools.count()


def tool(name: str, **args) -> BetaToolUseBlock:
    return BetaToolUseBlock(id=f"toolu_{next(_ids)}", type="tool_use", name=name, input=args)


def reply(*blocks, stop_reason: str | None = None, input_tokens: int = 1000, output_tokens: int = 100,
          cache_read: int = 0) -> BetaMessage:
    content = [BetaTextBlock(type="text", text=b) if isinstance(b, str) else b for b in blocks]
    if stop_reason is None:
        stop_reason = "tool_use" if any(isinstance(b, BetaToolUseBlock) for b in content) else "end_turn"
    return BetaMessage(
        id=f"msg_{next(_ids)}", type="message", role="assistant", model="claude-haiku-5-5", content=content,
        stop_reason=stop_reason, usage=BetaUsage(input_tokens=input_tokens, output_tokens=output_tokens,
                                                cache_read_input_tokens=cache_read),
    )


class FakeAnthropic:
    """Scripted stand-in for anthropic.Anthropic. Records every request's kwargs in .calls."""

    def __init__(self, script=(), parsed=()):
        self.script = list(script)
        self.parsed = list(parsed)
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.messages = SimpleNamespace(parse=self._parse)

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))  # the loop mutates its message list after the call
        if not self.script:
            return reply(tool("finish", summary="script exhausted"))
        item = self.script.pop(0)
        if callable(item):
            item = item(kwargs)
        if isinstance(item, Exception):
            raise item
        return item

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        item = self.parsed.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, SimpleNamespace):  # a full response, e.g. a refusal
            return item
        return SimpleNamespace(parsed_output=item, stop_reason="end_turn",
                               usage=BetaUsage(input_tokens=500, output_tokens=50))
