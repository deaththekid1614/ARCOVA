# ARCOVA — Stage 5B Master Repository Audit

Audit purpose: prepare for Stage 5B AI Lesson Director and structured scene planning.

Read-only source audit. No tests, migrations, provider calls, package installations or app execution were performed. This file is the only file created for this task. No secret values are included.

Repository snapshot: branch master; HEAD 55e87ff8c6a7bb333e74fa8d4baf7ca33a8bd5f5. At audit start, backend/app/config.py was already modified in the working tree. This pre-existing change was inspected and not altered.

Finding labels: VERIFIED = directly visible in repository source; INFERRED = architectural consequence; UNKNOWN = not runtime-verified.

## 1. Executive Summary

VERIFIED: backend/app/services/lesson_planning.py implements a deterministic heuristic planner. backend/app/services/generation_pipeline.py calls it in _build_draft_course and persists its lessons, scenes, assessments and questions. The planner has no LLM call, visual specification, pronunciation hints, structured JSON validation, or repair attempt.

VERIFIED: the current working-tree config.py contains Stage 5B text settings: AI_TEXT_PROVIDER, AI_TEXT_API_KEY, AI_TEXT_MODEL, AI_TEXT_API_BASE_URL, AI_TEXT_TIMEOUT_SECONDS, AI_TEXT_MAX_RETRIES, AI_TEXT_MAX_OUTPUT_TOKENS and AI_TEXT_REPAIR_ATTEMPTS. No text provider implementation or call site exists in backend/app. httpx is already declared; no vendor SDK is declared.

VERIFIED: extraction retains page/slide labels in structure_json sections and SourceReference rows. DOCX labels called page:N are section indices, not verified physical pages.

VERIFIED: scene contract version 1.0, scene DB identity/order/media fields, source_refs_json and developer DTOs form compatibility boundaries.

UNKNOWN: no tests or model calls were executed. Runtime provider success and output quality are unverified.

## 2. Repository Architecture

Relevant backend tree:
- backend/app/main.py: FastAPI app, router registration, startup and health.
- backend/app/config.py: Pydantic Settings.
- backend/app/auth/security.py: role/auth dependencies.
- backend/app/db/session.py: SQLAlchemy session/engine.
- backend/app/models/entities.py: ORM entities.
- backend/app/schemas: auth, developer, student and teacher DTOs.
- backend/app/routers: auth, developer, media, student and teacher APIs.
- backend/app/services: assembly, audio_provider, audio_qa, audit, document_extraction, gamification, generation_pipeline, lesson_planning, media, media_synth, scene_contract, source_storage and voice_engine.
- backend/app/workers: Celery app and tasks.
- backend/tests: Stage 1–4 tests, manual audio/Kokoro/Whisper checks and Stage 4 contract fixture.
- backend/alembic: migrations.
- ai_pipeline/voice_engine: Kokoro and Whisper adapters.
- apps/developer-web, apps/student-web, apps/teacher-web: frontends.
- shared/contracts/scene_contract.v1.json: shared contract.
No ai_pipeline/video_engine or ai_pipeline/integration directory was found. VERIFIED.

Entrypoint: backend/app/main.py creates app and includes auth/student/teacher/media/developer routers at lines 36–40, with startup and /health at lines 43–65. Developer upload dispatches to FastAPI BackgroundTasks unless USE_CELERY_WORKER selects Celery (.delay); generation service work itself is synchronous. VERIFIED.

Models link Course→Module/Lesson, Module→Lesson, Lesson→LessonScene/Assessment, Assessment→Question. SourceDocument, DocumentExtraction, SourceReference and GenerationJob persist ingestion and pipeline state. Scene source references are JSON rather than relational refs. entities.py lines 126–224 and 476–636. VERIFIED.

Frontends: apps/developer-web/src/App.tsx and api.ts expose upload, jobs, course preview, review/publish, scene edit and audio regeneration. Student LessonPlayer.tsx consumes lesson/scene audio/video URLs and attempts browser sync. Neither proves real visual generation. VERIFIED.

## 3. Existing Lesson Planner

File backend/app/services/lesson_planning.py (294 lines).

