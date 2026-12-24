# ARCOVA Stage 5A Handoff

## Voice Synthesis and Word-Level Subtitle Alignment

**Project:** ARCOVA\
**Stage:** 5A\
**Status:** Implemented and manually verified\
**Environment:** Windows, Python 3.11.9, project virtual environment\
**Repository root:** `E:\IDE\ARCOVA`\
**Backend virtual environment:** `E:\IDE\ARCOVA\backend\.venv`

**Repository handoff refresh:** 24 December 2026

> Current repository check: Stage 5A is integrated into the generation
> pipeline. The backend configuration default and the root `.env` both select
> Kokoro. A recent 30-page Module 2 pipeline run generated speech, subtitles,
> word timings, and assembled lesson videos for all 58 scenes across 6
> lessons. Audio QA recorded 522 checks with zero failures. The overall job
> used the deterministic lesson-planning fallback; this does not change the
> Stage 5A audio result, but it means this run does not verify AI Lesson
> Director planning.

------------------------------------------------------------------------

## 1. Stage 5A objective

Stage 5A establishes the real speech-generation and speech-alignment
foundation for ARCOVA's lesson-video pipeline.

For an individual lesson scene, the audio pipeline must:

1.  Receive the scene's narration and voice settings.
2.  Generate actual spoken audio.
3.  Save a WAV master and an MP3 delivery copy.
4.  Align the generated speech to individual words.
5.  Save word-level timing metadata.
6.  Generate WebVTT subtitles from those timings.
7.  Reuse cached output when the same scene is requested again.
8.  Report quality issues rather than silently pretending that
    placeholder audio is real speech.

**Result:** The manual Stage 5A integration test passed. Kokoro
generated speech, Whisper produced word-level timestamps, ARCOVA created
all expected audio and subtitle assets, the QA flag list was empty, and
a second run hit the cache.

## 2. Verified runtime environment

The following environment details were confirmed during Stage 5A
testing:

  Component                  Verified configuration
  -------------------------- ---------------------------------------------------
  Operating system           Windows
  Python                     3.11.9
  Virtual environment        `E:\IDE\ARCOVA\backend\.venv`
  PyTorch                    2.16.0+cpu
  CUDA                       Not available to the current PyTorch installation
  Kokoro                     0.9.4
  faster-whisper             1.2.1
  soundfile                  0.14.0
  Speech generation device   CPU
  Whisper device             CPU
  Whisper compute type       `int8`
  Whisper model              `base`
  Audio sample rate          24,000 Hz
  Audio channels             Mono

The machine used for this development has an Intel Core i7-8750H, 16 GB
RAM and an NVIDIA GTX 1050 Ti with 4 GB VRAM. The tested PyTorch
environment is CPU-only, so Stage 5A was verified on CPU.

## 3. Stage 5A components

### 3.1 Audio provider abstraction

**File:** `backend/app/services/audio_provider.py`

This module provides a provider-independent interface for scene speech
synthesis.

Important structures:

-   `AudioProviderError`: runtime error for provider failures.
-   `WordTiming`: represents a word and its start/end times in
    milliseconds.
-   `VoiceSynthesisResult`: carries provider/model information, audio
    duration, sample rate, channel count, word timings and optional
    metadata.
-   `AudioProvider`: abstract provider interface.
-   `LocalSynthAudioProvider`: local placeholder/test provider. It
    creates a tone, not natural speech, and must not be treated as
    production narration.
-   `KokoroAudioProvider`: real local Kokoro speech provider.
-   `HostedTtsAudioProvider`: currently a placeholder and not
    implemented.
-   `get_audio_provider(...)`: selects a provider using the ARCOVA
    settings.

The common provider method is:

``` python
synthesize_scene(
    *,
    narration_text: str,
    voice_profile: str,
    target_duration_ms: int | None = None,
    speed: float = 1.0,
    master_wav_path: Path | None = None
) -> VoiceSynthesisResult
```

The abstraction allows ARCOVA's orchestration layer to use a speech
provider without being tightly coupled to Kokoro.

### 3.2 Kokoro speech engine

**File:** `ai_pipeline/voice_engine/kokoro_provider.py`

The Kokoro wrapper:

-   Loads the Kokoro pipeline lazily.
-   Uses the `KPipeline` implementation from the installed `kokoro`
    package.
