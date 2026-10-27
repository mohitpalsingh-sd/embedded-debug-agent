"""The hosted client must never send sampling parameters (removed from Anthropic's SDK and API)."""
import sys
import types

from agent.llm.anthropic_client import AnthropicClient


class _Resp:
    def __init__(self):
        self.content = [types.SimpleNamespace(type="thinking", thinking="…"), types.SimpleNamespace(type="text", text='{"ok": 1}')]
        self.usage = types.SimpleNamespace(input_tokens=1200, output_tokens=900)


def _install_fake_sdk(monkeypatch, calls):
    class FakeMessages:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _Resp()

    class FakeAnthropic:
        def __init__(self):
            self.messages = FakeMessages()

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=FakeAnthropic))


def test_no_sampling_parameters_and_token_floor(monkeypatch):
    calls = []
    _install_fake_sdk(monkeypatch, calls)
    r = AnthropicClient("claude-sonnet-5-5", temperature=0.7).complete("sys", "user")
    sent = calls[0]
    assert not {"temperature", "top_p", "top_k"} & sent.keys()
    assert sent["max_tokens"] >= 8000 and "output_config" not in sent
    assert r.text == '{"ok": 1}' and (r.input_tokens, r.output_tokens) == (1200, 900)   # thinking block skipped


def test_effort_is_sent_only_when_set(monkeypatch):
    calls = []
    _install_fake_sdk(monkeypatch, calls)
    AnthropicClient("claude-sonnet-5-5", effort="low", min_max_tokens=4000).complete("sys", "user", max_tokens=1500)
    assert calls[0]["output_config"] == {"effort": "low"} and calls[0]["max_tokens"] == 4000
