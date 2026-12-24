# ARCOVA Stage 5 Handoff

**Refreshed:** 24 December 2026  
**Repository:** `E:\IDE\ARCOVA`  
**Backend environment:** `backend\.venv`  
**Scope:** Stage 5A through Stage 5F, current implementation and verification status

## Executive summary

Stage 5 has a working audio-to-video generation path and has processed one
30-page PDF into a six-lesson draft. The run produced 58 scenes with Kokoro
speech, aligned timing/subtitle assets, progressive 2D visuals, and assembled
lesson videos. All persisted quality checks passed and the job reached
`awaiting_review`.

**Stage 5 is not complete end to end yet.** The full Module 2 run used the
deterministic lesson-planning fallback. It did not use a successful AI Lesson
Director plan. The configured Groq-compatible text provider returned request
errors during live planning. The course remains a draft awaiting human review;
approval, publishing, and student playback of this generated course have not
been verified in this handoff.

The tested visual renderer creates animated 2D motion graphics from structured
scene specs. It is not an external text-to-video model and does not produce
photorealistic video. The current Module 2 draft used fallback visual specs
derived from narration, so the animated clips exist but their concept planning
was not AI-directed.

## Stage 5 status

| Area | Status | Evidence and limits |
|---|---|---|
| **5A — Real speech and word alignment** | Implemented and verified | Kokoro speech, word timings, subtitles, cache, and audio QA. Module 2 run: 522 audio QA checks, zero failures. |
| **5B — AI Lesson Director** | Implemented, live provider path not verified successfully | Schemas, source-reference validation, provider adapter, repair/fallback, persistence and tests exist. The Module 2 run records `used_ai=false`, `used_fallback=true`. |
| **5C — Visual generation** | Implemented and rendered | Pillow plus FFmpeg progressive 2D scene clips; manual render and frame-difference check passed. The full-module run assembled visuals for all 58 scenes. |
| **5D — Subtitles and assembly** | Implemented and exercised | Per-scene audio/video/subtitle/timing assets and six assembled lesson videos were present in the Module 2 draft. |
| **5E — QA and review workflow** | Automated checks passed; human review remains | All recorded quality checks passed and the job reached `awaiting_review`. The draft has not been approved or published. |
| **5F — Production hardening and speed** | Partial | Caching, retry paths, telemetry and storage abstractions exist. The local CPU run took about 13m46s of pipeline build time, excluding queue wait. It is not yet fast for a full module. |

## What the generation pipeline does

```text
PDF / DOCX / PPTX upload
        -> extraction with page/slide references
        -> Lesson Director, or deterministic fallback
        -> ordered lessons and scene narration
        -> Kokoro speech + word alignment + subtitles
        -> progressive 2D scene rendering
        -> FFmpeg scene and lesson assembly
        -> automated QA
        -> Developer Ops review
        -> approve/publish -> Student Portal
```

The upload and pipeline support is built around existing Stage 3 ingestion and
Stage 4 media/voice code. Lesson audio is the timing authority during assembly;
the visual duration is extended or trimmed to fit the narration policy.

## Stage 5A — Speech, alignment, subtitles

### Implementation

- `backend/app/services/audio_provider.py` provides provider selection and
  result/error contracts. Kokoro is selected by the current application
  configuration. Local synth remains a deterministic tone provider for
  isolated tests and must not be represented as real speech.
- `ai_pipeline/voice_engine/kokoro_provider.py` wraps local Kokoro 82M.
- `backend/app/services/voice_engine.py` synthesizes/cache-checks scene audio,
  normalizes timings, writes timing JSON, creates WebVTT, and makes an MP3
  playback copy.
- Word alignment can use the configured Whisper path. The local
  `faster-whisper` base/int8 CPU path was manually verified; the current `auto`
  configuration can use Groq Whisper when the configured Groq key/base URL are
  available.
- `backend/app/services/audio_qa.py` checks generated audio and timing assets.

### Verified manual run

The recorded manual check used `backend/tests/manual_audio_pipeline_check.py`
and reported Kokoro / `kokoro-82M`, 10,325 ms speech, 21 word timings, WAV,
MP3, timing JSON and VTT output, no QA flags, and a cache hit on a repeated
request. Separate scripts are present for Kokoro runtime and Whisper alignment:

```powershell
python backend\tests\manual_kokoro_runtime_check.py
python backend\tests\manual_whisper_alignment_check.py
python backend\tests\manual_audio_pipeline_check.py
```

The earlier manual handoff recorded successful runs of all three scripts.
These commands were not rerun while preparing this consolidated handoff.

### Current configuration

- `AI_VOICE_PROVIDER=kokoro`
- Kokoro model: `hexgrad/Kokoro-82M`
- Voice: `af_heart`; language code: `a`; speed: `1.0`
- Runtime device: CPU; output: 24 kHz mono
- Local alignment model: faster-whisper `base`, CPU, `int8`
- Alignment provider: `auto`

