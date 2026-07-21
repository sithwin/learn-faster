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


def test_generate_with_ollama_other_http_error_raises_unavailable(monkeypatch):
    def _urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            "http://localhost:11434/api/generate", 500, "server error", None, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    with pytest.raises(OllamaUnavailable, match="HTTP 500"):
        generate_with_ollama("prompt")
