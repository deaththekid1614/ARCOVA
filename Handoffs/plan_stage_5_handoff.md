# ARCOVA Stage 5 Handoff
## Complete AI Lesson Video Generation, Audio, Subtitles and Integration

**Project:** ARCOVA, The AI Learning Universe  
**Stage:** Stage 5, extending the existing Stage 3 and Stage 4 pipeline  
**Purpose:** Implement a complete, efficient, source-grounded lesson video generation system that integrates with the current backend and developer workflow.  
**Implementation principle:** Extend existing code. Do not rewrite working ingestion, job management, voice orchestration, scene contracts or publishing foundations.

---

## 1. The target outcome

An authorised ARCOVA operator uploads a teacher's PDF, DOCX or PPTX module through the existing developer-side upload workflow.

ARCOVA should then:

1. Validate and store the uploaded source document.
2. Extract text and structure while preserving page/slide references.
3. Generate a source-grounded lesson plan.
4. Split the lesson into ordered scenes.
5. Generate narration for every scene.
6. Generate educational visuals for every scene.
7. Generate subtitles aligned to the actual narration audio.
8. Assemble the scene assets into a complete lesson video.
9. Run automated content, media and synchronisation checks.
10. Send the draft to the developer review workflow.
11. Allow an authorised reviewer to preview, retry or regenerate scenes, approve and publish.
12. Make the published lesson available to the existing student learning experience.

**Definition of done:** a real uploaded module produces a playable, useful lesson video with real speech, matching visuals and correctly timed subtitles. A placeholder video, silent tone or fake timing must never pass QA as a successful lesson.

---

## 2. Architecture decision

Use separate, provider-independent engines coordinated by the existing backend generation pipeline.

```text
                 TEACHER MODULE
                       |
                       v
             Existing upload / storage
                       |
                       v
             Stage 3 extraction
                       |
                       v
              AI LESSON DIRECTOR
           lesson plan + scene contracts
                       |
              +--------+--------+
              |                 |
              v                 v
        VOICE ENGINE       VISUAL ENGINE
        real TTS           diagrams / motion /
        audio              illustrations / clips
              |                 |
              v                 v
        audio + timing      scene visual assets
              |                 |
              +--------+--------+
                       |
                       v
             SUBTITLE GENERATOR
          aligned to generated speech
                       |
                       v
              VIDEO ASSEMBLER
          FFmpeg + scene timeline
                       |
                       v
                 VIDEO QA
                       |
                       v
             DEVELOPER REVIEW
                       |
                       v
              APPROVE / PUBLISH
                       |
                       v
                STUDENT PORTAL
```

### Why not use one model for everything?

A video-generation model may produce visuals, but it should not be trusted to provide exact educational narration, reliable subtitles, consistent terminology, or deterministic scene timing.

Use:
- **Text/LLM engine:** plans the lesson and writes narration and structured visual instructions.
- **Voice engine:** converts approved narration into speech and provides audio timing.
- **Visual engine:** renders the visual instructions into scene assets.
- **Subtitle engine:** aligns subtitle text to the generated speech.
- **Integration engine:** combines the assets into the final video.
- **QA engine:** validates the output before human review.

This separation also means ARCOVA can replace one provider without rebuilding the entire system.

---

## 3. Integrate with the existing repository

The previously inspected repository already has Stage 3 ingestion/extraction and Stage 4 audio foundations. Preserve these.

### Existing areas to extend

| Existing area | Stage 5 responsibility |
|---|---|
| `backend/app/services/scene_contract.py` | Extend the existing scene contract compatibly with visual instructions and metadata. |
| `backend/app/services/lesson_planning.py` | Add a real LLM-backed lesson director; retain deterministic planning as fallback/testing mode. |
| `backend/app/services/audio_provider.py` | Replace the tone-only local synthesis implementation with real TTS providers. Implement the hosted adapter only when a provider is selected. |
| `backend/app/services/voice_engine.py` | Keep and extend the existing voice orchestration, audio metadata and timing flow. |
| `backend/app/services/audio_qa.py` | Retain audio checks and connect them to final video QA. |
| `backend/app/services/assembly.py` | Extend existing assembly to combine scene visuals, narration and subtitles into a final video. |
| `backend/app/services/generation_pipeline.py` | Orchestrate the new stages while preserving existing job states and behaviour. |
| `backend/app/config.py` | Add provider, concurrency, timeout, cache and rendering configuration. |
| `backend/app/workers/tasks.py` | Add retryable background tasks for visual generation, assembly and QA. |