-   Accepts narration text, output path, voice and speech speed.
-   Collects generated audio chunks.
-   Combines the chunks into one audio waveform.
-   Writes the resulting WAV file using `soundfile`.
-   Returns audio metadata, including duration, sample rate, channels,
    voice, language code and byte size.

Verified settings used in the manual test:

  Setting         Value
  --------------- ----------------------
  Model           `hexgrad/Kokoro-82M`
  Voice           `af_heart`
  Language code   `a`
  Speed           `1.0`
  Sample rate     `24000` Hz
  Device          CPU

Kokoro generated a real speech WAV file successfully.

### 3.3 Whisper word-level alignment

**File:** `ai_pipeline/voice_engine/whisper_aligner.py`

The Whisper wrapper:

-   Loads `faster-whisper` lazily.
-   Transcribes the generated audio.
-   Requests word-level timestamps.
-   Converts the word start/end times into milliseconds.
-   Returns duration, detected language, word count and individual word
    timing records.

Verified configuration:

  Setting           Value
  ----------------- ----------
  Model             `base`
  Device            `cpu`
  Compute type      `int8`
  Word timestamps   Enabled
  VAD filter        Disabled
  Beam size         `1`

Whisper successfully returned 21 word timing records for the
10.325-second test speech.

### 3.4 ARCOVA audio orchestration

**File:** `backend/app/services/voice_engine.py`

The existing orchestration layer connects the provider, alignment,
timing metadata, subtitle generation and cache.

The implementation exercised by the manual integration test performs
these operations:

1.  Validates the scene narration and synthesis inputs.
2.  Selects the configured audio provider.
3.  Builds a deterministic cache key using the scene/lesson details,
    contract version, narration, voice profile, speed, provider, model
    and output format.
4.  Generates the scene's master WAV audio through the provider.
5.  Uses provider timings when available.
6.  When provider timings are absent, attempts Whisper word-level
    alignment.
7.  Uses proportional timing only as a fallback if alignment cannot be
    obtained, and records QA flags for that fallback.
8.  Writes timing metadata as JSON.
9.  Generates a WebVTT subtitle file.
10. Produces an MP3 delivery copy.
11. Returns generated asset information and QA metadata.
12. Reuses valid cached assets on subsequent identical requests.

The manual test confirmed the Kokoro-to-Whisper path, not merely the
fallback path.

## 4. Generated asset layout

The orchestration test generated these assets for the manual lesson key
`manual_stage5a_integration` and scene `scene_001`:

  -------------------------------------------------------------------------------------------------------------
  Asset                               Path
  ----------------------------------- -------------------------------------------------------------------------
  Master WAV                          `backend/media/audio/manual_stage5a_integration/scene_001.wav`

  MP3 copy                            `backend/media/audio/manual_stage5a_integration/scene_001.mp3`

  Word timings JSON                   `backend/media/audio/manual_stage5a_integration/scene_001.timings.json`

  WebVTT subtitles                    `backend/media/subtitles/manual_stage5a_integration/scene_001.vtt`
  -------------------------------------------------------------------------------------------------------------

The WAV master was verified as:

-   24,000 Hz
-   Mono
-   10.325 seconds
-   WAV container
-   16-bit PCM

The manual test also confirmed that each expected asset existed after
generation.

## 5. Manual verification scripts

These are manual smoke/integration checks created and run during Stage
5A. They are separate from the automated pytest suite.

### 5.1 Kokoro runtime check

**File:** `backend/tests/manual_kokoro_runtime_check.py`

Run from the repository root with the backend virtual environment
active:

``` powershell
python backend\tests\manual_kokoro_runtime_check.py
```

Verified result:

-   Kokoro loaded.
-   Speech synthesis completed.
-   A WAV file was created at `D:\Temp\arcova_kokoro_test.wav`.
-   Audio metadata reported 24,000 Hz, mono and 10.325 seconds.
-   The script printed: `SUCCESS: Kokoro generated an audio file.`

### 5.2 Whisper alignment check

**File:** `backend/tests/manual_whisper_alignment_check.py`

Run:

``` powershell
python backend\tests\manual_whisper_alignment_check.py
```

Verified result:

-   Whisper model `base` loaded on CPU using `int8`.
-   Audio duration reported as 10,325 ms.
-   Language detected as English.
-   Word count reported as 21.
-   Individual words had start/end timestamps in milliseconds.
-   The script printed:
    `SUCCESS: Whisper generated word-level timestamps.`

