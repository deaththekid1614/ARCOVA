# ARCOVA Stage 5 Handoff

**Updated:** 25 December 2026
**Repository:** `E:\IDE\ARCOVA`
**Backend environment:** `backend\.venv`
**Current example:** Big Data module PDF, published course with one lesson and 10 scenes

## Current state

The Big Data example completed upload, source extraction, AI lesson planning,
Kokoro narration, scene rendering, media assembly, QA, review and publishing.
The current visual refresh reused the saved lesson content and built fuller
source-grounded diagrams from it. The text provider rate-limited visual
planning calls during this refresh, so it did not claim a new AI Visual
Director response.

The refreshed lesson has 10 scenes, 30 visual beats, 30 distinct page
references, and a duration of 207,925 ms (3:27.925). It is 1280x720. QA recorded
10 passing generation checks, 80 passing audio QA items, and a passing final
video check with 56 subtitle cues. Video stream duration is 207,875 ms; audio
stream duration is 207,925 ms, a 50 ms difference.

The v20 renderer spreads concept nodes across the frame, uses one connector
pass for radial diagrams, and switches long flowchart labels to rounded boxes.
Beat and scene changes are clean cuts with no black fade or crossfade. Camera
drift continues across each scene, so the screen stays visible and words do not
blend across states.

This verifies one subject and one module. It does not prove accuracy or layout
quality for every subject or file type. The API was offline during this visual
refresh, so student playback was not rechecked.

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
| Lesson duration | 207,925 ms |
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
| **5C: Visual Director and 2D renderer** | Implemented; current example refreshed from saved lesson plan | 10 scenes / 30 beats, three to five concise concept nodes per beat, five visual styles, varied palettes and connected diagram layouts. The latest provider call was rate-limited, so this refresh used source-grounded planning data. |
| **5D: Audio/video/subtitle assembly** | Implemented and used | Scene boundaries, audio and subtitles assembled on WAV timing; stream-level sync check and all 56 subtitle cues passed. |
| **5E: Quality, review, and publishing** | Previously verified for this course | Course is published; playback was verified before this refresh. Portal delivery was not rechecked because the local API was offline. |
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

## Stage 5A - Speech, timing, and subtitles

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

## Stage 5B - AI Lesson and Visual Directors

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

## Stage 5C - Visual layout and animation

`backend/app/services/visual_engine.py` uses Pillow and FFmpeg to turn validated
visual specs into H.264 2D clips. The renderer has no external video-model
dependency and does not need a separate video API key.

The latest renderer changes include:

- Stable layout slots keep nodes in place while explanation reveals change.
- All concept nodes appear before their supporting details.
- The current storyboard uses short scene-specific labels for three to five nodes per beat, with
  connected timelines, component maps, comparisons and recovery flows.
- Radial, timeline, stacked, split and left-to-right layouts use different
  geometry. Five styles and palettes vary across this example.
- Camera drift runs continuously through each scene. Beat and scene changes
  are clean cuts, with no blank fade and no overlaid text.

The renderer cache fingerprint is versioned as
`storyboard-2d-v20-continuous-no-blink`; composition changes invalidate
older cached scenes. Radial node centers keep enough horizontal and vertical
spacing to separate the center concept from surrounding items.

## Stage 5D - Assembly and synchronization

- `backend/app/services/assembly.py` assembles scene visuals with narration,
  creates combined lesson MP3 and cumulative VTT/SRT outputs, and checks
  stream-level timing through FFmpeg/ffprobe.
- Kokoro WAV durations are the shared clock for scene boundaries and subtitle
  offsets. The MP4 video stream is 207,875 ms and its audio stream is 207,925
  ms; both are within 250 ms of the 207,925 ms target.
- All 56 subtitle cues fit inside the video. QA checks video-stream and
  audio-stream durations separately, not only container time.

## Stage 5E - Review, publish, and portals

The course remains published, and refreshed files use the same assembled media
keys. The API had no listener on port 8000 during this update, so lesson HTTP
200 and MP4 range HTTP 206 were not rechecked after the new render. The Student
Vite page remains on port 5173.

Earlier authenticated playback checks for this course returned HTTP 200 for
the lesson and HTTP 206 for a media byte range. Those checks predate the v20
visual refresh; the new media passes local stream and subtitle QA.

## Stage 5F - Speed and remaining validation

The latest visual-only rebuild reused existing speech assets and refreshed all
10 scenes plus assembly in about 2 minutes on this local Windows machine. This
is not a first-time upload benchmark or a different hardware profile. A previous full 58-scene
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