### New service modules to consider

Create these only after checking the current tree and avoiding duplicate functionality:

```text
backend/app/services/
    visual_planner.py
    visual_engine.py
    visual_qa.py
    subtitle_engine.py
    video_qa.py
    visual_providers/
        base.py
        svg_provider.py
        manim_provider.py
        image_provider.py
        video_api_provider.py
```

The existing top-level `ai_pipeline/voice_engine`, `ai_pipeline/video_engine` and `ai_pipeline/integration` directories may remain project boundaries or collaboration packages. Do not duplicate backend business logic in them. If a teammate builds a separate visual engine, integrate it through the versioned scene contract and a thin adapter.

**Before editing:** inspect current imports, class signatures, database models, worker registration, API routes, tests and the complete generation pipeline. Use actual repository conventions. The paths above reflect the previously inspected layout, not permission to overwrite files blindly.

---

## 4. The scene contract: the central integration point

Voice and visual generation must work independently but agree on the same scene identity and order.

Extend the existing `scene_contract.py` model rather than replacing it. Preserve compatibility with Stage 4 scene records.

Each scene should carry, at minimum:

```json
{
  "contract_version": "2",
  "scene_id": "lesson-001-scene-003",
  "sequence_index": 3,
  "narration_text": "A database index helps the database find records faster.",
  "source_refs": [
    {
      "document_id": "source-document-id",
      "page": 4
    }
  ],
  "visual_spec": {
    "visual_type": "animated_diagram",
    "renderer": "svg",
    "description": "Show a table and an index helping locate a record.",
    "elements": [
      "database_table",
      "index_structure",
      "highlighted_record",
      "lookup_arrow"
    ],
    "style": "clean_educational",
    "background": "light"
  },
  "voice_profile": {
    "voice_id": "arcova_default",
    "language": "en-IN",
    "speaking_rate": 1.0
  }
}
```

This is an illustrative payload. Adapt it to the actual existing schema and validation conventions.

### Contract rules

- `scene_id` is stable and unique within a lesson generation.
- `sequence_index` determines playback order.
- Never match audio and video by directory listing or filename order.
- `narration_text` is the approved script for the voice engine.
- `source_refs` preserve traceability to the original teaching material.
- `visual_spec` is structured data, not executable Python or arbitrary generated code.
- `contract_version` allows future schema changes.
- Voice and visual workers return assets associated with the exact same `scene_id`.
- Keep older Stage 4 contracts readable through defaults or an explicit compatibility adapter.

The LLM must never generate arbitrary code and have ARCOVA execute it. It generates a constrained visual specification. Trusted renderers interpret that specification.

---

## 5. AI Lesson Director

### Responsibility

Convert extracted source material into a teaching plan, narration and scene-level visual instructions.

### Input

- Normalised extracted text.
- Page and slide references.
- Document title and metadata.
- Target learner level, if available.
- Desired lesson duration and language, if configured.
- Existing course/module context.

### Output

- Lesson title and learning objectives.
- Ordered sections and scenes.
- Narration text per scene.
- Visual specification per scene.
- Source references for factual claims.
- Key terms and pronunciation guidance.
- Assessment questions, where supported by the current assessment pipeline.

### Implementation

1. Define a provider interface that matches existing project conventions.
2. Add an LLM-backed implementation behind the interface.
3. Require structured JSON output and validate it against Pydantic models.
4. Ground generated statements in extracted source references.
5. Retry invalid structured output with a limited repair attempt.
6. Flag unsupported claims rather than silently inventing facts.
7. Preserve the deterministic planner as a fallback for local tests and provider outages.

Do not fine-tune or train a foundation model for the first implementation. Use an existing model through a provider adapter. Evaluate local and hosted options using the same test set.

---

## 6. Voice engine: real speech, not placeholder audio

The previously inspected local audio provider generated a sine-wave WAV tone rather than spoken narration. That is useful as a plumbing test, but it is not acceptable lesson audio.

### Required behaviour

- Generate actual speech from the approved `narration_text`.
- Support a consistent ARCOVA voice profile.
- Configure language, speaking rate and pronunciation hints.
- Save audio per scene.
- Return actual audio duration and format metadata.
- Produce word-level or phrase-level timestamps where the provider supports them.
- Cache generated audio using a deterministic content key.
- Validate that the output is readable audio and not an empty or corrupted file.

