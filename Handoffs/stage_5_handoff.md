# ARCOVA Stage 5 Handoff

**Updated:** 25 December 2026
**Repository:** `E:\IDE\ARCOVA`
**Backend environment:** `backend\.venv`
**Current example:** Big Data module PDF, published course with one lesson and 10 scenes

## Current state

The current Big Data example has completed the end-to-end path: a 30-page PDF
was understood by the AI Lesson Director, planned by the AI Visual Director,
turned into Kokoro narration and animated 2D scenes, assembled with subtitles,
passed recorded QA, approved, and published. The Student Portal account can
open the lesson and stream the MP4.

The latest lesson has 10 scenes, 30 visual beats, 30 distinct page references,
and a duration of 208,145 ms (3:28.145). Its video is 1280×720. QA recorded 10
passing generation checks, 80 passing audio QA items, and a passing final video
check with audio, video, duration, and 56 subtitle cues.

This verifies one subject and one module. It does not yet prove factual quality
or suitable layouts for every subject or every file type. Full first-run
generation speed has not been re-benchmarked. The latest visual-only rebuild
reused cached speech and took roughly 70 seconds including assembly; that is
not a full upload benchmark.

## Latest published example

| Record | Value |
|---|---|
| Source | `Module 2 (part 1).pptx.pdf`, 30 pages |
| Course | `Fundamentals of Big Data Technologies and the Hadoop Ecosystem` |
| Course ID | `bb070984-7fa9-4306-bbaf-0ec93a2944a0` |
| Generation job | `f0ae0ca3-a214-45ed-b095-14a53e922c39`, status `published` |
| Lesson ID | `4a2fa4f8-2e61-4ddf-886d-9fbf802addfa` |
| Lesson scenes | 10 |
| Source page references | All 30 source pages are represented |
| Lesson duration | 208,145 ms |
| Published media keys | `video/assembled/module2_bigdata_concepts/lesson.mp4`, `audio/assembled/module2_bigdata_concepts/lesson.mp3`, and `subtitles/assembled/module2_bigdata_concepts/lesson.vtt` |

The current course is published and has a student enrollment. The lesson API
returned HTTP 200 and its signed MP4 media URL returned HTTP 206 for a byte
range request. The student Vite app is at `http://127.0.0.1:5173`; the API is
at `http://127.0.0.1:8000`.

For this course, the learner-facing title is the subject title above; it does
not expose the uploaded PDF filename in the course title. This is evidence for
this published course only, not a guarantee for every portal screen or module.

The latest review artifacts are:

- `examples/Module 2 - 2D Animated Concept Explainer.mp4`
- `examples/Module 2 - 2D Animated Concept Explainer.mp3`
- `examples/Module 2 - 2D Animated Concept Explainer.vtt`
- `examples/Module 2 - 2D Animated Concept Explainer.png`
- `examples/Module 2 - 2D Animated Concept Explainer.json`

The file is an authored 2D motion-graphics explainer. It does not use a
photorealistic text-to-video diffusion model.

## Stage 5 status

| Area | Current status | Evidence / limits |
|---|---|---|
| **5A — Speech and alignment** | Implemented and used | Kokoro narration, aligned scene timings, combined MP3, VTT, and audio QA. The published lesson has 80 audio QA items with zero failures. |
| **5B — AI Lesson Director** | Implemented and used in the current job | Persisted job metadata says `used_ai=true`, `used_fallback=false`. All 30 page references are represented in the saved scenes. |
| **5C — Visual Director and 2D renderer** | Implemented and used | AI storyboard for 10 scenes / 30 beats, subject palettes, concept layouts, fixed animation slots, explanatory labels, Pillow frame rendering, and FFmpeg encoding. |
| **5D — Audio/video/subtitle assembly** | Implemented and used | Lesson audio, video, subtitles, scene timings, and scene-to-scene fades were assembled. Final video QA passed. |
| **5E — Quality, review, and publishing** | Verified for this course | 10 generation checks passed; course is published; Student Portal lesson and ranged media delivery returned successfully. |
| **5F — Speed and production hardening** | Partial | Cache reuse, retries, QA, telemetry, and storage boundaries exist. CPU-first full-module throughput, provider limits, and operation across varied subjects still need broader measurement. |

The older six-lesson, 58-scene fallback job `981d39bc-a117-483a-9ee4-5100df516788`
is a historical run. It is not the current published course and its fallback
status should not be applied to the current job.

