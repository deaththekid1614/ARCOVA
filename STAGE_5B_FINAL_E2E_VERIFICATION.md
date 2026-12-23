# ARCOVA Stage 5B Final End-to-End Verification

**Date:** 2026-12-24 (Asia/Calcutta)

## Final result summary

| Verification item | Result | Evidence |
|---|---|---|
| Isolated database setup | **PASS** | Started existing Docker Compose PostgreSQL service; created unique database `arcova_stage5b_verify_ebff9780b1` after verifying loopback maintenance DB and CREATE DATABASE privilege. |
| Stage 5B migration | **PASS** | Alembic upgraded only the isolated database through `6c016bce0be4`; SQLAlchemy inspection confirmed nullable `lesson_scenes.director_metadata_json`. |
| Actual deterministic-fallback pipeline | **PASS** | Real `run_generation_job_in_session` generated 2 lessons and 4 scenes; job reached `awaiting_review`; audio QA and assembly passed. Job metadata reports `used_fallback=true`, `used_ai=false`. |
| Actual AI-plan pipeline with external provider stub | **PASS** | The real pipeline, Lesson Director validation, adapter, persistence, media/audio assembly and QA ran using a fixture text-provider stub. Generated 2 lessons and 4 scenes. Stub use is not proof of a configured provider. |
| Scene metadata persistence and retrieval | **PASS** | Each of 4 AI-plan scenes had the expected scene-specific visual/key-term metadata in `director_metadata_json`, matched by lesson index, scene ID and sequence index. Job-level metadata retained two lessons and AI/fallback flags. |
| Student scene serialization | **PASS** | `_build_scene_public` returned metadata and preserved narration, duration, source refs, audio/video/subtitle/word-timing URLs. Prior targeted check confirmed legacy missing metadata defaults to `None`. |
| Developer scene serialization | **PASS** | `_serialize_scene` returned the same metadata and retained existing narration/duration/source/media fields; audio QA was passing. |
| Student/developer authenticated HTTP endpoints | **NOT TESTED** | Serializer functions were exercised against generated DB rows; no authenticated HTTP request to these endpoints was made in this pass. |
| Teacher router import | **PASS** | Passed in the earlier targeted runtime check. No teacher code was changed. |
| Configured AI provider | **NOT TESTED** | Current settings check found no provider, key, model or base URL configured. No credentials were invented and no real provider request was made. |
| Stage 4 regression tests | **PASS** | `tests/test_stage4_audio_pipeline.py`: 3 passed, 4 warnings, 21.37s. |
| Stage 3 regression tests | **PASS** | `tests/test_stage3_content_ops.py`: 2 passed, 6 warnings, 19.18s. |

## Isolation and Docker setup

The earlier block was caused by PostgreSQL not running at `localhost:5432`. Started only the existing Compose PostgreSQL service:

```powershell
docker compose -f infrastructure/docker-compose.yml up -d postgres
```

Docker reported `arcova-postgres` started. Health check became `healthy`; `docker exec arcova-postgres pg_isready -U arcova -d arcova` reported accepting connections. Redis was not started.

Created isolated database: `arcova_stage5b_verify_ebff9780b1`.

Test-only media and source directories:

- `backend/media_stage5b_verify_ebff9780b1`
- `backend/storage_stage5b_verify_ebff9780b1`

The configured application database `arcova` was not migrated or used for test writes. No existing media directory was reused or deleted. Isolated DB and artifacts were retained.

## Migration command and result

Ran `python -m alembic upgrade head` in a subprocess with `DATABASE_URL` set in-process to the unique verification database. No credentials or full URL were printed. Alembic applied the initial, Stage 2, Stage 3 and Stage 5B migrations to the isolated database; exit code 0. Column inspection confirmed `director_metadata_json` exists and is nullable.

## Pipeline checks

### Deterministic fallback

Used a two-heading DOCX source, the actual document extraction and generation pipeline, `AI_TEXT_PROVIDER` explicitly disabled, and `AI_VOICE_PROVIDER=local_synth`. Result: 2 lessons, 4 scenes (2 per lesson), `awaiting_review`, audio QA passed, assembly passed, and fallback recorded in `job.metadata_json["lesson_director"]`.

### AI-plan pipeline path

No external text-provider configuration was present. Used a deterministic fixture provider as the external-service stub; the pipeline, director, structured validation, adapter, lesson/scene persistence, metadata matching, voice generation, assembly and QA remained real. The fixture returned 2 lessons, 2 scenes each, distinct visual specs and key terms, and required assessments. Result: 2 lessons and 4 scenes, correctly ordered; all four scene metadata objects matched the expected lesson/scene; job-level metadata reported AI used and fallback false.

## Bug found and fixed

The real DB extraction uses UUID objects for `source_document_id` and extraction `id`. `LessonDirectorRequest` defines these optional IDs as strings. Pydantic rejected the UUID objects during request preparation, causing the pipeline to fall back before reaching the provider. Updated `_build_request()` in `backend/app/services/lesson_director.py` to stringify non-null IDs. After the change, the fixture-provider plan validated and the full pipeline pass persisted the expected metadata.

One early fixture-provider pipeline attempt also fell back because the fixture omitted required assessments; this was a test-fixture issue. The fixture was corrected to include assessments, and the subsequent full pipeline run passed. Production QA behavior was not changed.

## Regression test commands and results

Both commands ran under the backend virtual environment, with the child test process pointed at the isolated DB/media/source directories and text provider disabled:

```powershell
cd E:\IDE\ARCOVA\backend
.\.venv\Scripts\python.exe -m pytest tests/test_stage4_audio_pipeline.py -q
# 3 passed, 4 warnings in 21.37s

.\.venv\Scripts\python.exe -m pytest tests/test_stage3_content_ops.py -q
# 2 passed, 6 warnings in 19.18s
```

Warnings were existing FastAPI `on_event` deprecations and short test OTP-secret warnings. No test failed.

## Outstanding items

- A real configured AI provider was not testable because provider credentials/settings were absent.
- Student and developer serializer functions passed against persisted generated rows; authenticated HTTP endpoint requests were not performed in this pass.
- Full Stage 5B verification is substantially exercised locally, including migration, real fallback pipeline, stubbed AI pipeline, persistence, serialization, and Stage 3/4 regressions. Provider integration with a real credential remains pending.