### Provider strategy

Create a provider abstraction around the existing `audio_provider.py` implementation. Benchmark one practical local TTS option and one hosted option before locking the production default.

A local TTS option such as Kokoro may be evaluated, but test:
- Indian English pronunciation and the languages ARCOVA needs.
- Voice quality and consistency.
- CPU/GPU memory requirements.
- Throughput per minute of generated speech.
- Model and voice licensing for commercial use.
- Packaging and deployment complexity.

Do not assume a local provider is automatically production-ready. Keep the existing provider setting and add explicit configuration for the chosen implementation.

### Audio output

Each scene should produce an asset record containing:
- `scene_id`
- storage key or URI
- codec/container
- sample rate and channel count
- duration
- checksum
- provider/model/version
- generation status
- optional word/phrase timing metadata

Normalise final audio during assembly, not repeatedly at every intermediate step.

---

## 7. Visual engine: generate educational scenes efficiently

The visual engine should choose a suitable renderer for each scene. Do not call an expensive generative-video model for every sentence.

### Visual modes

| Mode | Good for | Preferred implementation |
|---|---|---|
| Animated diagrams | Algorithms, data structures, maths, statistics, architecture | SVG animation or Manim |
| Explanatory slides | Definitions, bullet points, formulas, summaries | HTML/CSS, SVG or image composition |
| Charts and plots | Data analysis and statistical concepts | Matplotlib rendered to image/video or SVG |
| Illustrations | Contextual concepts and visual examples | Image-generation provider |
| Short generated video clips | Selected scenes that benefit from realistic motion | Optional hosted video provider |
| ALBY character scenes | Mentor reactions and future guided explanations | Reusable character assets; advanced 3D/lip-sync later |

### Recommended default

Use a **hybrid visual strategy**:

1. SVG/HTML-based scenes for fast, clean explanations.
2. Manim for mathematical and technical animations.
3. Charts/plots for data-related topics.
4. Generated illustrations only where they improve understanding.
5. AI-generated video clips selectively, not as the default for every scene.

This is more controllable, cheaper to scale and often more educationally useful than generating cinematic footage for every topic.

### Visual provider interface

The interface should accept a validated visual specification and return:
- scene ID
- generated asset path/storage key
- media type
- width and height
- frame rate if video
- duration if video
- renderer/provider and version
- checksum
- warnings and errors

Renderers should be isolated so one failed scene can be retried without regenerating the whole lesson.

### Rendering safety

- Never execute LLM-authored Python, shell commands, HTML scripts or arbitrary code.
- Validate allowed visual types, element names, dimensions, durations and text lengths.
- Use trusted templates and renderers.
- Apply timeouts, memory limits and file-size limits to rendering jobs.
- Do not allow uploaded documents to become executable input.

---

## 8. Subtitles: synchronise them to actual speech

Subtitles must be derived from the final approved narration and aligned with the generated audio.

### Preferred approach

1. If the TTS provider returns reliable word timestamps, use those.
2. Otherwise run forced alignment or speech recognition against the generated audio and the exact narration text.
3. Convert aligned words into readable subtitle segments.
4. Validate that subtitle timings fit inside the scene and final video.
5. Export WebVTT (`.vtt`) for web playback and SRT (`.srt`) for compatibility.
6. Optionally burn subtitles into a video variant, but keep a separate subtitle track as well.

### Subtitle quality rules

- Do not use proportional text-length estimates as final timing.
- Avoid splitting names, technical terms and short phrases awkwardly.
- Use sensible reading speed and line length.
- Do not show subtitles before speech starts or after it ends.
- Keep punctuation and wording consistent with the approved narration.
- Preserve the original subtitle file separately from any burned-in version.

Store subtitle assets and timing metadata per scene and for the final lesson.

---

## 9. Video assembly and synchronisation

Use the existing FFmpeg-based assembly foundation and extend it. FFmpeg is the media integration tool, not the AI generator.

### Per-scene assembly

For each `scene_id`:
1. Load the selected visual asset.
2. Load the matching narration audio.
3. Load subtitle timing.
4. Determine the required scene duration from actual narration and visual requirements.
5. Extend or hold the visual when it is shorter than narration.
6. Never truncate approved narration to fit a visual.
7. Apply controlled transitions where appropriate.
8. Produce a scene output with known timing and metadata.

