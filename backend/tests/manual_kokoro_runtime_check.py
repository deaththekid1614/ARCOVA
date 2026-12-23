
from pathlib import Path
from tempfile import gettempdir
import sys

# Add the ARCOVA project root to Python's import path.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import soundfile as sf

from ai_pipeline.voice_engine.kokoro_provider import KokoroTTS


def main():
    output_path = Path(gettempdir()) / "arcova_kokoro_test.wav"

    engine = KokoroTTS(
        lang_code="a",
        voice="af_heart",
        speed=1.0,
        device="cpu",
        sample_rate=24000,
    )

    narration = (
        "Welcome to ARCOVA. Today we are learning about data science. "
        "Data science combines questions, data, and code "
        "to discover useful patterns."
    )

    print("Generating Kokoro speech...")

    result = engine.synthesize(narration, output_path)

    print("\nSYNTHESIS RESULT")
    print(result)

    print("\nAUDIO DETAILS")
    print(sf.info(str(output_path)))

    assert output_path.is_file(), "WAV file was not created."

    audio_info = sf.info(str(output_path))
    assert audio_info.duration > 0, "Generated audio is empty."

    print("\nSUCCESS: Kokoro generated an audio file.")
    print("Audio location:", output_path)


if __name__ == "__main__":
    main()