### 5.3 Full ARCOVA audio-pipeline check

**File:** `backend/tests/manual_audio_pipeline_check.py`

Run:

``` powershell
python backend\tests\manual_audio_pipeline_check.py
```

Verified output:

``` text
Provider: kokoro
Model: kokoro-82M
Running ARCOVA audio orchestration...

GENERATED ASSETS
...scene_001.wav | Exists: True
...scene_001.mp3 | Exists: True
...scene_001.timings.json | Exists: True
...scene_001.vtt | Exists: True

WAV DETAILS: 24000 Hz mono, duration 10.325s, WAV PCM 16-bit

PIPELINE RESULT
Provider: kokoro
Duration: 10325 ms
Words: 21
QA flags: []
Cached: False

SUBTITLE PREVIEW
WEBVTT
1
00:00:00.000 --> 00:00:03.600
Welcome to ARCOVA. Today we are learning about
2
00:00:03.600 --> 00:00:07.680
data science. Data science combines questions, data, and
3
00:00:07.680 --> 00:00:10.325
code to discover useful patterns.

TESTING CACHE...
Cache hit: True
SUCCESS: ARCOVA audio pipeline passed.
```

**Important verification:** The first integration run generated the
assets (`Cached: False`). The second request reused the generated result
(`Cache hit: True`).

## 6. Stage 5A acceptance checklist

  Requirement                                                    Result
  -------------------------------------------------------------- --------
  Kokoro loads successfully                                      PASS
  Real speech is generated                                       PASS
  WAV master is written                                          PASS
  MP3 copy is written                                            PASS
  Whisper loads successfully                                     PASS
  Word-level timestamps are returned                             PASS
  Timing JSON is written                                         PASS
  WebVTT subtitles are written                                   PASS
  ARCOVA orchestration connects synthesis and alignment          PASS
  No QA flags in the successful Kokoro/Whisper integration run   PASS
  Repeated request uses cache                                    PASS

**Stage 5A manual verification status: PASS.**

## 7. Warnings observed

The following warnings appeared during successful runs:

-   Hugging Face Hub warned that requests were unauthenticated.
-   Kokoro/PyTorch emitted an LSTM dropout configuration warning.
-   PyTorch emitted a `weight_norm` deprecation warning.
-   Kokoro logged that it was defaulting to the `hexgrad/Kokoro-82M`
    repository.

These warnings did not stop synthesis or alignment. The integration test
completed successfully with no QA flags.

The Hugging Face warning is an authentication/rate-limit notice, not a
speech-generation failure. No Hugging Face token was required for the
successful test.

## 8. Configuration notes

The configuration values observed in the project include:

  Setting                   Observed default/value
  ------------------------- ------------------------
  `AI_VOICE_PROVIDER`       `kokoro`
  `VOICE_DEFAULT_MODEL`     `local-synth-v1`
  `VOICE_DEFAULT_PROFILE`   `alby_default`
  `AUDIO_SAMPLE_RATE`       `24000`
  `AUDIO_CHANNELS`          `1`
  `AUDIO_CACHE_ENABLED`     `true`
  `AUDIO_OUTPUT_FORMAT`     `mp3`
  `AUDIO_MP3_BITRATE`       `128k`
  `KOKORO_REPO_ID`          `hexgrad/Kokoro-82M`
  `KOKORO_LANG_CODE`        `a`
  `KOKORO_VOICE`            `af_heart`
  `KOKORO_SPEED`            `1.0`
  `KOKORO_DEVICE`           `cpu`
  `WHISPER_MODEL_SIZE`      `base`
  `WHISPER_DEVICE`          `cpu`
  `WHISPER_COMPUTE_TYPE`    `int8`

**Current configuration:** `backend/app/config.py` defaults
`AI_VOICE_PROVIDER` to `kokoro`. The repository root `.env` also sets it to
`kokoro`. The current Kokoro settings are model `hexgrad/Kokoro-82M`, voice
`af_heart`, language code `a`, speed `1.0`, and CPU device. Do not include or
copy secret values from `.env` into handoff files.

### 8.1 Latest full-pipeline confirmation

The latest local Module 2 generation run recorded the following Stage 5A
results in the job's persisted metadata:

- Provider: `kokoro`.
- Six lessons and 58 scenes were generated.
- Total narration duration: 615,175 ms.
- Audio QA: 522 checks, zero failed checks.
- Every scene had audio, visual, subtitle, and word-timing assets; all six
  lessons assembled successfully.