### Final lesson assembly

- Order scenes by `sequence_index`.
- Use `scene_id` to join assets.
- Concatenate scene outputs.
- Mix optional background music at a controlled level.
- Keep narration clear and dominant.
- Add intro/outro only if configured.
- Attach a subtitle track.
- Export a standard MP4 suitable for browser playback.
- Generate a thumbnail and media metadata.

### Audio policy

Background music and sound effects are optional. They must never obscure narration. Do not generate or add music by default if it does not improve the lesson.

### Synchronisation policy

Preserve the existing Stage 4 policy: **extend visuals, never truncate narration**. Make the policy explicit in code and tests.

### Output profiles

Start with one dependable web profile, for example:
- MP4 container
- H.264 video
- AAC audio
- 720p or 1080p depending on source and rendering cost
- 24 or 30 fps, consistently configured
- separate WebVTT subtitle file

Avoid generating many resolutions and variants during the first MVP. Add adaptive streaming or multiple renditions after the basic pipeline is reliable.

---

## 10. Faster generation: performance plan

The main speed improvement is not choosing the biggest model. It is avoiding unnecessary work and scheduling independent work correctly.

### A. Parallelise by scene

After the lesson director produces validated scene contracts, voice and visual generation can run independently.

```text
Lesson plan ready
      |
      +---- Scene 1: voice worker + visual worker
      |
      +---- Scene 2: voice worker + visual worker
      |
      +---- Scene 3: voice worker + visual worker
      |
      +---- Scene N: voice worker + visual worker
                    |
                    v
              all required assets ready
                    |
                    v
                 assembly
```

Use a bounded worker pool. Do not launch unlimited concurrent model or rendering jobs.

### B. Cache aggressively

Use a deterministic cache key derived from:
- normalised narration or visual spec
- provider and model name/version
- voice profile or renderer configuration
- relevant output settings
- contract version

If only one scene changes, regenerate only that scene and dependent outputs. Do not regenerate an entire course because a single diagram needs correction.

### C. Separate job types

Use separate queues or worker pools for:
- text planning
- TTS
- visual rendering
- video assembly
- QA

This prevents a long Manim render from blocking short TTS jobs. Keep queue and worker configuration simple at first.

### D. Avoid unnecessary model calls

- Generate one coherent scene plan, not one LLM request per sentence.
- Batch small compatible requests where provider limits allow.
- Use deterministic renderers for common diagrams.
- Reuse course-level assets, logos, backgrounds and character assets.
- Do not generate a new image if a suitable cached asset exists.
- Use a small/fast model for structured planning when quality tests support it.
- Reserve expensive video generation for scenes that genuinely need it.

### E. Make retries local

A failed voice scene should retry the voice task only. A failed visual scene should retry the visual task only. Assembly should wait for required assets and should not rerun completed generation tasks.

### F. Measure performance

Record:
- queue wait time
- planning time
- TTS time per audio minute
- visual render time per scene
- assembly time
- QA time
- total generation time
- cache hit rate
- retry rate
- estimated provider cost per lesson

Use these measurements to tune concurrency and provider selection.

---

## 11. Job orchestration and compatibility

The existing generation pipeline already uses job statuses. Preserve the current status values to avoid breaking existing frontend and backend behaviour.

Previously observed statuses include:
`received`, `uploaded`, `validating`, `extracting`, `planning`, `awaiting_generation`, `generating_voice_and_visuals`, `assembling`, `quality_check`, `awaiting_review`, `approved`, `published`.

Keep those public states and add detailed internal stage metadata such as:
- `generating_voice`
- `generating_visuals`
- `aligning_subtitles`
- `assembling_scene`
- `assembling_video`
- `video_qa`

Expose useful progress fields:
- current stage
- completed/total scenes
- current scene
- progress percentage if meaningful
- retry count
- last error
- timestamps

Do not invent progress percentages when the total work is unknown.

### Reliability

- Jobs must be idempotent.
- Use stable generation and asset IDs.
- Persist each task's status and output metadata.
- Use bounded retries with backoff for transient provider failures.
- Distinguish retryable errors from invalid content or configuration.
- Support cancellation where the existing job system permits it.
- Prevent duplicate publication.
- Do not mark a job successful merely because a placeholder file exists.

---

## 12. Video QA and review gates

Add a dedicated video QA stage. Existing audio QA should remain useful and be incorporated.

