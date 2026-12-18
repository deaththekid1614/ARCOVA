# Stage 1 Handoff — ARCOVA
Date: 19 December 2026
Stage: 1
Status: complete

## 1. What was done
- Built the shared FastAPI backend (`backend/app`) with JWT auth, RBAC, institutions, courses, lessons, assessments, progress, learning events, and teacher-scoped analytics.
- Created PostgreSQL schema via Alembic (`e65dc1d1c313`, 18 tables) and idempotent seed script.
- Built Student Web (`apps/student-web`, React + TS + Vite on port 5173) with login, courses, lessons, ALBY 2D retro placeholder, lesson completion, assessment submit, and results.
- Built Teacher Web (`apps/teacher-web`, React + TS + Vite on port 5174) with login, overview metrics, course performance, student list, individual student performance, and assessment reports.
- Proven the full student <-> backend <-> teacher vertical slice with automated pytest suite (`1 passed`).

## 2. What exists now (verified)
- Backend: `uvicorn app.main:app` serves `/health`, `/auth/*`, `/student/*`, `/teacher/*`, `/docs`.
- Database: Postgres 16 + Redis 7 running via `infrastructure/docker-compose.yml`; all 18 tables migrated.
- Student Web: `npx tsc --noEmit` clean; `npx vite build` succeeded.
- Teacher Web: `npx tsc --noEmit` clean; `npx vite build` succeeded.
- Authorization verified: student cannot access `/teacher/*` (403); unrelated teacher gets 404/0 students; unauthenticated gets 401.

## 3. Seed accounts (Stage 1 test data)
- Password for all seed users: `ArcovaPass123!`
- Institution A: `Alpha Academy` (`ARCOVA-SEED-A`), Institution B: `Beta Institute` (`ARCOVA-SEED-B`)
- `teacher1@arcova.edu` — assigned to "Intro to Data Science" in Alpha Academy
- `teacher2@arcova.edu` — unrelated teacher in Beta Institute (boundary test)
- `student1@arcova.edu` — enrolled in "Intro to Data Science"
- `student2@arcova.edu` — enrolled in "Intro to Data Science"
- Assessment answers (seed): Q1 `problem`, Q2 `python`

## 4. Key files
- Backend: `backend/app/{config.py, main.py, db/session.py, models/entities.py, auth/security.py, schemas/*, routers/{auth,student,teacher}.py}`
- Migrations: `backend/alembic/versions/e65dc1d1c313_initial_schema.py`
- Seed: `backend/scripts/seed_stage1.py`
- Tests: `backend/tests/test_stage1_vertical_slice.py`
- Student Web: `apps/student-web/src/{api.ts, styles.css, pages/Login.tsx, pages/Learn.tsx, App.tsx, main.tsx}`
- Teacher Web: `apps/teacher-web/src/{api.ts, styles.css, App.tsx, main.tsx}`
- Infrastructure: `infrastructure/docker-compose.yml`
- Shared contract: `shared/contracts/scene_contract.v1.json`

## 5. Decisions applied
- Teacher can belong to multiple institutions (`institution_memberships`).
- Student assignment via course `enrollments`; `classes` table exists for cohort grouping.
- Teacher accounts created by ARCOVA staff / seed in Stage 1.
- Publication authority held by ARCOVA staff/seed (`Course.status = "published"`); teacher portal is monitoring-only.
- Assessment score stored per attempt; dashboard shows all attempts/average and labels metrics.

## 6. Scope confirmation (not touched yet)
- No AI pipeline, TTS/voice engine, video generation, 3D ALBY, or friend engine integration.
- No developer portal, XP/badges ledger, mobile app, or coding labs.
- 2D retro ALBY placeholder + audio asset keys are reserved for Stage 4/5 integration.

## 7. Next stage
Stage 2 — Student web learning experience expansion (Home / Learn / Practice / Rewards / Profile, 2D retro ALBY scenes, audio-first lesson player with subtitles, XP ledger, responsive/accessibility polish) or Stage 3 minimal content ops depending on priority. Awaiting user go.