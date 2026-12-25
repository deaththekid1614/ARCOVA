# ARCOVA 🎓

**ARCOVA** is a learning platform for students, teachers and internal content operators. Its backend manages accounts, courses, lessons, assessments and learning progress. The content operations portal can ingest supported teaching documents and run a pipeline that creates lesson plans, narration, visual scenes and assembled lesson media.

This README describes the repository as it currently exists. The three web applications and the backend are implemented. PostgreSQL and Redis are provided through Docker Compose. The `apps/student-mobile` and top-level `workers` directories are scaffolds; the mobile UI and a separate worker service are not implemented there.

## Contents 🧭✨

- [What ARCOVA does](#what-arcova-does)
- [Architecture](#architecture)
- [Content and video generation](#content-and-video-generation)
- [Repository map](#repository-map)
- [Technology](#technology)
- [Run ARCOVA locally](#run-arcova-locally)
- [Configuration](#configuration)
- [API surface](#api-surface)
- [Data and media](#data-and-media)
- [Quality checks and tests](#quality-checks-and-tests)
- [Current boundaries](#current-boundaries)
- [Project documents and examples](#project-documents-and-examples)

## What ARCOVA does 🌟

### Student portal 📚

The student web app supports sign-in, viewing assigned courses, opening lessons, watching lesson media, completing lessons, taking assessments, checking results, practicing and viewing rewards or profile information.

### Teacher portal 🧑‍🏫

The teacher web app presents assigned course and student performance data, course progress and assessment results. It uses the same API and database as the other portals.

### Developer and content operations portal 🛠️

The developer portal is the internal content workspace. Its API supports document upload and extraction, generation-job tracking, course review, lesson and scene editing, audio or visual regeneration, publication and audit history. Access is role protected, and the developer account can require MFA.

### Shared learning platform 🧩

The backend stores the shared learning model: users, institution memberships, teacher assignments, courses, modules, lessons, scenes, questions, assessments, enrollments, progress, results and generation-job records. Each portal has its own frontend code and token storage, but all three call the same API.

## Architecture 🏗️🔗

```mermaid
flowchart LR
    Student[Student Web<br/>React + Vite :5173]
    Teacher[Teacher Web<br/>React + Vite :5174]
    Developer[Developer Web<br/>React + Vite :5175]
    API[FastAPI API<br/>:8000]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Celery[Optional Celery worker<br/>backend/app/workers]
    Files[Local media and source files]
    S3[Optional S3-compatible storage]
    Text[Optional OpenAI-compatible<br/>text model]
    Voice[Kokoro local TTS<br/>or configured Groq Orpheus]
    Media[FFmpeg + Pillow<br/>2D scene renderer]

    Student --> API
    Teacher --> API
    Developer --> API
    API --> DB
    API --> Files
    API -. optional queue .-> Redis
    Redis -. optional tasks .-> Celery
    Celery --> DB
    Celery --> Media
    API --> Text
    API --> Voice
    API --> Media
    Files -. optional asset backend .-> S3
```

### Main runtime pieces 🧱⚙️

| Piece | Responsibility |
| --- | --- |
| `apps/student-web` | Student-facing React application on port `5173`. |
| `apps/teacher-web` | Teacher-facing React application on port `5174`. |
| `apps/developer-web` | Internal content operations application on port `5175`. |
| `backend/app` | FastAPI routes, authentication, database access, planning and generation services. |
| PostgreSQL | Durable application records, course content, generation jobs and audit information. |
| Redis | Broker and result backend when optional Celery dispatch is enabled. |
| `backend/media` | Local generated media by default, including audio, video and subtitles. |
| Optional object storage | S3-compatible asset persistence when configured. |

The frontends currently set their API base URL to `http://127.0.0.1:8000`. The API configures local CORS access for the three Vite ports. The Compose file starts only PostgreSQL and Redis; it does not build or start the API or frontends.

## Content and video generation 🎬🪄

The normal upload-to-review path is coordinated by `backend/app/services/generation_pipeline.py`. It is a sequence of application services, with LangGraph used for the lesson-planning and visual-storyboard roles. LangGraph does not replace the generation pipeline or own database persistence.

```mermaid
sequenceDiagram
    actor Operator
    participant Web as Developer portal
    participant API as FastAPI / Developer router
    participant DB as PostgreSQL
    participant Extract as Document extractor
    participant Plan as LangGraph planning flow
    participant TTS as Voice engine
    participant Visual as Visual engine
    participant Assemble as FFmpeg assembly and QA

    Operator->>Web: Upload PDF, DOCX or PPTX with module details
    Web->>API: Create source document and generation job
    API->>DB: Store source metadata and job state
    API->>Extract: Extract text, structure and source references
    Extract->>DB: Save extraction and references
    API->>Plan: Create lesson plan and scene storyboards
    Plan-->>API: Validated plan or deterministic fallback
    API->>TTS: Synthesize narration and timing data per scene
    API->>Visual: Render visual beats per scene
    API->>Assemble: Align scenes, narration and captions
    Assemble-->>API: Assembled assets and quality results
    API->>DB: Save lessons, scenes, assets and job events
    API-->>Web: Expose draft for review and publication
```

### Pipeline stages 🔄

1. **Upload and validate** — The developer portal sends a supported source document and module metadata. The backend checks the file and records source information.
2. **Store and extract** — The original file is stored locally by default. The extractor supports PDF, DOCX and PPTX and records extracted text, structure and references such as pages or slides.
3. **Plan lessons** — The Lesson Director creates a structured plan. Source references and lesson output are validated before the plan is adapted to the existing course-generation structures.
4. **Plan visuals** — The Visual Director assigns visual beats and styles to lesson scenes. Planning is coordinated through a small LangGraph with lesson-planning and visual-storyboard nodes.
5. **Create narration** — The voice engine produces scene audio. The default configuration selects local Kokoro. The code also has a Groq Orpheus adapter; a hosted voice setting requires a key and provider access. Word timing and subtitles are generated or aligned by the voice pipeline.
6. **Render visuals** — The current visual engine uses Pillow and FFmpeg to produce 2D educational scenes. It can render diagrams, flow-like layouts, text and code panels. This is a deterministic renderer, not a general-purpose text-to-video diffusion model.
7. **Assemble and check** — The assembly service synchronizes the scene visuals with narration, combines audio and subtitles, and runs media checks for streams, duration and caption timing. Audio quality checks are also available in the pipeline.
8. **Review and publish** — Generated content is a draft for internal review. Developer operations can edit lesson or scene content, regenerate scene media, review a course and publish it. Published courses with suitable access become visible through the student portal.

The job records expose progress through stages such as validation, extraction, planning, generation, assembly, quality checking and review. Errors and transitions are recorded for inspection in the developer workspace.

### AI and fallback behavior 🤖🛟

- `AI_TEXT_PROVIDER` is blank in `.env.example`. Without text-provider configuration, the Lesson Director can use its deterministic fallback.
- The text adapter is an OpenAI-compatible HTTP client configured with provider, model, base URL and API key settings.
- `AI_VOICE_PROVIDER` defaults to `kokoro`. Kokoro is local model-backed TTS and may download model files on first use.
- `AI_VIDEO_PROVIDER` is present in settings, but the documented render path uses ARCOVA’s Pillow/FFmpeg visual engine. This setting alone does not mean a hosted video-generation service is active.
- API keys belong in the ignored root `.env` file. Never commit secrets or put them in this README.

## Repository map 🗂️🧭

```text
ARCOVA/
├── README.md                         # This architecture and setup guide
├── .env.example                      # Safe local configuration template
├── .gitignore                        # Excludes secrets, caches and runtime media
├── ai_pipeline/
│   └── voice_engine/
│       ├── kokoro_provider.py        # Local Kokoro voice provider
│       └── whisper_aligner.py        # Optional word alignment integration
├── apps/
│   ├── student-web/                  # Student React + Vite app (port 5173)
│   │   └── src/
│   │       ├── App.tsx               # Routes and app shell
│   │       ├── api.ts                # Student API client and types
│   │       ├── components/           # Shared UI, including lesson player
│   │       └── pages/                # Home, Learn, Practice, Rewards, Profile, Login
│   ├── teacher-web/                  # Teacher React + Vite app (port 5174)
│   │   └── src/                      # App, API client, styles and entry point
│   ├── developer-web/                # Internal operations React + Vite app (port 5175)
│   │   └── src/                      # Upload, jobs, courses, review and audit UI
│   └── student-mobile/               # Scaffold only; no mobile app implementation yet
├── backend/
│   ├── requirements.txt              # Python dependencies and version ranges
│   ├── alembic.ini                   # Database migration configuration
│   ├── alembic/
│   │   └── versions/                 # Versioned PostgreSQL schema migrations
│   ├── app/
│   │   ├── main.py                   # FastAPI app, CORS, startup and health route
│   │   ├── config.py                 # Environment-backed settings
│   │   ├── auth/                     # Login, role and MFA security helpers
│   │   ├── db/                       # SQLAlchemy session and DB connection
│   │   ├── models/                   # SQLAlchemy entities
│   │   ├── schemas/                  # Pydantic request and response schemas
│   │   ├── routers/                  # Auth, student, teacher, developer and media APIs
│   │   ├── services/                 # Application, planning and media services
│   │   └── workers/                  # Celery app and optional task definitions
│   ├── scripts/                      # Seed scripts for staged demo data
│   └── tests/                        # Automated and manual checks
├── docs/                             # Audits, implementation reports and contracts
├── examples/                         # Reviewable generated video/audio examples
├── Handoffs/                         # Stage handoffs and architecture notes
├── infrastructure/
│   └── docker-compose.yml            # PostgreSQL 16 and Redis 7 only
├── shared/
│   ├── contracts/                    # Shared scene contract JSON
│   └── types/                        # Shared types scaffold
├── workers/
│   └── .gitkeep                      # Reserved top-level worker directory
└── scripts/                          # Root-level utility scripts (if populated)
```

### Backend service map 🧩

| File or group | Role |
| --- | --- |
| `app/main.py` | Builds the API, enables local CORS, mounts routers and exposes `/health`. |
| `app/routers/auth.py` | Login, current-user details and MFA setup/status actions. |
| `app/routers/student.py` | Student courses, course detail, lessons, completion, assessments, results, practice, rewards and profile. |
| `app/routers/teacher.py` | Teacher dashboard, assigned courses, student performance and assessment reporting. |
| `app/routers/developer.py` | Source upload, extraction, generation jobs, course preview/edit/review, scene editing/regeneration, publishing and audit operations. |
| `app/routers/media.py` | Serves local or remote media assets and supports signed media links. |
| `app/models/entities.py` | SQLAlchemy entities for the application and content lifecycle. |
| `app/services/document_extraction.py` | Extracts supported document content and source references. |
| `app/services/lesson_director.py` | AI lesson planning, validation and deterministic fallback behavior. |
| `app/services/lesson_planning_orchestrator.py` | Coordinates lesson and visual planning with LangGraph. |
| `app/services/visual_director.py` | Builds scene-level visual storyboards. |
| `app/services/generation_pipeline.py` | Owns job progression, persistence, retries and end-to-end course generation. |
| `app/services/voice_engine.py` and `audio_provider.py` | Scene narration, audio assets, timings and subtitles. |
| `app/services/visual_engine.py` | 2D scene rendering through Pillow and FFmpeg. |
| `app/services/assembly.py` | Scene assembly, audio/video synchronization and subtitle combination. |
| `app/services/audio_qa.py` and `video_qa.py` | Audio and final-video quality checks. |
| `app/services/asset_storage.py` and `media.py` | Local media access and optional S3-compatible asset storage. |
| `app/workers/` | Celery application and tasks for optional background job dispatch. |

## Technology 🧰💻

### Backend 🐍🚀

- Python
- FastAPI and Uvicorn
- Pydantic and Pydantic Settings
- SQLAlchemy and Alembic
- PostgreSQL with Psycopg
- Redis and Celery for optional task dispatch
- LangGraph for the planning flow
- HTTPX for OpenAI-compatible text requests
- Pillow and FFmpeg for visual rendering, transcoding and assembly
- Kokoro and faster-whisper dependencies for local narration and alignment workflows
- `pypdf`, `python-docx` and `python-pptx` for document extraction

### Web applications 🌐⚛️

- React 18
- TypeScript
- Vite
- Separate package manifests and lockfiles per portal

## Run ARCOVA locally 🚀🛠️

These steps start the supporting services and each app as a separate process. Keep a terminal open for each long-running service.

### 1. Prepare configuration 📝🔐

From the repository root in PowerShell:

```powershell
Copy-Item .env.example .env
```

The sample file is intended for local development. Review it before using any non-local environment. Leave secrets out of Git.

### 2. Start PostgreSQL and Redis 🐘📮

Docker Desktop must be running:

```powershell
docker compose -f infrastructure/docker-compose.yml up -d
```

The Compose file exposes PostgreSQL on `5432` and Redis on `6379`. It creates persistent Docker volumes for their data.

### 3. Create the backend environment and install Python packages 🐍📦

From the repository root:

```powershell
python -m venv backend\.venv
.\backend\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

If PowerShell blocks virtual-environment activation, use the environment interpreter directly:

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 4. Apply database migrations 🗃️⬆️

Run this after PostgreSQL is healthy and `.env` contains the intended local `DATABASE_URL`:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Database schema changes are managed under `backend/alembic/versions`. The API startup bootstrap does not replace applying migrations.

### 5. Start the API 🔌💚

From the `backend` directory:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Useful local endpoints:

- Health: `http://127.0.0.1:8000/health`
- Interactive API documentation: `http://127.0.0.1:8000/docs`
- OpenAPI schema: `http://127.0.0.1:8000/openapi.json`

### 6. Start each web portal 🖥️🌍

Open a separate terminal per app. Run `npm install` the first time, then start Vite:

```powershell
Set-Location apps\student-web
npm install
npm run dev
```

```powershell
Set-Location apps\teacher-web
npm install
npm run dev
```

```powershell
Set-Location apps\developer-web
npm install
npm run dev
```

The local addresses are:

| Portal | Address |
| --- | --- |
| Student | `http://127.0.0.1:5173` |
| Teacher | `http://127.0.0.1:5174` |
| Developer Ops | `http://127.0.0.1:5175` |
| API | `http://127.0.0.1:8000` |

The repository contains seed scripts in `backend/scripts` for staged demo data. Inspect the relevant seed file and environment before running it; seed scripts write database records.

### Optional: use the Celery worker 🧵⚡

The default `USE_CELERY_WORKER` setting is `False`, so generation dispatch can run through FastAPI background tasks. To route configured jobs through Celery, set `USE_CELERY_WORKER=true` in `.env`, ensure Redis is running, then start a worker from the `backend` directory:

```powershell
.\.venv\Scripts\python.exe -m celery -A app.workers.celery_app.celery_app worker --loglevel=INFO --pool=solo
```

`--pool=solo` is useful for local Windows development. The task definitions live in `backend/app/workers`; the top-level `workers/` directory is not the worker implementation.

## Configuration ⚙️🔑

The root `.env.example` lists supported settings. Important groups include:

| Group | Settings | Purpose |
| --- | --- | --- |
| Application and database | `APP_ENV`, `DATABASE_URL` | Runtime mode and PostgreSQL connection. |
| Queue | `REDIS_URL`, `USE_CELERY_WORKER` | Redis URL and optional Celery dispatch. |
| Authentication | `JWT_SIGNING_KEY`, token expiry and MFA settings | Signed login tokens and MFA behavior. Set a unique signing key outside local development. |
| File and asset storage | `SOURCE_STORAGE_DIR`, `MEDIA_DIR`, `ASSET_STORAGE_BACKEND`, `OBJECT_STORAGE_*` | Local source/media paths or S3-compatible asset storage. |
| Text planning | `AI_TEXT_PROVIDER`, `AI_TEXT_API_KEY`, `AI_TEXT_MODEL`, `AI_TEXT_API_BASE_URL` | Optional OpenAI-compatible text model used by planning services. |
| Voice | `AI_VOICE_PROVIDER`, `KOKORO_*`, `GROQ_*`, `WHISPER_*` | Voice provider, voice selection and optional alignment configuration. |
| Rendering | `VISUAL_ENGINE`, `VIDEO_ENGINE`, `VISUAL_RENDER_*`, `ASSEMBLY_VIDEO_FPS` | Local scene renderer, FFmpeg output and resolution/timing. |
| Job limits | `CELERY_WORKER_CONCURRENCY`, `CELERY_TASK_*` | Optional worker concurrency and task deadlines. |

For generation with a hosted text provider, set the provider name, model, API base URL and key according to that service. No actual key should be placed in a tracked file. With no text provider configured, deterministic planning fallback is available.

Kokoro may require an initial model download and additional local runtime dependencies. FFmpeg and `ffprobe` should be installed and available on `PATH` for rendering and media checks.

## API surface 🔌📡

All portals call the same API. The main route groups are:

| Prefix | Audience | Examples of responsibilities |
| --- | --- | --- |
| `/auth` | All portals | Login, `/me`, MFA status/setup/enable. |
| `/student` | Students | Courses, course detail, lessons, completion, assessments, results, home, practice, rewards and profile. |
| `/teacher` | Teachers | Dashboard, assigned courses, course performance, students and assessment results. |
| `/developer` | Internal operators | Source documents, generation jobs, course preview/edit/review/publish, scene editing/regeneration, assignments and audit logs. |
| `/media` | Authenticated or signed media access | Streams media by asset key. |
| `/health` | Operations | Basic API and environment health response. |

Role checks are applied by API routes. The frontends store their tokens separately in browser storage, using portal-specific keys.

## Data and media 💾🎞️

### Database 🐘

SQLAlchemy entities are defined in `backend/app/models/entities.py`; Alembic migrations are in `backend/alembic/versions`. The data model includes:

- Users, roles, institution memberships and teacher assignments
- Courses, modules, lessons and lesson scenes
- Questions, assessments, attempts, answers and results
- Student enrollments, lesson progress and learning events
- Rewards, XP, streaks and badges
- Uploaded source documents, extraction records and source references
- Generation jobs, attempts, status events and publication review data
- Audit log records

### Files and generated assets 📁🎧🎥

- Uploaded source files are stored under the configured source storage directory; the default is `backend/storage/sources`.
- Generated media is stored under the configured media directory; the default is `backend/media`.
- Scene audio, rendered video, subtitles and assembled lesson outputs are keyed by their relative asset paths.
- Local storage is the default. S3-compatible asset storage can be enabled with the corresponding object-storage settings.
- Review examples are in `examples`. Runtime media under `backend/media` is ignored by Git.

## Quality checks and tests ✅🧪

The test suite is under `backend/tests`. It includes stage-level backend coverage for the student experience, content operations, audio pipeline, visual rendering, asset storage and provider integrations. Files named `manual_*_check.py` are manual runtime checks.

Run targeted or full backend tests from `backend` with the project environment activated:

```powershell
python -m pytest
```

Build a frontend from its own directory:

```powershell
npm run build
```

The generated media pipeline also performs runtime checks during assembly. These include valid audio/video streams, duration alignment and subtitle cues that fit the final video. A successful app build does not by itself validate external API credentials, model downloads, database availability or a complete upload-to-publication workflow.

## Current boundaries 🧱📍

- `apps/student-mobile` contains a placeholder only; there is no mobile application implementation yet.
- `workers/` at the repository root is a placeholder. The implemented Celery app and task modules are under `backend/app/workers`.
- Docker Compose starts PostgreSQL and Redis only. It does not start the API, Celery worker or web portals.
- The default visuals are locally rendered 2D instructional graphics. ARCOVA does not currently render arbitrary cinematic footage through a video diffusion model in this path.
- Hosted model access depends on a valid local `.env` configuration, account access, quotas and provider availability.
- The deterministic lesson fallback keeps generation planning usable when a text model is not configured or its response cannot be used. It does not guarantee the same depth as a working text model.
- Local Kokoro quality and speed depend on machine resources and whether its model files are already available.
- Publication, portal visibility and media delivery also depend on valid database records, course access assignments and a running API.

## Project documents and examples 📎🎨

- `docs/` contains implementation reports, audits and the shared scene contract documentation.
- `Handoffs/` contains stage handoffs and architecture notes for continued development.
- `shared/contracts/scene_contract.v1.json` is the JSON scene-contract artifact.
- `examples/Module 2 - 2D Animated Concept Explainer.mp4` is a generated concept-explainer sample.
- `examples/Deep Learning Lab Experiment 9 - Code Walkthrough.mp4` is a source-grounded code walkthrough sample with accompanying audio, captions, preview image and JSON details.

For development changes, keep route schemas, API clients, persistence, scene metadata and media keys aligned. Prefer the existing service boundaries, preserve the source-reference trail through planning, and do not commit `.env`, uploaded source files or runtime-generated media.