### Automated media checks

- File exists and is non-empty.
- FFprobe can read the output.
- Expected video and audio streams exist.
- Duration is positive and within configured limits.
- Frame rate and dimensions are valid.
- Audio is not silent or corrupted.
- No required scene asset is missing.
- Scene order matches the contract.
- Final duration covers the complete narration.
- Subtitle file parses correctly.
- Subtitle timestamps fall within the final video duration.
- Scene audio and visuals are associated with the correct scene IDs.
- Detect obvious black/frozen frames where practical.

### Content checks

- Every scene has narration and a visual or an explicitly allowed visual fallback.
- Source references are retained.
- Generated explanations do not claim unsupported source facts.
- Required learning objectives are covered.
- Assessment content is consistent with lesson content.

Automated checks cannot prove educational correctness. Keep human review before publication.

### Review workflow

The developer review experience should support:
- preview the complete lesson
- inspect individual scenes
- view subtitles
- regenerate narration for one scene
- regenerate visuals for one scene
- retry failed jobs
- approve or reject
- publish an approved version

Keep an audit trail of reviewer, action, timestamp and content version.

---

## 13. Storage and data handling

Use the existing storage abstraction and configured object storage for production media. Do not treat a local media directory as durable production storage.

Store media files in object storage and metadata in PostgreSQL.

Suggested asset metadata:
- asset ID
- generation job ID
- lesson ID
- scene ID, where applicable
- asset type: source, audio, visual, subtitle, final video, thumbnail
- storage key
- MIME type
- size
- checksum
- duration and dimensions when relevant
- provider/renderer metadata
- version
- creation timestamp
- status

Use temporary local worker storage for rendering and clean it up after successful upload. Make cleanup safe so a retry does not delete an asset still needed by another task.

---

## 14. Configuration and provider strategy

Extend the existing configuration rather than hardcoding provider choices.

The repository already has settings for text, voice and video providers, visual engine and media storage. Reuse and rationalise them. Do not create a second competing configuration system.

Potential configuration categories:
- text provider and model
- voice provider and model
- visual provider and renderer
- optional video-generation provider
- API keys via environment/secrets
- worker concurrency by job type
- generation timeout and retry limits
- cache enabled/disabled
- temporary work directory
- output resolution and frame rate
- object storage settings
- subtitle alignment provider/mode

### Practical rollout

**Development:** use local deterministic renderers and one real TTS provider. Add a hosted LLM only if needed for quality or speed.

**Production:** choose providers based on measured quality, throughput, licensing, reliability and cost. Local inference is not literally free: compute, power, hardware, storage and operations still cost money.

The HP OMEN with GTX 1050 Ti 4 GB VRAM is suitable for development, FFmpeg tests and lightweight experiments, not large-scale video generation. Do not design the production system around running large video models on that laptop.

---

## 15. Suggested implementation order

Implement in small, testable increments.

### 5A. Make voice output real
- Inspect and test the current audio provider.
- Implement one actual TTS provider.
- Return real duration and timing metadata.
- Keep a deterministic fake provider for automated tests only.
- Confirm Stage 4 tests still pass.

**Acceptance:** one scene produces actual intelligible narration and valid audio metadata.

### 5B. Upgrade lesson planning and scene contract
- Add validated visual specifications.
- Add LLM lesson director behind a provider interface.
- Preserve source references.
- Add contract compatibility tests.

**Acceptance:** a real source document produces valid ordered scenes with narration and visual instructions.

### 5C. Build visual rendering
- Implement one fast renderer first, preferably SVG/HTML for general educational scenes.
- Add Manim for technical/mathematical animations where useful.
- Add image/video providers behind interfaces later.
- Render per scene and cache outputs.

**Acceptance:** every supported scene type produces a valid asset linked to its scene ID.

### 5D. Subtitles and final assembly
- Use provider timestamps or forced alignment.
- Generate VTT and SRT.
- Extend existing FFmpeg assembly.
- Add background audio only as an optional controlled layer.

**Acceptance:** a multi-scene MP4 plays narration and visuals in the right order with synchronised subtitles.

### 5E. Video QA and developer review
- Add media and content checks.
- Add scene-level regeneration and retry.
- Connect the result to existing review/approval/publishing states.

**Acceptance:** invalid or incomplete media cannot be approved automatically; reviewer can preview and approve a valid draft.