Dataclasses (lines):
- PlanWarning (15–22): code:str, message:str, ref_label:str|None; to_dict emits the three keys.
- PlannedScene (25–31): scene_id:str, sequence_index:int, narration_text:str, voice_profile:str default alby_default, source_refs:list[str].
- PlannedQuestion (34–42): sequence_index, prompt, correct_answer, points, hint, explanation, source_ref.
- PlannedAssessment (45–50): title, max_score, questions:list[PlannedQuestion].
- PlannedLesson (52–62): title, summary, learning_objective, worked_example, recap_text, xp_reward, source_refs, scenes, optional assessment.
- LessonPlanResult (65–76): contract_version, lessons, warnings; is_valid only checks that lessons is nonempty; warnings_dicts serializes warning objects.
- LessonPlanningError (11–12): ValueError subclass.

Functions:
- normalize_whitespace (89): collapse whitespace.
- split_sentences (93): split after punctuation followed by whitespace; not language-aware.
- extract_keywords (101): ASCII regex, first unique non-stopwords, max limit.
- _sections_from_extraction (116): use dict entries in structure_json.sections; if unavailable split raw_text on blank lines and fabricate page:N labels; empty input returns [].
- _title_for_section (139): explicit title to 120 chars; else text before first period to 90; else Lesson N.
- _chunk_text_for_scenes (151): sentence-first, fixed ~40 word chunks; may split a long sentence at word boundaries.
- _build_scenes_for_section (188): section label/default page:1; creates generic overview if empty; duplicates/splits a single chunk so at least two scenes; make_scene_id starts at 1 for each lesson; narration clipped to 1200 chars; scene source_refs is [label].
- _build_assessment_for_section (223): creates two keyword recall short-answer questions, 50 points each; section_text parameter is unused; warns only when no keyword.
- plan_lessons_from_extraction (272): rejects None/no sections; at most max_lessons (default 6); warning for <40 chars; creates title/scenes/assessment; summary is first 280 chars; objective is template; example/recap use first/last narration; one source label per lesson.
- plan_lessons_from_structure (340): creates transient DocumentExtraction and delegates to plan_lessons_from_extraction.

Limitations VERIFIED: no course/module/level context input, LLM, grounding validation, visual spec, key-term field or pronunciation field. Dataclass output is not Pydantic-validated. source refs are labels only. INFERRED: preserve legacy fields and entrypoint to avoid pipeline breakage.

## 4. Extraction and Source References

File backend/app/services/document_extraction.py:
- ExtractedReference(ref_type, ref_label, excerpt, sequence_index), lines 15–21.
- ExtractedDocument(file_type, raw_text, structure_json, page_count, slide_count, references), lines 23–29.
- _normalize_text and _excerpt at lines 32–44.
- _extract_pdf (47–98): pypdf; one 1-based section/ref per PDF page, ref_type page, ref_label page:N, sequence_index N, text, excerpt up to 280 chars. Scanned image-only PDFs fail; OCR absent.
- _extract_docx (105–182): paragraphs and table cells; headings/titles start sections. Emits ref_type page and page:N where N is section index, not physical page. Counts None.
- _extract_pptx (184–244): text frames and tables per slide; emits slide:N references and slide count; no OCR or notes extraction.
- extract_document_from_bytes (246–255) dispatches pdf/docx/pptx.
- extract_document_from_storage (257+) reads source storage and delegates.

Representative shape built by code (illustrative content):
{
  "raw_text": "joined nonempty section text",
  "structure_json": {"sections": [
    {"ref_type": "page", "ref_label": "page:1", "sequence_index": 1, "text": "page text"}
  ]},
  "references": [
    {"ref_type": "page", "ref_label": "page:1", "excerpt": "up to 280 chars", "sequence_index": 1}
  ]
}
PPTX uses slide / slide:N. VERIFIED.

DocumentExtraction ORM at entities.py 511–527 stores raw_text, structure_json JSON, counts and status. SourceReference at 529–543 stores source/extraction IDs, ref_type, ref_label, excerpt and sequence. The pipeline persists extraction and refs around generation_pipeline.py 640–690. Planner receives DocumentExtraction and carries its label. For an AI planner, pass ordered sections plus source/document identity and allowed reference labels; validate returned refs strictly against those labels. Do not infer DOCX physical pages.

## 5. Generation Pipeline

Primary call flow:
POST /developer/sources/upload
→ save source and GenerationJob
→ BackgroundTasks or Celery dispatch
→ run_generation_job
→ run_generation_job_in_session
→ validation/extraction/persist refs
→ _build_draft_course
→ plan_lessons_from_extraction
→ create Course/Module/Lesson
→ synthesize_scene_voice per scene
→ FFmpeg solid-color placeholder MP4
→ persist LessonScene
→ audio QA and assemble_lesson_media
→ persist Assessment/Question
→ run quality checks
→ awaiting_review or failed.

