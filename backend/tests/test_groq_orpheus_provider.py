from __future__ import annotations

import io
import wave

from app.config import settings
from app.services.audio_provider import (
    GroqOrpheusAudioProvider,
    _split_orpheus_input,
    get_groq_api_settings,
)


def _wav_bytes(frames: int = 2400) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x01\x00" * frames)
    return buffer.getvalue()


def test_orpheus_text_chunks_respect_provider_limit():
    text = " ".join(["clear narration sentence." for _ in range(30)])
    chunks = _split_orpheus_input(text)

    assert len(chunks) > 1
    assert all(len(chunk) <= 180 for chunk in chunks)
    assert " ".join(chunks) == text


def test_groq_key_can_be_shared_with_configured_groq_text_provider(monkeypatch):
    monkeypatch.setattr(settings, "AI_VOICE_API_KEY", None)
    monkeypatch.setattr(settings, "AI_TEXT_API_KEY", "test-groq-key")
    monkeypatch.setattr(
        settings,
        "AI_TEXT_API_BASE_URL",
        "https://api.groq.com/openai/v1",
    )

    assert get_groq_api_settings() == (
        "test-groq-key",
        "https://api.groq.com/openai/v1",
    )


def test_orpheus_provider_combines_wav_chunks(monkeypatch, tmp_path):
    class FakeResponse:
        content = _wav_bytes()

        @staticmethod
        def raise_for_status():
            return None

    class FakeClient:
        def __init__(self, timeout):
            self.requests = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def post(self, url, *, headers, json):
            self.requests.append(json["input"])
            return FakeResponse()

    monkeypatch.setattr("app.services.audio_provider.httpx.Client", FakeClient)
    monkeypatch.setattr(settings, "AI_VOICE_API_KEY", "test-groq-key")
    monkeypatch.setattr(settings, "AI_VOICE_API_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "GROQ_TTS_MODEL", "canopylabs/orpheus-v1-english")
    monkeypatch.setattr(settings, "GROQ_TTS_VOICE", "daniel")

    output = tmp_path / "scene.wav"
    result = GroqOrpheusAudioProvider().synthesize_scene(
        narration_text="A clear first sentence. " + "important lesson words " * 18,
        voice_profile="alby_default",
        master_wav_path=output,
    )

    assert result.provider == "groq_orpheus"
    assert result.duration_ms > 0
    assert output.is_file() and output.stat().st_size > 44
    with wave.open(str(output), "rb") as wav:
        assert wav.getframerate() == 24000
        assert wav.getnframes() > 2400
