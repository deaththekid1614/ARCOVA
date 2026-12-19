# Stage 2 Handoff — ARCOVA
Date: 19 December 2026
Stage: 2
Status: complete

## 1. What was done
- Extended shared backend with Stage 2 schema: `lesson_scenes`, `xp_ledger`, `badges`, `student_badges`, `streaks`, plus lesson learning fields (`learning_objective`, `worked_example`, `recap_text`, `xp_reward`) and question support fields (`hint`, `explanation`).
- Added server-authoritative gamification service: idempotent XP ledger, rank/ALBY progression, recovery-friendly streaks, automatic badge awarding.
- Added signed, time-limited media delivery (`/media/{asset_key}` with HMAC token + path-traversal protection) for audio, subtitles, timings, and visuals.
- Extended student API: `/student/home`, `/student/practice`, `/student/rewards`, `/student/profile`, enriched `/student/lessons/{id}` with scenes + signed URLs, and XP hooks on lesson complete / assessment submit.
- Built Stage 2 Student Web: 5-tab navigation (Home, Learn, Practice, Rewards, Profile), audio-first `LessonPlayer` with scene strip, speed control, replay, captions/subtitles, synced muted video + 2D retro ALBY fallback, and 2D retro `AlbyMentor`.
- Generated local Stage 2 placeholder media (4 WAV audio scenes, 4 VTT subtitles, 4 word-timing JSONs, 4 MP4 placeholder visuals) shaped by `shared/contracts/scene_contract.v1.json`.

## 2. What exists now (verified)
- Backend OpenAPI: 21 paths mounted including `/media/{asset_key}`, `/student/home`, `/student/practice`, `/student/rewards`, `/student/profile`, and all Stage 1 auth/student/teacher routes.
- PostgreSQL schema migrated via Alembic revision `654ee77221ce` (`stage2_learning_experience`); 23 DB tables total.
- Seed script `backend/scripts/seed_stage2.py` resets Stage 1 base and enriches Stage 2 scenes/XP/badges/media idempotently.
- Automated tests:
  - `pytest tests/test_stage2_student_experience.py -v` -> 1 passed
  - `pytest tests/test_stage1_vertical_slice.py -v` -> 1 passed (zero regression)
- Frontend build/type checks:
  - `apps/student-web`: `npx tsc --noEmit` clean; live browser check confirmed working.
  - `apps/teacher-web`: unchanged, still builds clean against shared backend.
- Anti-clash boundaries preserved: 2D retro ALBY only; no friend 3D/video engine code added; media engine slots use contract keys and config flags (`VISUAL_ENGINE`, `VIDEO_ENGINE`).

## 3. Key files added/updated
- Backend config & models:
  - `backend/app/config.py`
  - `backend/app/models/entities.py`
  - `backend/app/models/__init__.py`
  - `backend/alembic/versions/654ee77221ce_stage2_learning_experience.py`
- Backend schemas & services:
  - `backend/app/schemas/student.py`
  - `backend/app/services/__init__.py`
  - `backend/app/services/gamification.py`
  - `backend/app/services/media.py`
- Backend routers & wiring:
  - `backend/app/routers/media.py`
  - `backend/app/routers/student.py`
  - `backend/app/main.py`
- Backend seed & tests:
  - `backend/scripts/seed_stage2.py`
  - `backend/tests/test_stage2_student_experience.py`
- Student Web:
  - `apps/student-web/src/api.ts`
  - `apps/student-web/src/styles.css`
  - `apps/student-web/src/components/AlbyMentor.tsx`
  - `apps/student-web/src/components/LessonPlayer.tsx`
  - `apps/student-web/src/pages/Home.tsx`
  - `apps/student-web/src/pages/Learn.tsx`
  - `apps/student-web/src/pages/Practice.tsx`
  - `apps/student-web/src/pages/Rewards.tsx`
  - `apps/student-web/src/pages/Profile.tsx`
  - `apps/student-web/src/App.tsx`
- Generated local media (git-ignored / local placeholder only):
  - `backend/media/audio/lesson_001|002/scene_001|002.wav` + `.timings.json`
  - `backend/media/subtitles/lesson_001|002/scene_001|002.vtt`
  - `backend/media/video/lesson_001|002/scene_001|002.mp4`

## 4. Seed accounts & test state
- Password for all seed users: `ArcovaPass123!`
- `student1@arcova.edu` — enrolled in "Intro to Data Science"
- `student2@arcova.edu` — enrolled in "Intro to Data Science"
- `teacher1@arcova.edu` — assigned to "Intro to Data Science"
- `teacher2@arcova.edu` — unrelated teacher (boundary test)
- Assessment answers: Q1 `problem`, Q2 `python`
- XP rules active:
  - Lesson complete: +10 XP (idempotent per student+lesson)
  - Assessment submit: +15 XP base, +10 bonus at >=80% (idempotent per student+assessment)

## 5. Decisions & boundaries applied
- Audio is the duration authority; player syncs muted video/2D visual to audio playback.
- Missing/bad media tokens return 401; token-to-key mismatch returns 403; missing file returns 404.
- Teachers only see assigned students/courses; students only see published enrolled courses; teacher cannot call `/student/*` (403); unauthenticated gets 401.
- XP is backend-owned, append-only ledger with idempotency keys; no XP charged for hints, explanations, retries, or practice.
- Streak credit only on meaningful learning actions (lesson completion / assessment submit), not app open.
- Privacy summary shown in Profile; no invasive tracking.

## 6. Known limitations / deferred work
- Local placeholder audio is generated sine tones + static 2D/MP4 placeholders; real TTS audio pipeline and word-level alignment belong to Stage 4 (audio track).
- Friend A's 3D ALBY/visuals and Friend B's real video generator are not integrated yet; they plug into the same scene contract in Stage 5 via config flags.
- Object storage (S3-compatible) is stubbed locally via `MEDIA_DIR` + signed `/media/*`; production storage/S3 swap is infrastructure later.
- Developer portal, coding labs, adaptive BKT/spaced repetition, mobile app remain future stages.

## 7. Next stage entry checklist
- Stage 3 (Minimum internal content operations) or Stage 4 (Audio pipeline against fixture scripts) can begin.
- Backend tests must remain green before/after any Stage 3/4 changes.
- Keep `scene_contract.v1.json` versioned; bump version if any breaking schema change is required.
- Preserve Stage 1/2 live flows and existing test coverage.

## 8. Scope confirmation
- No friend 3D/video engine code added.
- No full developer portal or mobile app started.
- No fake/planned features presented as completed.