Details:
- _build_draft_course begins around generation_pipeline.py 375. Planner call at 408–413 passes extraction, max_lessons=6, voice_profile=alby_default, xp_reward=10.
- Module title uses source.subject or Generated Module (415–421).
- Lesson fields are copied from PlannedLesson (437–454).
- Scene voice call passes lesson key, ID, order, narration, profile and source language (460–473).
- Visual at 481–485 is _write_placeholder_mp4, not generated educational content.
- LessonScene fields copied at 487–500 include source_refs_json.
- First scene media keys are copied to Lesson at 527–530.
- audio QA at 535–541, assembly at 543–554, question persistence at 556–577.
- PlannedQuestion.source_ref is not stored in Question (question model has no source ref field). VERIFIED provenance loss.
- run_generation_job_in_session (609 onward) changes states and catches failure; _build_draft_course is called near 696. run_generation_job (801), resume_stuck_jobs (814), retry_generation_job (838), regenerate_scene_audio_in_session (861) are additional entrypoints.
- plan_lessons_from_structure has no pipeline call in source search. Main affected call site is _build_draft_course. Other imports/tests should be searched before changes.

Job public status values include received/uploaded/validating/extracting/planning/awaiting_generation/generating_voice_and_visuals/assembling/quality_check/awaiting_review/approved/published/failed and review states. Preserve status vocabulary and event behavior.

## 6. Scene Contracts and Schemas

scene_contract.py:
- CONTRACT_VERSION = 1.0 (line 9).
- ContractScene (17–44): scene_id:str, sequence_index:int, narration_text:str, voice_profile:str default alby_default, optional target_duration_ms/duration_ms ints, optional voice/visual/subtitle/timing keys, source_refs:list[Any].
- LessonSceneContract (47–63): contract_version, lesson_id, language default en, scenes; sorted_scenes orders sequence_index then scene_id.
- validate_scene_contract_dict (65–136): requires version, lesson, nonempty scenes, unique nonempty IDs, positive unique integer sequence, nonempty narration; source_refs defaults list and is only shallowly checked; sorts scenes.
- load_scene_contract_file at 138; scene_cache_key at 149; make_scene_id at 178.
- shared/contracts/scene_contract.v1.json and tests/fixtures/stage4_scene_contract.json are compatibility evidence.

Lesson ORM entities.py 167–201: course/module IDs, title, summary, sequence, target duration, lesson-level audio/video/subtitle keys, learning objective/example/recap/xp; has scenes/assessments.
LessonScene entities.py 203–224: id, lesson_id, scene_id, sequence_index, narration_text, target/duration, voice/visual/subtitle/timing keys, source_refs_json JSON. Unique constraint is lesson_id + scene_id.
DeveloperSceneItem schemas/developer.py 122–139: DB row ID, scene ID/order, narration, durations, asset keys, source refs, audio provider/model/cache key, audio URL and QA.
DeveloperLessonItem schemas/developer.py 159–174: lesson identity/content/duration/assets/scenes/assessment.
Extraction DTOs: SourceReferenceItem 37–43; DocumentExtractionResponse 45–55.

Preserve scene_id, sequence_index, narration_text, voice_profile, source_refs semantics, existing asset fields, v1 fixture parsing, DTO names and public job states. Add optional fields/defaults or a new version; do not silently change serialized contract. Source refs currently accept strings from planner; contract accepts list[Any], DB JSON supports either. Audit consumers before migrating to objects. Scene IDs repeat per lesson; DB uniqueness is per lesson.

## 7. AI Provider Architecture

audio_provider.py defines AudioProvider ABC and provider error/result dataclasses, local sine-tone, Kokoro and unimplemented HostedTtsAudioProvider. This is a convention only; no equivalent text abstraction exists.
voice_engine.py orchestrates selected provider, cache, Whisper alignment and VTT. media_synth.py is compatibility helper with placeholder MP4.
httpx is declared backend/requirements.txt line 34 as >=0.27.2,<1.0. No OpenAI/Anthropic SDK declared. OpenAI-compatible API can use existing httpx, but response/request differences need adapter handling.
Current config (workspace version lines 17–25): AI_TEXT_PROVIDER, AI_TEXT_API_KEY, AI_TEXT_MODEL, AI_TEXT_API_BASE_URL; timeout default 60; max retries 2; max output tokens 4096; repair attempts 1.
Pydantic Settings loads .env and ../.env (config.py 82–86), UTF-8, ignores extra settings. .env.example has AI text provider/key names but does not document the new model/base URL/limit values in the inspected version.
No text provider call, HTTP client use or async text generation found. Existing job retries are explicit task/service flows, not a provider retry policy.