Keep `.env` secrets out of documentation and source control. Do not enable
Orpheus unless its provider terms have been accepted by the account owner.
Kokoro does not require an additional API key.

## Stage 5B — AI Lesson Director

### Implemented pieces

- `backend/app/services/text_provider.py`: HTTPX OpenAI-compatible provider,
  JSON response mode, configured retries and typed provider errors.
- `backend/app/services/lesson_director.py`: extracts bounded source sections,
  builds grouped lesson requests, validates provider output, checks source
  references, performs a limited repair attempt, and falls back to the
  existing deterministic planner.
- `backend/app/services/lesson_plan_schema.py` and
  `scene_validation.py`: structured lesson, scene, assessment and visual
  specification validation.
- `lesson_planning_orchestrator.py`, `lesson_plan_adapter.py`,
  `lesson_planning_payload.py` and `lesson_director_metadata.py`: compatibility
  mapping, pipeline integration and metadata conversion.
- The pipeline persists scene director metadata. Student scene serialization
  exposes the additive metadata field. Developer job details expose quality,
  telemetry and planning status.
- Migration file:
  `backend/alembic/versions/6c016bce0be4_add_lesson_scene_director_metadata.py`.
- Test files include `backend/tests/test_lesson_director_provider.py`.

### Current live-provider result and blocker

Configured text provider at the time of the run:

- Provider type: `openai-compatible`
- Base: Groq OpenAI-compatible endpoint
- Model: `openai/gpt-oss-120b`
- Existing Groq key is loaded from local environment configuration; its value
  is intentionally not recorded here.

For Module 2, one small direct provider check returned a valid structured
lesson, but the complete multi-group pipeline did not finish with an AI plan.
The saved job metadata says:

```text
lesson_director.used_ai = false
lesson_director.used_fallback = true
lesson_director_metadata_available = false
```

During subsequent live planning diagnostics, Groq returned HTTP 400 and HTTP
429 responses. Therefore, the generated Module 2 lesson titles and scenes came
from deterministic planning; this run does not demonstrate that the AI
Director understood all module concepts. An additional key has not been shown
to be the fix. First diagnose request validation, response length, provider
limits and error reporting, then rerun a small live plan and only regenerate
the module after that plan validates.

The API key must never be pasted into handoffs, console output, reports or
chat. If it was exposed outside the local secret file, rotate it at the
provider.

## Stage 5C — 2D visual renderer

- `backend/app/services/visual_engine.py` validates declarative visual specs,
  creates progressive frame sequences with Pillow, and encodes scene MP4s
  using FFmpeg.
- Renderer fingerprint is `pillow-ffmpeg-progressive-v2`. Content-based
  visual caching is implemented. Unsafe paths and invalid visual specs are
  rejected.
- The renderer draws concept titles/descriptions/elements and progressively
  reveals scene content with a visible progress indicator; diagram/flowchart
  elements can show directional movement.
- A manual single-scene render produced valid 1280x720 H.264 media at the
  requested duration. Frame hashes at sampled times differed, showing the
  clip changes over time. The FFmpeg invocation was updated to use
  `-fps_mode cfr` for the installed FFmpeg version.
- Relevant tests are in `backend/tests/test_stage5_visual_engine.py`.

This is generated motion-graphic output from the app's renderer. It is not a
third-party generative video model. Visual quality depends on the scene
specification; when the Lesson Director falls back, the visual spec is also a
fallback derived from narration.

## Stage 5D — Assembly and synchronization

- `backend/app/services/assembly.py` combines scene visual and audio tracks,
  creates lesson audio/subtitle outputs, and checks media durations with
  FFmpeg/ffprobe when available.
- `backend/app/services/generation_pipeline.py` runs planning, per-scene
  speech/visual rendering, QA and assembly, then saves provider and timing
  telemetry.
- Narration duration is authoritative. The assembler extends a shorter visual
  and trims a longer assembled visual to narration duration; it does not
  truncate narration.
- `backend/tests/test_stage5_visual_engine.py` includes a multi-scene
  assembly check. `backend/tests/test_stage4_audio_pipeline.py` covers the
  earlier audio/assembly compatibility path.

## Stage 5E — QA and review

The generation pipeline records checks for source presence and source
references, lessons, narration, audio assets, visual assets, subtitles, word
timings, duration, assessments, audio QA, real speech/aligned subtitles and
assembly. A passing generation moves to `awaiting_review`; it does not
automatically publish.

The Developer Ops UI has job inspection, scene preview, edit/regeneration,
review and publish actions. The Student Portal consumes published lessons.
The Module 2 run reached `awaiting_review`, but teacher/developer approval,
publishing, and successful student playback of that generated course remain
unverified in this record.

