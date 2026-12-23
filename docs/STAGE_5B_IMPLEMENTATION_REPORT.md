# ARCOVA Stage 5B Implementation Report

## Work completed

- Added optional `director_metadata: dict[str, Any] | None = None` to `ScenePublic` in `backend/app/schemas/student.py`.
- Updated `_build_scene_public()` in `backend/app/routers/student.py` to return `scene.director_metadata_json`. Existing narration, source refs, audio/video/subtitle URLs, word timing URL, and duration fields remain present.
- Tightened Stage 5B `LessonPlanOutput` validation in `backend/app/services/lesson_plan_schema.py`. Lesson and scene sequence indices must now appear consecutively in response order. This prevents metadata from becoming associated with the wrong scene when the pipeline matches records using lesson position, scene ID, and sequence index.

## Checks performed

- Parsed 15 relevant Stage 5B, student, teacher, and pipeline Python modules with Python's AST parser; passed.
- Ran source assertions confirming the student schema retains the existing Stage 5A scene fields and the router serializes director metadata; passed.
- Ran a Pydantic check: ordered lesson/scene output was accepted, and shuffled lesson/scene output was rejected; passed.
- Tried a runtime check covering student serialization, developer/teacher imports, pipeline import, and deterministic fallback. It was blocked because the active Python environment does not have `email-validator` and `sqlalchemy` installed. No packages were installed.
- No full tests or end-to-end generation were run.

## Migration

The migration `backend/alembic/versions/6c016bce0be4_add_lesson_scene_director_metadata.py` remains unapplied. No migration command was run.

## Existing work left untouched

The pre-existing Stage 5B work in provider, planner, pipeline, model, developer API, and migration files was inspected but not rewritten. The existing modification to `backend/app/config.py` was also left untouched. No teacher endpoints or schemas were changed.

## Remaining verification

- Install the declared backend dependencies in the intended environment, then run focused student serialization and provider-fallback tests.
- Apply the migration only through the project's planned database process.
- Run an end-to-end generation against an isolated test database and media directory before claiming Stage 5B complete.