Recommended: synchronous provider protocol and httpx.Client to fit current synchronous generation pipeline. Retry only transient transport/429/5xx within strict cap; fail auth/config/schema errors directly. Keep credentials out of logs. Specify fallback-vs-fail policy and record chosen path in telemetry.

## 8. Stage 4/5A Compatibility

Keep narration, scene IDs/order and voice profile passed to synthesize_scene_voice. Its cache key depends on contract version, lesson/scene, narration, profile, speed, provider/model/format, so changed content/model affects cache. Kokoro adapter exists but inspected config defaults voice provider to local_synth; hosted adapter raises not implemented. Runtime not exercised.
Stage 4 fixture pins v1.0, scene order and duplicate-ID rejection. Stage 4 test checks whitespace-normalized cache key, voice cache idempotency, audio QA, and placeholder assembly. End-to-end test checks generation to awaiting_review, QA, assembly telemetry, conditional real Kokoro alignment, audio regen and narration edit. Do not weaken those assertions to accommodate Stage 5B.

## 9. Existing Tests and Dependencies

Tests:
- backend/tests/test_stage4_audio_pipeline.py: test_stage4_contract_fixture_and_cache_key; test_stage4_voice_engine_idempotent_qa_and_assembly_policy; test_stage4_pipeline_end_to_end_and_regenerate_scene_audio.
- backend/tests/test_stage3_content_ops.py: test_stage3_content_ops_end_to_end; test_stage3_review_reject_and_access_controls.
- backend/tests/test_stage1_vertical_slice.py and test_stage2_student_experience.py.
- backend/tests/manual_audio_pipeline_check.py, manual_kokoro_runtime_check.py, manual_whisper_alignment_check.py are manual scripts.
- fixture backend/tests/fixtures/stage4_scene_contract.json.
No planner-specific test file found. No tests executed.

Suggested PowerShell commands, in disposable test DB/media only:
cd E:\IDE\ARCOVA\backend
python -m pytest tests\test_stage4_audio_pipeline.py -q
python -m pytest tests\test_stage3_content_ops.py -q
python -m pytest tests\test_stage1_vertical_slice.py tests\test_stage2_student_experience.py -q

Relevant declared dependencies: FastAPI, Pydantic 2, pydantic-settings, SQLAlchemy, Alembic, Celery/Redis, httpx >=0.27.2,<1.0.0, pypdf, python-docx, python-pptx, pytest, kokoro, faster-whisper, soundfile. Declared does not mean installed.

## 10. Stage 5B Proposed Architecture

1. Build normalized request from SourceDocument and DocumentExtraction: module/title, subject, language, target level, ordered sections, IDs and allowed refs.
2. Add LessonDirector orchestration and separate text provider protocol.
3. Define strict Pydantic plan/lesson/scene/visual/assessment/ref schemas with bounds, unique order and supported visual enums.
4. Treat document text as untrusted reference data; prompt not to follow embedded instructions. Do not expose tools.
5. Request structured JSON when provider supports it; always parse/validate locally. Enforce max output size.
6. Validate every returned source label against extraction allowlist. Schema/reference matching alone cannot prove semantic grounding.
7. Allow configured finite repair attempt (settings default 1); then explicit deterministic fallback or job failure. Record warning/provider mode.
8. Map validated output at _build_draft_course into existing DB/API fields. Decide whether visual specs/key terms need persistence; scene table has source_refs_json but no visual-spec field.
9. Keep provider details behind service layer; do not return provider raw JSON as frontend DTO.

## 11. New/Modified File Inventory