### 5F. Production hardening
- Configure object storage.
- Add worker limits, caching, retry policy and cleanup.
- Add metrics and cost tracking.
- Run end-to-end tests under concurrent jobs.

**Acceptance:** the pipeline handles repeat runs, partial failures and multiple lesson jobs without asset mix-ups.

---

## 16. Testing plan

### Unit tests
- scene contract validation and old-contract compatibility
- provider adapters and provider failures
- deterministic cache keys
- subtitle segmentation and timestamp validation
- scene-to-asset matching by `scene_id`
- duration policy and narration preservation
- QA rejection of empty, silent or invalid media

### Integration tests
- lesson director output to scene contract
- scene contract to voice and visual workers
- voice timing to subtitle output
- scene assets to FFmpeg assembly
- final MP4 to video QA
- generation job to developer review state

### End-to-end acceptance test

Use a real, small PDF containing a technical topic.

1. Upload it through the existing workflow.
2. Verify extraction and page references.
3. Generate a lesson plan.
4. Verify each scene has narration and a valid visual specification.
5. Run voice and visual generation independently.
6. Verify scene IDs match across audio, visuals and subtitles.
7. Assemble the lesson.
8. Play the MP4 and inspect subtitle synchronisation.
9. Run QA.
10. Preview and approve through the developer workflow.
11. Confirm the published lesson is available through the existing student system.

Test a failure as well: deliberately fail one visual task and verify that only that scene is retried, while completed voice assets remain reusable.

---

## 17. Collaboration boundaries

If development is split between two people:

**Backend / AI orchestration owner**
- lesson director
- scene contract
- provider interfaces
- voice integration
- subtitle alignment
- worker orchestration
- storage and job metadata
- QA and backend integration

**Visual/video owner**
- visual renderers
- scene templates
- animation output
- FFmpeg visual integration support
- visual asset metadata
- renderer performance tests

Both owners must agree on the scene contract before parallel implementation. Integrate through `scene_id` and versioned structured data, not shared assumptions about filenames or folder order.

---

## 18. Non-goals for this stage

Do not:
- train a video foundation model from scratch
- fine-tune a large model before a working baseline exists
- rewrite Stage 3 ingestion or Stage 4 voice orchestration
- build a microservice for every engine
- run large video generation locally on the development laptop
- generate expensive AI video for every sentence
- execute code produced by the LLM
- treat estimated subtitle timings as production-quality alignment
- allow placeholder MP4s or sine-wave audio to pass QA
- build advanced ALBY lip-sync/3D animation before the core lesson pipeline works

ALBY can initially appear through reusable static or lightweight animated assets. Advanced 3D character performance can be a later phase.

---

## 19. Codex implementation instructions

Use this as the engineering execution brief:

1. Start by auditing the current repository and reading the actual implementations of the existing Stage 3/4 services, models, worker tasks, configuration, routes and tests.
2. Produce a concise file-by-file change plan before modifying code.
3. Preserve existing public APIs, job statuses, database conventions and Stage 4 contract compatibility unless a migration is necessary and explicitly justified.
4. Implement one vertical slice at a time: real TTS → scene contract → one visual renderer → subtitles → FFmpeg assembly → QA.
5. Reuse existing abstractions and dependencies where possible. Add dependencies only when a selected implementation requires them.
6. Do not add placeholder success paths. Test providers may use deterministic fixtures, but production paths must report unavailable providers as errors.
7. Add unit and integration tests with each implementation step.
8. Do not overwrite unrelated frontend, backend or pipeline work.
9. Do not commit secrets or real API keys. Update example environment configuration and documentation.
10. At the end, report changed files, migrations, new environment variables, commands to run, tests executed, known limitations and the exact next step.

**First coding milestone:** one uploaded module produces a single real narrated scene with a generated educational visual, accurate subtitle timing and a playable MP4. Once this vertical slice is reliable, expand to multi-scene lessons and parallel workers.

---

## 20. Final architecture principle

ARCOVA is not trying to invent a new video foundation model. ARCOVA is building the **lesson production system** around capable existing models and trusted renderers.

The competitive value is in:
- transforming teaching material into a coherent lesson
- maintaining source grounding
- coordinating voice and visuals
- synchronising subtitles and media
- checking educational and technical quality
- allowing human review and controlled publishing
- measuring generation speed and cost

Build that system once, keep each engine replaceable, and make every generated scene traceable and reusable.