## Latest end-to-end evidence: Module 2 PDF

The uploaded PDF contained 30 pages. The saved draft recorded:

- Job: `981d39bc-a117-483a-9ee4-5100df516788`
- Job status: `awaiting_review`; course status: `draft`
- 6 lessons and 58 scenes
- All 30 page references represented
- Lesson titles: Introduction to Big Data Technologies; Big Data Technology
  Architecture; Advantages of Hadoop; Hadoop YARN; Reduce Phase; Introduction
  to Hive
- Kokoro provider; total audio duration 615,175 ms
- 522 audio QA items, zero failed
- All scenes had audio, visual, subtitle and word-timing asset keys; all six
  lessons assembled
- All 13 recorded quality checks passed, including real speech/aligned
  subtitles and assembly
- Lesson Director metadata says fallback, not AI

Telemetry recorded about 826 seconds (13 minutes 46 seconds) of pipeline
build time: planning 130 s, voice 540 s, visual 39 s, assembly 105 s. Telemetry
also reported 18,648 seconds of queue wait; treat that as a queue/recovery
problem, separate from active generation time. This sample proves the fallback
pipeline can generate a full draft. It does not prove universal correctness,
AI planning, or acceptable speed for every module.

The working course title in the draft database is `module 2`; the six lesson
titles are topic-oriented. Review the student-facing title behavior before
claiming that module/file names are hidden in every portal state.

## Storage, environment and source control

- Generated runtime media is under `backend/media/` and is ignored by the
  root `.gitignore`. Existing tracked fixtures are still tracked by Git.
- Uploaded source files are stored under `backend/storage/sources/`; this
  local directory is ignored.
- `.env`, provider keys and machine-specific runtime files are not handoff
  content. `.env.example` is the safe configuration template.
- The local environment is Windows/Python 3.11 with a backend virtual
  environment. Current generation was CPU-bound for Kokoro and the renderer.
- Database migration status must be confirmed from the target database before
  deployment. Do not infer migration status from the presence of a migration
  file or run migrations as part of this handoff.

## Useful verification commands

Run from `E:\IDE\ARCOVA\backend` with the project virtual environment
activated. Use an isolated test database/media root for automated tests.

```powershell
python -m pytest tests\test_lesson_director_provider.py -q
python -m pytest tests\test_stage5_visual_engine.py -q
python -m pytest tests\test_stage5_asset_storage.py -q
python -m pytest tests\test_stage4_audio_pipeline.py -q
```

The above test files exist in the repository. They were not run for this
handoff refresh. A live-provider check consumes provider quota; use a short,
single-group request first and verify the persisted `used_ai` flag before
starting a full module generation.

## Files to start with

| Responsibility | Main files |
|---|---|
| Audio provider and speech | `backend/app/services/audio_provider.py`; `ai_pipeline/voice_engine/kokoro_provider.py` |
| Word timing, subtitles and cache | `backend/app/services/voice_engine.py`; `backend/app/services/audio_qa.py` |
| AI lesson planning | `backend/app/services/text_provider.py`; `lesson_director.py`; `lesson_plan_schema.py`; `lesson_planning_orchestrator.py` |
| Scene visuals | `backend/app/services/visual_engine.py` |
| Assembly and complete pipeline | `backend/app/services/assembly.py`; `backend/app/services/generation_pipeline.py` |
| Portal APIs | `backend/app/routers/developer.py`; `backend/app/routers/student.py` |
| Configuration | `backend/app/config.py`; root `.env.example` |
| Stage 5 tests | `backend/tests/test_lesson_director_provider.py`; `test_stage5_visual_engine.py`; `test_stage5_asset_storage.py` |

## Remaining work before calling all of Stage 5 complete

1. Fix and verify live AI Director requests against the configured provider.
   Persist an understandable reason when a request or schema check falls back.
2. Generate a complete representative module with `used_ai=true`, validated
   references for all sections, concept-specific lesson titles and visual
   specs, and no module filename in student-facing lesson content.
3. Inspect visual clips and speech/subtitle alignment for representative
   scenes, then check module-level coverage and factual accuracy.
4. Improve throughput or expose realistic progress; the measured active build
   time was about 14 minutes for this 58-scene sample.
5. Complete human review, publish the draft, and verify the lessons in the
   Student Portal.
6. Run the focused Stage 5 and Stage 3/4 regression suites in isolated
   resources after changes. Confirm the intended database migration state
   separately before deployment.

**Handoff conclusion:** Stage 5A, animated 2D rendering, assembly, and
automated QA have working implementations and a successful full-module
fallback run. The AI Lesson Director has an implementation and provider tests,
but the live full-module AI path has not been verified successfully. Stage 5
must not be described as fully complete until the remaining items above are
closed.