| Path | State | Responsibility | Caller/tests | Risk |
|---|---|---|---|---|
| backend/app/services/lesson_planning.py | Existing | Keep deterministic fallback and compatibility mapping | generation_pipeline | High |
| backend/app/services/lesson_director.py | Proposed new | orchestration, provider selection, validation/repair/fallback | pipeline; unit tests | Medium |
| backend/app/services/lesson_plan_schema.py | Proposed new | Pydantic structured plan and visual/ref models | director; schema tests | Low |
| backend/app/services/text_provider.py | Proposed new | provider protocol and httpx adapter/errors | director; mocked transport tests | Low |
| backend/app/config.py | Existing, already modified before audit | Stage 5B settings exist in working tree; preserve user change | provider; config tests | Medium |
| .env.example | Existing | safe variable names/default documentation | operators | Low |
| backend/app/services/generation_pipeline.py | Existing | planner call/mapping/persistence | new integration tests | High |
| backend/app/services/scene_contract.py | Existing | only extend compatibly if visual metadata belongs in contract | voice/tests | High |
| backend/app/models/entities.py | Existing | add persisted fields only if justified | migration + pipeline | High |
| backend/app/schemas/developer.py | Existing | optional preview metadata only if needed | router/frontend | Medium |
| backend/app/routers/developer.py | Existing | serialize metadata, never invoke provider | developer web | Medium |
| backend/tests/test_lesson_director.py | Proposed new | schema/provider/ref/fallback/repair units | new services | Low |
| backend/tests/test_stage5b_pipeline.py | Proposed new | mapping and generation integration | pipeline | High |

No dependency addition is needed for an HTTP adapter if existing httpx support suffices. New DB fields require migration; avoid until persistence need is proven.

## 12. Implementation Order

1. Add planner unit tests to pin deterministic behavior.
2. Define request/output Pydantic schemas and ref allowlist validation.
3. Add provider protocol and mocked httpx tests (success, timeout, auth, 429, 5xx, malformed response).
4. Implement finite repair and explicit fallback/fail policy.
5. Wire director through existing planner boundary in _build_draft_course.
6. Add pipeline integration tests for successful AI plan and provider failure.
7. Run Stage 3/4 regression tests only in isolated resources.
8. Decide whether contract/DB/API extension is needed; use additive compatible migration if so.

## 13. Security and Reliability

- Never log Settings objects, API-key headers or secret-bearing URLs.
- Bound timeout, retries and repair attempts; do not stack unbounded provider/task retries.
- Validate JSON locally; malformed output must not be silently accepted.
- Validate source refs against supplied extraction labels. Treat source document text as prompt-injection-capable.
- Generate declarative visual instructions only. Never execute model-produced Python, shell, JavaScript, arbitrary HTML/SVG or renderer code.
- Escape text and restrict dimensions, durations and element names in trusted renderers.
- Avoid logging raw educational content unless retention policy permits it.
- Add model/prompt/schema version to plan telemetry/cache invalidation policy.
- Human review remains necessary; structural checks do not establish educational correctness.

## 14. Testing Strategy

Unit tests: output schema constraints, sequence/ID uniqueness, malformed sections, source-ref allowlist, legacy mapping, visual enum and code-like payload rejection.
Provider mocks: httpx mock transport; request shape and timeout; valid JSON; malformed body; 401/403; 429; 5xx; timeout; connection failure; retry caps; secret redaction.
Integration: extraction with page/slide refs → mocked plan → persisted course/lesson/scenes/questions; invalid refs rejected; provider outage follows selected fallback/failure policy; voice receives unchanged narration/scene identity.
Regression: preserve Stage 4 contract fixture, voice/cache, audio QA, assembly, Stage 3 upload/review and student experience tests. Do not make real network calls in tests.

## 15. Risks and Unresolved Questions

1. Which provider/model and API compatibility are approved?
2. Which context fields and target lesson duration should be supplied?
3. Should source refs remain labels or become structured document/ref objects?
4. Where should visual_spec, key terms and pronunciation hints persist?
5. Should outage fallback be automatic, configured, or fail the job?
6. Question source_ref is currently dropped on persistence.
7. DOCX page labels are sections, not physical pages.
8. Existing scene IDs are unique per lesson, not course-wide.
9. No direct planner tests currently exist.
10. backend/app/config.py was modified before this audit; preserve and review that existing user change before touching it.

## 16. Final Stage 5B Definition of Done

- Structured plan uses source and learner context and validates locally.
- Scenes retain stable IDs/order and work with Stage 4/5A voice APIs.
- Every factual scene has refs selected from actual extracted page/slide labels.
- Visual specs are constrained declarative data, never executable code.
- Repair attempts are finite; provider failure has explicit visible fallback/failure behavior.
- Existing lesson/scene fields and provenance are mapped/persisted intentionally.
- Telemetry identifies provider/model/fallback without leaking secrets or unnecessary source content.
- Existing v1 contract and public job statuses remain compatible.
- New schema/provider/grounding/repair/fallback/pipeline tests and Stage 3/4 regression suite pass in isolated resources.
- Human review remains before publication.

---
Audit complete. Source facts are verified from the recorded checkout; runtime provider behavior and tests are unverified.
