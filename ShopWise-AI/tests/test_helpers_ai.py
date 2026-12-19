"""Tests for CSV export safety, secrets handling and AI error handling (no real network calls)."""
import httpx
import pandas as pd
import pytest

from utils import ai, helpers


def test_csv_export_neutralises_formulas_and_keeps_numbers():
    df = pd.DataFrame({"name": ["=HYPERLINK(\"http://x\")", "+cmd", "@SUM(A1)", "Normal", "-5% Soap"],
                       "price": [1.5, -2.0, 3, 4, 5]})
    text = helpers.df_to_csv_bytes(df).decode("utf-8-sig")
    lines = text.splitlines()[1:]
    assert lines[0].startswith("\"'=HYPERLINK") and lines[1].startswith("'+cmd") and lines[2].startswith("'@SUM")
    assert lines[3].startswith("Normal")
    assert ",-2.0" in lines[1]  # real negative numbers are untouched


def test_csv_export_has_bom_for_excel_and_urdu():
    data = helpers.df_to_csv_bytes(pd.DataFrame({"نام": ["چاول"]}))
    assert data.startswith(b"\xef\xbb\xbf") and "چاول" in data.decode("utf-8")


def test_api_key_comes_from_environment_not_code(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert ai.get_api_key() is None
    monkeypatch.setenv("GROQ_API_KEY", "  abc123  ")
    assert ai.get_api_key() == "abc123"


def test_no_key_raises_friendly_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ai.AIError, match="No Groq API key"):
        ai.ask_assistant([{"role": "user", "content": "hi"}], "data", "m", "English")


def _error(status: int):
    import groq

    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(status, request=request, json={"error": {"message": "x"}})
    classes = {401: groq.AuthenticationError, 429: groq.RateLimitError, 404: groq.NotFoundError,
               500: groq.InternalServerError}
    return classes[status]("x", response=response, body=None)


class FakeClient:
    def __init__(self, exc=None, text="OK answer"):
        self.exc, self.text, self.calls = exc, text, []
        outer = self

        class Completions:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                if outer.exc:
                    raise outer.exc
                msg = type("M", (), {"content": outer.text})
                return type("R", (), {"choices": [type("C", (), {"message": msg})]})

        self.chat = type("Chat", (), {"completions": Completions()})


@pytest.mark.parametrize("status,expected", [(401, "rejected"), (429, "limit"), (404, "not available"),
                                             (500, "error")])
def test_groq_errors_become_friendly_messages(monkeypatch, status, expected):
    monkeypatch.setattr(ai, "_client", lambda: FakeClient(exc=_error(status)))
    with pytest.raises(ai.AIError, match=expected):
        ai.ask_assistant([{"role": "user", "content": "hi"}], "data", "some-model", "English")


def test_connection_error_is_friendly(monkeypatch):
    import groq

    exc = groq.APIConnectionError(request=httpx.Request("POST", "https://api.groq.com"))
    monkeypatch.setattr(ai, "_client", lambda: FakeClient(exc=exc))
    with pytest.raises(ai.AIError, match="internet"):
        ai.test_connection("m")


def test_assistant_prompt_is_grounded_in_data_and_language(monkeypatch):
    client = FakeClient(text="Roman Urdu jawab")
    monkeypatch.setattr(ai, "_client", lambda: client)
    out = ai.ask_assistant([{"role": "user", "content": "stock?"}], "Low-stock products: Rice (1/5)", "m", "Roman Urdu")
    system = client.calls[0]["messages"][0]["content"]
    assert out == "Roman Urdu jawab"
    assert "Rice (1/5)" in system and "Never invent numbers" in system and "Roman Urdu" in system


def test_marketing_prompt_forbids_invented_claims(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(ai, "_client", lambda: client)
    ai.generate_marketing("Cake", "2 lb", ["A product description"], "Urdu", "m", "Friendly", "PKR 1,500")
    system, user = (m["content"] for m in client.calls[0]["messages"])
    assert "Do NOT invent" in system and "Urdu script" in system
    assert "Cake" in user and "PKR 1,500" in user


def test_empty_ai_answer_is_an_error(monkeypatch):
    monkeypatch.setattr(ai, "_client", lambda: FakeClient(text="   "))
    with pytest.raises(ai.AIError, match="empty"):
        ai.test_connection("m")
