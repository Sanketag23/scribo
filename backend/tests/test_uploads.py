"""Tests for the web-upload pipeline helpers and endpoints."""

from unittest.mock import MagicMock

import pytest

from scribo.gemini_utils import generate_with_fallback, is_transient_error
from scribo.jobs import slugify
from scribo.pipeline.synthesis.prompts import build_transcript_synthesis_prompt


def test_slugify():
    assert slugify("Intro to Transformers!") == "intro_to_transformers"
    assert slugify("   ") == "lecture"
    assert len(slugify("x" * 100, 24)) <= 24


def test_prompt_includes_slides_when_given():
    prompt = build_transcript_synthesis_prompt("[00:01] hello", slides_text="[Slide: Page 1]\nKernel")
    assert "--- SLIDES START ---" in prompt
    assert "[Slide N]" in prompt
    assert "Kernel" in prompt


def test_prompt_without_slides_unchanged():
    prompt = build_transcript_synthesis_prompt("[00:01] hello")
    assert "SLIDES" not in prompt


def test_transient_error_detection():
    assert is_transient_error(Exception("503 UNAVAILABLE"))
    assert is_transient_error(Exception("429 RESOURCE_EXHAUSTED"))
    assert not is_transient_error(Exception("400 INVALID_ARGUMENT"))


def test_generate_falls_back_on_overload(monkeypatch):
    monkeypatch.setattr("scribo.gemini_utils.time.sleep", lambda *_: None)
    client = MagicMock()
    calls = []

    def fake_generate(model, contents, config):
        calls.append(model)
        if model == "primary":
            raise Exception("503 UNAVAILABLE")
        return "ok"

    client.models.generate_content.side_effect = fake_generate
    assert generate_with_fallback(client, "primary", "hi", fallback_model="lite") == "ok"
    assert calls == ["primary", "primary", "lite"]


def test_generate_raises_non_transient_immediately():
    client = MagicMock()
    client.models.generate_content.side_effect = Exception("400 INVALID_ARGUMENT")
    with pytest.raises(Exception, match="400"):
        generate_with_fallback(client, "primary", "hi", fallback_model="lite")
    assert client.models.generate_content.call_count == 1


def test_upload_rejects_unsupported_file_type(monkeypatch):
    from fastapi.testclient import TestClient
    import api.main as main

    monkeypatch.setattr(main.settings, "GEMINI_API_KEY", "test-key")
    client = TestClient(main.app)
    resp = client.post(
        "/upload",
        files={"file": ("notes.txt", b"not audio", "text/plain")},
        data={"title": "Test"},
    )
    assert resp.status_code == 400
    assert "Unsupported" in resp.json()["detail"]
