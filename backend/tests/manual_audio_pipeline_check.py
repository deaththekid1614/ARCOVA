
from pathlib import Path
import json
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"

for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import soundfile as sf

from app.services.media import get_media_root
from app.services.audio_provider import get_audio_provider
from app.services.voice_engine import synthesize_scene_voice


def main():
    lesson_key = "manual_stage5a_integration"
    scene_id = "scene_001"

    narration = (
        "Welcome to ARCOVA. Today we are learning about data science. "
        "Data science combines questions, data, and code "
        "to discover useful patterns."
    )

    provider = get_audio_provider("kokoro")

    print("Provider:", provider.name)
    print("Model:", provider.model)
    print("\nRunning ARCOVA audio orchestration...")

    result = synthesize_scene_voice(
        lesson_key=lesson_key,
        scene_id=scene_id,
        sequence_index=1,
        narration_text=narration,
        language="en",
        provider=provider,
        force_regenerate=True,
    )

    media_root = get_media_root()

    wav_path = media_root / result.voice_asset_key
    mp3_path = media_root / result.playback_asset_key
    timings_path = media_root / result.word_timings_key
    subtitle_path = media_root / result.subtitle_asset_key

    print("\nGENERATED ASSETS")
    for path in (wav_path, mp3_path, timings_path, subtitle_path):
        print(path, "| Exists:", path.is_file())

    assert wav_path.is_file() and wav_path.stat().st_size > 0
    assert mp3_path.is_file() and mp3_path.stat().st_size > 0
    assert timings_path.is_file() and subtitle_path.is_file()

    timing_data = json.loads(timings_path.read_text(encoding="utf-8"))
    words = timing_data.get("words", [])
    qa_flags = timing_data.get("qa_flags", [])

    print("\nWAV DETAILS")
    print(sf.info(str(wav_path)))

    print("\nPIPELINE RESULT")
    print("Provider:", result.provider)
    print("Duration:", result.duration_ms, "ms")
    print("Words:", result.words_count)
    print("QA flags:", qa_flags)
    print("Cached:", result.cached)

    assert result.provider == "kokoro"
    assert result.duration_ms > 0
    assert len(words) > 0
    assert "word_timings_fallback_proportional" not in qa_flags

    print("\nSUBTITLE PREVIEW")
    print(subtitle_path.read_text(encoding="utf-8")[:500])

    print("\nTESTING CACHE...")

    cached_result = synthesize_scene_voice(
        lesson_key=lesson_key,
        scene_id=scene_id,
        sequence_index=1,
        narration_text=narration,
        language="en",
        provider=provider,
    )

    assert cached_result.cached is True
    assert cached_result.cache_key == result.cache_key

    print("Cache hit:", cached_result.cached)
    print("\nSUCCESS: ARCOVA audio pipeline passed.")


if __name__ == "__main__":
    main()