- The pipeline's `real_speech_and_aligned_subtitles` quality check passed.

This confirms Stage 5A works in a complete module generation run for this
sample. It does not establish quality for every subject, language, or upload.
The planning method is tracked separately: this specific run used the
deterministic fallback rather than a successful AI Lesson Director plan.

## 9. What Stage 5A proves, and what it does not prove

### Proven

-   ARCOVA can synthesize a scene's narration into real speech using
    local Kokoro.
-   ARCOVA can align that generated speech to individual words using
    Whisper.
-   ARCOVA can create WAV, MP3, timing JSON and WebVTT assets.
-   The existing audio orchestration can connect these operations.
-   The tested path produced no QA flags.
-   The tested path has working cache reuse.

### Not yet proven by the Stage 5A manual tests

-   The Developer Portal upload action invokes this pipeline
    automatically.
-   A complete uploaded course module is transformed into lesson scenes
    and sent to the voice engine.
-   The final assembled lesson video contains the generated voice and
    subtitles.
-   The Developer Portal review/publish flow publishes the result.
-   The Student Portal displays and plays the published lesson.
-   The application-wide default configuration selects Kokoro for every
    relevant request.
-   Speech quality and subtitle accuracy have been evaluated across many
    real course modules, languages, accents or long lessons.

Stage 5A is a verified audio-engine milestone. It is not, by itself,
proof that the complete portal-to-student workflow is finished.

## 10. Known constraints and implementation guidance

-   The successful local setup is CPU-based. Long lessons may take time
    to synthesize and align.
-   The current Whisper `base` model is a practical starting point.
    Accuracy and speed should be evaluated on representative course
    material before changing model size.
-   Keep the WAV as the high-quality master asset. Use the MP3 as a
    delivery copy where appropriate.
-   Keep word timings as structured data. Later subtitle styling or
    scene synchronization should use these timings rather than
    estimating from text length.
-   Keep provider selection behind the existing provider abstraction.
-   Preserve deterministic caching. Changes to narration, voice, speed,
    provider, model or contract version should produce a different cache
    key.
-   Do not treat `LocalSynthAudioProvider` tone output as real
    narration.
-   Do not treat proportional timing fallback as equivalent to Whisper
    alignment. Retain its QA warning/flag.
-   Do not replace or redesign working Stage 5A components without a
    specific integration or test reason.

## 11. Next stage: Stage 5B

The next planned milestone is **Stage 5B: AI Lesson Director**.

Its job is to turn extracted course content into a structured,
source-grounded lesson plan that the downstream pipeline can process. It
should define scene order, narration and visual instructions while
respecting the existing scene contract.

Stage 5B should:

1.  Inspect the current lesson planner and scene contract before
    editing.
2.  Preserve the existing scene IDs, sequence indices and contract
    fields.
3.  Produce structured, validated output rather than arbitrary free-form
    text.
4.  Ground narration in the uploaded course material and retain source
    references.
5.  Generate visual instructions/specifications for the later visual
    engine.
6.  Avoid generating executable code from model output.
7.  Keep the existing Stage 5A voice engine reusable without changing
    its interface unnecessarily.

Do not start Stage 5C visuals or Stage 5D final video assembly by
assuming those stages are already complete. Build and verify each stage
against the current repository.

## 12. Final handoff summary

**Stage 5A is complete at the manual integration-test level.**

The verified path is:

``` text
Scene narration
      |
      v
ARCOVA audio orchestration
      |
      v
Kokoro 82M speech synthesis
      |
      +----> WAV master
      |
      +----> MP3 copy
      |
      v
Whisper word-level alignment
      |
      +----> Word timings JSON
      |
      +----> WebVTT subtitles
      |
      v
QA metadata + cache
```

The end-to-end manual test passed with:

-   Provider: `kokoro`
-   Model: `kokoro-82M`
-   Duration: `10,325 ms`
-   Word count: `21`
-   QA flags: `[]`
-   Cache hit on second run: `True`

**Next action:** Stage 5B is present in the repository. Continue Stage 5B
work from its own handoff and verify its AI provider behavior separately;
keep the Stage 5A Kokoro and word-alignment path intact.

------------------------------------------------------------------------

*Prepared as a development handoff from the Stage 5A implementation and
test results recorded in this project conversation. Paths and
configuration values should be rechecked against the live repository
before making further code changes.*
