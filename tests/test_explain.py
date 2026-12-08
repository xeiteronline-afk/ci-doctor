from types import SimpleNamespace

import pytest

from ci_doctor.explain import MODEL, ExplainError, explain_failure

GITHUB_TOKEN = "ghp_" + "a1B2" * 9


class FakeClient:
    """Stands in for anthropic.Anthropic: records the request, returns a prepared answer.

    explain_failure calls client.beta.messages.create(...), so the fake has the same
    shape: fake.beta.messages.create. Nothing goes to the network, no API key needed.
    """

    def __init__(self, content, stop_reason="end_turn"):
        self._response = SimpleNamespace(content=content, stop_reason=stop_reason)
        self.request = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.request = kwargs
        return self._response


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def thinking_block():
    return SimpleNamespace(type="thinking", thinking="")


FAILED_LOG = f"step 1 ok\nexport GITHUB_TOKEN={GITHUB_TOKEN}\nERROR: test_login failed"


def sent_text(client: FakeClient) -> str:
    """The user message that was sent to the API."""
    return client.request["messages"][0]["content"]


def test_secret_never_reaches_the_api():
    client = FakeClient([text_block("## What broke\n...")])
    explain_failure(FAILED_LOG, client=client)
    assert GITHUB_TOKEN not in str(client.request)
    assert "GITHUB_TOKEN=***" in sent_text(client)


def test_request_uses_model_fallbacks_and_wraps_log():
    client = FakeClient([text_block("answer")])
    explain_failure(FAILED_LOG, client=client)
    assert client.request["model"] == MODEL
    assert client.request["fallbacks"] == "default"
    assert sent_text(client).startswith("<ci_log>\n")
    assert sent_text(client).endswith("\n</ci_log>")
    assert "ERROR: test_login failed" in sent_text(client)


def test_language_goes_into_system_prompt():
    client = FakeClient([text_block("ответ")])
    explain_failure(FAILED_LOG, client=client, language="Russian")
    assert "Write the answer in Russian." in client.request["system"]


def test_default_language_is_english():
    client = FakeClient([text_block("answer")])
    explain_failure(FAILED_LOG, client=client)
    assert "Write the answer in English." in client.request["system"]


def test_returns_only_text_blocks():
    client = FakeClient([thinking_block(), text_block("## What broke\nThe login test.")])
    assert explain_failure(FAILED_LOG, client=client) == "## What broke\nThe login test."


def test_refusal_raises():
    client = FakeClient([], stop_reason="refusal")
    with pytest.raises(ExplainError):
        explain_failure(FAILED_LOG, client=client)


def test_empty_answer_raises():
    client = FakeClient([thinking_block(), text_block("  ")])
    with pytest.raises(ExplainError):
        explain_failure(FAILED_LOG, client=client)


def test_empty_log_is_not_sent():
    client = FakeClient([text_block("answer")])
    with pytest.raises(ValueError):
        explain_failure("   \n", client=client)
    assert client.request is None
