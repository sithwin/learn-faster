import json
import urllib.error
import urllib.request

import pytest

from learn import OllamaUnavailable, generate_with_ollama


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_generate_with_ollama_returns_response_text(monkeypatch):
    def _urlopen(request, timeout=None):
        return _FakeHttpResponse({"response": "Ollama says hi."})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    assert generate_with_ollama("prompt") == "Ollama says hi."


def test_generate_with_ollama_sends_default_model_and_prompt(monkeypatch):
    captured = {}

    def _urlopen(request, timeout=None):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeHttpResponse({"response": "ok"})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    generate_with_ollama("hello world")
    assert captured["body"] == {
        "model": "llama3.1:8b",
        "prompt": "hello world",
        "stream": False,
    }
    assert captured["timeout"] == 300


def test_generate_with_ollama_uses_env_model_override(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "mistral")
    captured = {}

    def _urlopen(request, timeout=None):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeHttpResponse({"response": "ok"})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    generate_with_ollama("prompt")
    assert captured["body"]["model"] == "mistral"


def test_generate_with_ollama_connection_refused_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match="ollama serve"):
        generate_with_ollama("prompt")


def test_generate_with_ollama_model_not_found_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            "http://localhost:11434/api/generate", 404, "not found", None, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match=r"ollama pull llama3\.1:8b"):
        generate_with_ollama("prompt")


def test_generate_with_ollama_missing_response_key_raises_unavailable(monkeypatch):
    class _MissingResponseKeyResponse:
        def read(self):
            return b'{"error": "model crashed"}'

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _urlopen(request, timeout=None):
        return _MissingResponseKeyResponse()

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable):
        generate_with_ollama("prompt")


def test_generate_with_ollama_other_http_error_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            "http://localhost:11434/api/generate", 500, "server error", None, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match="HTTP 500"):
        generate_with_ollama("prompt")


from google.genai import errors as genai_errors

from learn import LearnError, generate_guide


class _FakeGeminiResponse:
    def __init__(self, text):
        self.text = text


class _FakeGeminiModels:
    def __init__(self, responses):
        self._responses = list(responses)

    def generate_content(self, model, contents):
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return _FakeGeminiResponse(item)


class _FakeGenaiClient:
    def __init__(self, responses):
        self.models = _FakeGeminiModels(responses)


def test_generate_guide_returns_gemini_text_when_gemini_succeeds(monkeypatch):
    monkeypatch.setattr(
        "learn.genai.Client",
        lambda api_key: _FakeGenaiClient(["# Guide\n\nContent."]),
    )
    assert generate_guide("transcript", "Title", "key") == "# Guide\n\nContent."


def test_generate_guide_falls_back_to_ollama_on_gemini_429(monkeypatch):
    monkeypatch.setattr(
        "learn.genai.Client",
        lambda api_key: _FakeGenaiClient(
            [genai_errors.APIError(429, {"error": {"message": "quota"}})]
        ),
    )

    def _urlopen(request, timeout=None):
        return _FakeHttpResponse({"response": "Local guide text."})

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    assert generate_guide("transcript", "Title", "key") == "Local guide text."


def test_generate_guide_raises_combined_error_when_both_fail(monkeypatch):
    monkeypatch.setattr(
        "learn.genai.Client",
        lambda api_key: _FakeGenaiClient([RuntimeError("network down")]),
    )

    def _urlopen(request, timeout=None):
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(LearnError) as excinfo:
        generate_guide("transcript", "Title", "key")
    assert "network down" in str(excinfo.value)
    assert "ollama serve" in str(excinfo.value)
