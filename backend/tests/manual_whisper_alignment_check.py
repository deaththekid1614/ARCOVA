
from pathlib import Path
import sys
import json

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"

for path in (PROJECT_ROOT, BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.config import settings
from ai_pipeline.voice_engine.whisper_aligner import WhisperAligner


def main():
    audio_path = Path(r"D:\Temp\arcova_kokoro_test.wav")

    if not audio_path.is_file():
        raise FileNotFoundError(
            f"Kokoro test audio not found: {audio_path}"
        )

    print("Loading Whisper...")
    print("Model:", settings.WHISPER_MODEL_SIZE)
    print("Device:", settings.WHISPER_DEVICE)
    print("Compute type:", settings.WHISPER_COMPUTE_TYPE)

    aligner = WhisperAligner(
        model_size=settings.WHISPER_MODEL_SIZE,
        device=settings.WHISPER_DEVICE,
        compute_type=settings.WHISPER_COMPUTE_TYPE,
    )

    print("\nAligning speech with individual words...")

    result = aligner.align(
        audio_path,
        language="en",
    )

    print("\nWHISPER RESULT")
    print(json.dumps(result, indent=2, ensure_ascii=False))

    words = result.get("words", [])

    if not words:
        raise RuntimeError("Whisper did not return any word timings.")

    print("\nFIRST FIVE WORDS")
    for word in words[:5]:
        print(word)

    print("\nSUCCESS: Whisper generated word-level timestamps.")
    print("Total words:", len(words))


if __name__ == "__main__":
    main()