## Generation path

```text
PDF / DOCX / PPTX upload
        -> extraction with source page/slide references
        -> AI Lesson Director (deterministic planner remains a fallback)
        -> lessons, scene narration, and source-grounded specs
        -> Kokoro speech, timings, and subtitles
        -> AI Visual Director beat storyboard
        -> Pillow 2D frames and FFmpeg scene clips
        -> synced scene/lesson assembly and automated QA
        -> Developer Ops review and publish
        -> Student Portal playback
```

## Stage 5A — Speech, timing, and subtitles

- `backend/app/services/audio_provider.py` defines provider selection and
  result/error contracts. The active voice provider is Kokoro.
- `ai_pipeline/voice_engine/kokoro_provider.py` wraps Kokoro 82M.
- `backend/app/services/voice_engine.py` creates/caches narration, word
  timings, WebVTT, and MP3 playback assets.
- The current published lesson uses local Kokoro speech. Its scene speech
  assets and combined lesson MP3 are present under `backend/media/`.
- `backend/app/services/audio_qa.py` checks voice and timing assets. The
  current job records 80 passing audio QA items.
- Local faster-whisper alignment is available. No Orpheus service is required
  for this example, and no additional API key was added for narration.
  Orpheus remains disabled; Kokoro is the active choice.

Earlier manual audio checks are documented in the repository, but they were
not rerun as part of the latest layout update.

## Stage 5B — AI Lesson and Visual Directors

The current published generation job metadata reports:

```text
lesson_director.used_ai = true
lesson_director.used_fallback = false
visual_director.used_ai = true
visual_director.used_fallback = false
```

The configured text path is an OpenAI-compatible Groq endpoint using the
configured model. Secret values remain in local environment configuration and
must not be copied into this handoff. The visual storyboard supplies three
ordered beats per scene, with narration spans, source-derived labels, layout,
action, style, palette, and transition.

The Visual Director prompt now asks for learner-facing terms and concise
explanations (`Label|brief explanation`), source-grounded content, no
placeholder identifiers, and layouts selected for the concept. The local
renderer also normalizes common Big Data/Hadoop terms into readable labels and
adds a short explanation for those mapped terms. Other model-supplied labels
remain renderable in the same card layout.

Do not treat this one successful saved job as a benchmark of all provider
requests. The earlier fallback run and historical provider errors remain
useful diagnostics, but they do not describe the current job.

## Stage 5C — Visual layout and animation

`backend/app/services/visual_engine.py` uses Pillow and FFmpeg to turn validated
visual specs into H.264 2D clips. The renderer has no external video-model
dependency and does not need a separate video API key.

The latest renderer changes include:

- Stable layout slots: nodes keep their final positions while content reveals,
  so cards no longer jump or spread out when more labels appear.
- Concept text and short explanations are placed inside the same shape, with
  wrapping and centering for single items and multi-item diagrams.
- Larger content areas and cards fill more of the 16:9 frame while reserving
  room for the heading, progress marker, and footer.
- Timeline, flowchart, radial, comparison, and bullet-list views receive
  different geometry. Lists use aligned rows; sequential flows use connected
  steps; radial views draw their relationships.
- Meaningful details reveal after the main labels. Beat transitions use a wipe
  or slide to keep text legible; the lesson assembly adds a 450 ms scene fade.
- Text cleanup handles underscores, slashes, CamelCase labels, and Unicode
  dashes. Common Big Data and Hadoop labels include short role explanations.
- Per-scene style and palette metadata is retained. The example uses five
  styles across ten scenes and varies its palette.

The renderer cache fingerprint is versioned as
`storyboard-2d-v12-fixed-slots-content`; changing composition or text rules
invalidates old visual cache entries.

## Stage 5D — Assembly and synchronization

- `backend/app/services/assembly.py` assembles scene visuals with narration,
  creates combined lesson MP3 and cumulative VTT/SRT outputs, and runs media
  timing checks through FFmpeg/ffprobe.
- Narration remains the timing authority; the assembly policy extends a short
  visual rather than truncating narration.
- The current example is 1280×720, 208,145 ms, with an audio stream and 56
  subtitle cues. All final video QA checks passed.
- `backend/app/services/generation_pipeline.py` persists lesson/scene media
  keys, director metadata, QA records, and telemetry.

## Stage 5E — Review, publish, and portals

