"""NL -> SPARQL tests. These use a fake client and never call the OpenAI API."""
from types import SimpleNamespace

import httpx2
import openai
import pytest

from nl2sparql import (MAX_OUTPUT_TOKENS, MAX_QUESTION_CHARS, NLError, extract_sparql,
                       nl_to_sparql, resolve_api_key)

QUERY = "SELECT ?n WHERE { ?p foaf:name ?n }"


@pytest.mark.parametrize("reply", [
    QUERY,
    f"```sparql\nPREFIX foaf: <http://xmlns.com/foaf/0.1/>\n{QUERY}\n```",
    f"```SPARQL\n{QUERY}\n```",
    f"Here is the query:\n```sparql\n{QUERY}\n```\nHope that helps!",
    f"Sure! Here it is:\n{QUERY}",
    f"```\n{QUERY}",                              # unclosed fence
])
def test_extract_sparql_handles_real_model_replies(reply):
    assert extract_sparql(reply) == QUERY


class FakeClient:
    def __init__(self, reply=QUERY, error=None):
        self.calls = []
        self._reply, self._error = reply, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._reply))])


def test_returns_query_and_caps_output_tokens():
    client = FakeClient()
    assert nl_to_sparql("names?", "sk-test", client=client) == QUERY
    assert client.calls[0]["max_completion_tokens"] == MAX_OUTPUT_TOKENS
    assert client.calls[0]["model"] == "gpt-4o-mini"


def test_schema_goes_into_the_system_prompt():
    client = FakeClient()
    nl_to_sparql("names?", "sk-test", schema="ex:Employee\n  foaf:name text {not a placeholder}", client=client)
    system = client.calls[0]["messages"][0]["content"]
    assert "foaf:name text {not a placeholder}" in system
    assert "{schema}" not in system


@pytest.mark.parametrize("question, key, message", [
    ("", "sk-test", "type a question"),
    ("x" * (MAX_QUESTION_CHARS + 1), "sk-test", "under"),
    ("names?", None, "API key"),
])
def test_rejects_bad_input_without_calling_api(question, key, message):
    client = FakeClient()
    with pytest.raises(NLError, match=message):
        nl_to_sparql(question, key, client=client)
    assert client.calls == []


def _status_error(cls, status):
    request = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")
    return cls("boom", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize("error, message", [
    (_status_error(openai.AuthenticationError, 401), "rejected the API key"),
    (_status_error(openai.RateLimitError, 429), "quota"),
    (_status_error(openai.NotFoundError, 404), "can't use the model"),
])
def test_api_errors_become_friendly_messages_without_the_key(error, message):
    secret = "sk-SECRET-should-never-appear"
    with pytest.raises(NLError, match=message) as excinfo:
        nl_to_sparql("names?", secret, client=FakeClient(error=error))
    assert secret not in str(excinfo.value)


def test_typed_key_wins_over_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env")
    assert resolve_api_key("  sk-typed  ") == "sk-typed"
    assert resolve_api_key("") == "sk-from-env"
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert resolve_api_key(None) is None