The current course has status `published`. Developer Ops and Student API
records reference the refreshed lesson assets. The API and Student Vite
processes were responding after the final render; authenticated lesson access
returned HTTP 200 and MP4 range access returned HTTP 206.

These checks prove playback delivery for this one published lesson. They do
not prove every portal state, every student account, or every teacher workflow.
No changes were made to student enrollment logic for the visual refresh.

## Stage 5F — Speed and remaining validation

The latest visual-only rebuild reused existing speech assets and refreshed all
10 scenes plus lesson assembly in roughly 70 seconds on this local Windows
machine. This is not the time for a first-time upload, AI lesson planning,
speech synthesis, or a different hardware profile. A previous full 58-scene
fallback job recorded about 13 minutes 46 seconds of active pipeline build
time, plus a separate queue-wait problem. Use those figures as separate runs,
not as a direct performance comparison.

Still needed before describing Stage 5 as production-complete for arbitrary
modules:

1. Generate and review representative modules in biology, history, math, and
   other distinct subjects; verify explanations and source coverage.
2. Measure first-run and cached generation time separately and make queue
   progress/recovery understandable.
3. Check layout density, smaller labels, subtitles, and audio on varied source
   types and screen sizes.
4. Run the focused Stage 3/4/5 regression suites in isolated resources before
   a deployment. The latest work used Python compilation and pipeline media QA;
   pytest suites were not run for this update.
5. Confirm database migration state on any deployment target. No migration
   was run as part of the latest video or handoff update.

## Runtime, storage, and source control

- Generated runtime assets are under `backend/media/` and are ignored by the
  root `.gitignore`.
- Uploaded source files are under `backend/storage/sources/` and are ignored.
- `.env` and API secrets are not handoff content. `.env.example` is the safe
  template.
- The current local services use the backend virtual environment, PostgreSQL,
  and Redis. The backend and Student Portal are on ports 8000 and 5173.
- Named example MP4, MP3, VTT, PNG, and JSON deliverables are explicitly
  unignored. Temporary `.arcova_*` inspection frames and render workspaces are
  ignored.

## Verification recorded for the latest update

- Python syntax compilation succeeded for `visual_engine.py`,
  `visual_director.py`, `assembly.py`, `generation_pipeline.py`, and the
  developer router.
- The command used from the repository root was:

  ```powershell
  .\backend\.venv\Scripts\python.exe -m py_compile backend\app\services\visual_engine.py backend\app\services\visual_director.py backend\app\services\assembly.py backend\app\services\generation_pipeline.py backend\app\routers\developer.py
  ```
- `git diff --check` reported no whitespace errors; Git printed only its
  existing LF-to-CRLF working-copy notices for a few Python files.
- Final media QA passed: valid non-empty MP4, video stream, audio stream,
  expected duration within tolerance, and 56 subtitle cues within duration.
- Student API returned lesson HTTP 200; its MP4 byte-range request returned
  HTTP 206 with `video/mp4`.
- Focused pytest suites were not run for this update.

## Files to start with

| Responsibility | Files |
|---|---|
| Audio provider and speech | `backend/app/services/audio_provider.py`; `backend/app/services/voice_engine.py`; `ai_pipeline/voice_engine/kokoro_provider.py` |
| AI lesson planning | `backend/app/services/text_provider.py`; `backend/app/services/lesson_director.py`; `backend/app/services/lesson_plan_schema.py`; `backend/app/services/lesson_planning_orchestrator.py` |
| AI visual planning and layout | `backend/app/services/visual_director.py`; `backend/app/services/visual_engine.py` |
| Assembly and pipeline | `backend/app/services/assembly.py`; `backend/app/services/generation_pipeline.py`; `backend/app/services/video_qa.py` |
| Developer and student portals | `backend/app/routers/developer.py`; `backend/app/routers/student.py`; `backend/app/routers/media.py` |
| Configuration and ignore rules | `backend/app/config.py`; `.env.example`; `.gitignore` |
| Example artifacts | `examples/Module 2 - 2D Animated Concept Explainer.*` |

## Handoff conclusion

Stage 5 now has a verified AI-planned, narrated, animated 2D lesson published
and playable in the Student Portal. The latest work fixed unstable item
positions, put explanations inside the shapes, increased visual coverage, and
added staged reveals with crisp beat transitions. Stage 5 is implemented end
to end for this representative Big Data module. Universal subject accuracy,
first-run speed, broader regression coverage, and deployment migration state
remain to be verified before calling the stage production-complete for every
uploaded module.
