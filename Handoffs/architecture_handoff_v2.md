# ARCOVA Architecture Handoff
## Student Web · Teacher Web · Internal Developer Platform · Future Mobile App

| Document field | Value |
|---|---|
| Product | **ARCOVA** |
| Tagline | The AI Learning Universe |
| AI mentor | **ALBY** 🦉 |
| Version | 2.0 |
| Date | 18 December 2026 |
| Status | Proposed implementation blueprint |
| Priority | Student and teacher web apps first; mobile app later; full developer analytics portal last |

> **Purpose:** This is the working architecture handoff for building ARCOVA as one connected education platform. It replaces the earlier assumption that the first student experience would be mobile-first. The first release is web-first, while preserving a clean path to Android and iOS.

---

# 1. The product in one page

ARCOVA is an AI-powered learning platform for institutions, teachers and students. A teacher sends their teaching module to the ARCOVA team by email. An authorised ARCOVA developer/operator uploads that module through the internal platform. The AI pipeline processes it and generates the learning content. After quality checks and approval, the published module becomes available to the right students. Students learn through the student portal. Their activity and results are recorded and displayed in the teacher portal.

The platform has **three distinct portals** and a future mobile app:

1. **Student portal (web):** the learner-facing product. This is the first priority.
2. **Teacher portal (web):** teachers sign in with their teacher email and password and monitor students assigned to their courses/classes. This is also a first-release priority.
3. **Developer portal (internal web):** ARCOVA's own operations and control centre. It receives teacher-submitted modules, starts and monitors AI generation, manages publishing, institutions and platform analytics. Build the complete dashboard later, but provide the minimum secure upload/processing capability needed for the first end-to-end workflow.
4. **Student mobile app (later):** Android/iOS client using the same backend, accounts, course data, progress and XP as the student web portal. It is not a separate product or database.

These are **portals/applications**, not three network ports. They can be deployed as separate web applications or as separate routes/subdomains while sharing one backend.

## The end-to-end workflow

```text
Teacher sends module to ARCOVA by email
                 |
                 v
ARCOVA operator uploads the file in Developer Operations
                 |
                 v
Backend stores source file and creates a generation job
                 |
                 v
AI extracts, structures and plans the lessons
                 |
                 v
Voice engine + Video/visual engine work independently
                 |
                 v
Integration engine synchronises scenes, narration and subtitles
                 |
                 v
Automated quality checks + human review/approval
                 |
                 v
Authorised publisher publishes the course/module
                 |
                 v
Student portal displays the published content to enrolled students
                 |
                 v
Students learn, answer, practise and earn XP
                 |
                 v
Backend records learning events and calculates progress
                 |
                 v
Teacher portal displays assigned students' performance
```

**Non-negotiable principle:** all three portals read and write to the same authoritative backend. Student progress must not be copied manually from the student portal into the teacher portal. A student's submitted answer or completed lesson is stored once and becomes visible to an authorised teacher through the backend.

---

# 2. Portals, users and responsibilities

## 2.1 Student portal: first priority

The student portal is the actual learning product. It must work well in a desktop and mobile browser before a native mobile app is started.

### Main student experience

- Secure student sign-in and profile.
- Home page showing current courses, continue-learning action, progress and daily learning goals.
- Course/module catalogue showing only content the student is allowed to access.
- Structured learning journey with halls, units, lessons and levels.
- Lesson player for AI-generated video, narration, subtitles, replay and playback speed.
- ALBY mentor presentation, initially with a practical 2D/animated or video-based implementation if the full 3D runtime is not ready.
- Interactive knowledge checks and assessments.
- Practical/coding exercises as a later controlled capability; untrusted code must never run inside the main API process.
- Lesson completion, XP, badges, rank progression and revision prompts.
- Student results and personal learning history.
- Responsive layout so the web app remains usable on phones, even before the native app exists.

### Student navigation

Recommended first web navigation:

- **Home:** continue learning, assigned courses, progress summary.
- **Learn:** courses, halls, units and lessons.
- **Practice:** quizzes and available exercises.
- **Rewards:** XP, badges, ranks and ALBY progression.
- **Profile:** account, settings and privacy controls.

The student can only access a module when it is published and the student has a valid enrolment/access entitlement.

## 2.2 Teacher portal: first priority

The teacher portal is a separate authenticated web application or clearly separated application area. Teachers sign in using their **teacher email address and password**. Authentication is handled by the shared backend, not by a separate teacher database.

### Teacher dashboard

The dashboard should answer: *Which students are learning, how far have they progressed, where are they struggling, and what results are they getting?*

Recommended dashboard sections:

1. **Overview**
   - Total students assigned to the teacher.
   - Active students in a selected date range.
   - Assigned courses/modules.
   - Average course completion.
   - Average assessment score.
   - Students who may need attention, based on transparent learning signals.

2. **Course performance**
   - Course/module completion rate.
   - Lesson-by-lesson completion.
   - Assessment results by course and lesson.
   - Most difficult lessons/questions based on aggregated attempts.
   - Cohort comparison where the teacher has permission and the cohort is large enough to protect privacy.

3. **Student list**
   - Student name and institution-provided identifier.
   - Enrolled/assigned courses.
   - Progress percentage.
   - Recent activity date.
   - Assessment score summary.
   - Status such as not started, in progress or completed.

4. **Individual student view**
   - Course and lesson completion history.
   - Assessment attempts, scores and timestamps.
   - Correct/incorrect response patterns.
   - Number of attempts and hints used, where relevant.
   - Practical exercise outcomes, if enabled.
   - XP and learning milestones.
   - Skills/topics that may need revision.

5. **Reports**
   - Filter by course, class/cohort, date range and learning status.
   - Export permitted reports as CSV/PDF in a later iteration.
   - Show when the data was last updated.
   - Distinguish missing activity from poor performance. A student who has not attempted a quiz must not be shown as scoring zero.

### Teacher data boundary

A teacher sees **only students and course data assigned to that teacher**, according to institution and course permissions. A teacher must not automatically see every student on ARCOVA. Platform-wide visibility belongs to the authorised internal developer/admin role. Every dashboard query must enforce this boundary on the backend.

### Teacher content workflow in the first release

For the workflow currently requested, teachers send modules to the ARCOVA team by email. The ARCOVA operator uploads the material. The teacher portal is initially focused on student monitoring and performance, not on uploading source modules. A teacher-facing upload/review workflow can be added later if the operating model changes.

## 2.3 Developer portal: internal, full version later

This is ARCOVA's private operations platform, not a student or teacher application.

### Required responsibilities

- Secure internal staff sign-in with stronger access controls.
- Register/manage institutions, teachers, students and course assignments.
- Receive and record teacher-submitted module details.
- Upload the teacher's PDF, PPTX, DOCX or other explicitly supported source file.
- Store the original source file and its metadata.
- Start and monitor AI generation jobs.
- View pipeline stage, progress, logs, retries and failures.
- Preview extracted content, lesson plans, scripts, generated audio, video and subtitles.
- Review quality-check results.
- Approve, reject, request regeneration or edit content.
- Publish, unpublish or archive modules.
- Assign courses to institutions, classes and students.
- Monitor platform-wide learning analytics, system health, AI usage and generation costs.
- Audit sensitive actions such as upload, approval, publication, role changes and account suspension.

### Build sequencing clarification

The **complete developer analytics/control dashboard is a later phase**, as requested. However, the first release still needs a small, secure internal upload-and-publish operation so the stated workflow can function. This can begin as a minimal protected page or restricted internal tool. Do not build the large developer analytics suite before student-teacher connectivity is working.

## 2.4 Future student mobile app

The mobile app is a later client, not a rewrite of the platform.

- Reuse the same authentication, API, course catalogue, lesson records, assessments, progress and XP.
- Use the same student account on web and mobile.
- A lesson completed on web must show as completed on mobile, and vice versa.
- Do not create separate mobile-only XP or progress tables.
- Add offline lesson support and push notifications only after the web experience and sync rules are stable.

---

# 3. Shared system architecture

```text
                    ARCOVA WEB APPLICATIONS
       +----------------+----------------+------------------+
       | Student Web    | Teacher Web    | Developer Ops    |
       | Learn + XP     | Reports        | Upload + Control |
       +--------+-------+--------+-------+---------+--------+
                \                |                 /
                 \               |                /
                  +--------------v----------------+
                  |       Shared FastAPI API       |
                  | Auth | RBAC | Courses | Events |
                  | Results | Progress | Publishing|
                  +------+------------------+------+
                         |                  |
                +--------v------+   +-------v---------+
                | PostgreSQL    |   | Object Storage  |
                | users, roles, |   | source files,   |
                | courses,      |   | audio, video,   |
                | events, XP,   |   | subtitles       |
                | assessments   |   +-----------------+
                +---------------+
                         |
                  +------v-------+
                  | Job Queue     |
                  | Redis +       |
                  | Celery workers|
                  +------+--------+
                         |
       +-----------------v-------------------------------+
       |            AI CONTENT PIPELINE                  |
       | Document extraction -> lesson/scene planning    |
       | Voice generation  ||  Video/visual generation   |
       | -> integration -> subtitles -> quality checks  |
       +-----------------+-------------------------------+
                         |
                  Review and approval
                         |
                  Published course assets

       Future: Student Mobile App ---- same FastAPI API
```

## Architecture rule

Start with a **modular monolith** for the core FastAPI backend. Keep clear internal modules for authentication, institutions, courses, publishing, student learning, teacher analytics and rewards. Run long-running AI generation as background workers. Do not split every feature into a microservice at the beginning.

The web applications are separate user experiences, but they share one backend and one source of truth.

## Suggested deployment shape

- `learn.arcova...` — student web.
- `teach.arcova...` — teacher web.
- `control.arcova...` — internal developer portal, protected and not publicly discoverable where practical.
- `api.arcova...` — shared API.
- A future mobile app calls the same API.

These are example subdomains, not purchased or confirmed domains. Local development can use different frontend dev-server ports, but those ports are not the product architecture.

---

# 4. Identity, login and permissions

## 4.1 One identity system

Use one shared identity service and user table. A user has a role and may have memberships in one or more institutions. Do not build independent login systems that cannot recognise the same account.

Minimum roles:

- `student`
- `teacher`
- `institution_admin` (can be introduced when needed)
- `developer_operator`
- `platform_admin`
- `platform_owner`

A teacher account is created or invited by an authorised institution/platform operator. The teacher signs in using their registered email and password. The backend checks the role and institution/course assignments before returning teacher dashboard data.

## 4.2 Authentication requirements

- Passwords stored only as strong salted password hashes using a recognised password-hashing library.
- Never store or email plaintext passwords.
- Email verification and secure password reset.
- Rate limiting and temporary lockout protections for repeated failed login attempts.
- Short-lived access tokens and refresh-token rotation, or secure server sessions.
- Secure, HttpOnly, SameSite cookies for browser authentication where the chosen deployment architecture supports them.
- CSRF protection when cookie-based authentication is used.
- MFA required for internal developer/platform-owner accounts; recommended for institution administrators.
- Log security-relevant events without logging passwords, tokens or private student answers unnecessarily.

## 4.3 Authorisation

Authentication answers *who is logged in*. Authorisation answers *what that person may access*.

Every API request must verify:
1. User is authenticated and active.
2. User has the required role/permission.
3. User belongs to the relevant institution.
4. Teacher is assigned to the requested course/class/student.
5. Student has access to the requested published course.
6. Requested record belongs to the authorised tenant.

Frontend route guards improve user experience but are not security controls. Backend permission checks are mandatory.

---

# 5. The AI module-generation workflow

This is the central automation pipeline. The operator supplies the teacher's source module. AI performs the content-production work, while the platform preserves human review and publishing control.

## 5.1 Input and intake

Initial supported formats should be deliberately limited and tested: PDF, DOCX and PPTX. Add other formats only after validating extraction quality.

On upload, record:
- Original filename and detected file type.
- File size and checksum.
- Uploading operator and timestamp.
- Institution, teacher/source contact and intended course.
- Module title, subject, language and target student level.
- Source-file storage key.
- Copyright/permission confirmation or internal approval record.
- Processing status and generation version.

Validate file size, MIME type and file signature. Scan uploads for malware. Store the original file in object storage, not as a large database blob.

## 5.2 Processing stages

1. **Document validation:** check format, size, corruption and safety.
2. **Text and structure extraction:** extract headings, paragraphs, tables, diagrams and slide structure.
3. **Source normalisation:** create a structured representation while retaining page/slide references.
4. **Content analysis:** identify topics, learning objectives, prerequisites, definitions, examples and key concepts.
5. **Lesson planning:** divide the module into halls/units/lessons with a sensible progression.
6. **Script generation:** produce narration and teaching explanations grounded in the source.
7. **Scene planning:** define scene IDs, order, visual purpose, on-screen text and source references.
8. **Voice generation:** generate narration audio for each scene or lesson.
9. **Video/visual generation:** create the visual scenes independently from the voice engine.
10. **Integration:** combine scene visuals, narration, timing, subtitles and transitions.
11. **Assessment generation:** create questions and answers linked to learning objectives and lesson content.
12. **Automated quality checks:** check missing assets, durations, subtitle alignment, question validity, source coverage and media playback.
13. **Human review:** authorised operator reviews the lesson and can edit or regenerate.
14. **Approval and publication:** publish an immutable lesson/course version to the intended audience.

AI-generated material must remain traceable to the teacher's source module. The system should flag unsupported claims or content that cannot be grounded in the supplied material. It must not silently invent facts to fill gaps.

## 5.3 Independent engines and integration contract

Voice and video generation should remain independent modules so the two development tracks can proceed separately.

- **Voice engine:** receives approved script/scene data and returns audio files plus metadata.
- **Video engine:** receives scene descriptions and returns visual/video assets plus metadata.
- **Integration engine:** consumes both outputs and assembles the final lesson media.

All engines use a versioned shared JSON contract. Each scene has a stable `scene_id` and explicit `sequence_index`. Never match files by filename order or directory listing.

Example contract shape:

```json
{
  "contract_version": "1.0",
  "lesson_id": "lesson_001",
  "scenes": [
    {
      "scene_id": "scene_001",
      "sequence_index": 1,
      "narration_text": "The lesson introduction...",
      "voice_asset_key": "audio/lesson_001/scene_001.wav",
      "visual_asset_key": "video/lesson_001/scene_001.mp4",
      "subtitle_asset_key": "subtitles/lesson_001/scene_001.vtt"
    }
  ]
}
```

This is an illustrative contract, not a final API schema. Agree and version the complete schema before the voice/video teams integrate.

### Synchronisation rules

- Never silently truncate narration to fit a shorter video.
- If narration is longer, extend/freeze/loop an appropriate visual or regenerate the scene according to an explicit policy.
- If a visual is longer, trim only where safe and approved.
- Validate audio/video duration, frame rate, resolution, codec and subtitle timing.
- Use FFmpeg for deterministic assembly and transcoding.
- Keep original generated assets as well as the assembled output so a failed assembly does not require regenerating everything.

## 5.4 Generation state machine

Recommended states:

`received → uploaded → validating → extracting → planning → awaiting_generation → generating_voice_and_visuals → assembling → quality_check → awaiting_review → approved → published`

Terminal or side states:

`failed`, `cancelled`, `rejected`, `archived`, `needs_regeneration`.

Every transition records timestamp, actor/system, attempt number and error information. Jobs must be retryable and idempotent. A retry must not create duplicate courses, duplicate XP or duplicate published lessons.

---

# 6. Student learning data and teacher analytics

This section is the bridge between the student and teacher portals. It is a core first-release requirement.

## 6.1 What the backend records

Record meaningful learning events, such as:

- Course opened and lesson started.
- Lesson video started, paused, completed or revisited.
- Lesson completion.
- Assessment started and submitted.
- Question answer, correctness, attempt count and score.
- Hint or explanation requested.
- Coding exercise submitted and result received, when coding labs are enabled.
- XP awarded and reward unlocked.
- Course enrolment and access changes.

Do not collect invasive or unrelated device activity. Do not use covert screen recording, unrelated app monitoring, Wi-Fi scanning or raw touch-tracking as learning analytics.

## 6.2 Data flow

```text
Student action
     |
     v
Student Web -> FastAPI endpoint
     |
     v
Validate identity, enrolment and action
     |
     v
Write event/result to PostgreSQL
     |
     +----> Update lesson/course progress
     |
     +----> Apply XP ledger rules
     |
     +----> Update analytics aggregates
                    |
                    v
            Teacher dashboard API
                    |
                    v
              Teacher Web
```

The teacher dashboard should not calculate performance by scraping the student UI or reading browser state. It requests authorised analytics from the backend.

## 6.3 First-release teacher metrics

| Metric | Definition |
|---|---|
| Assigned students | Students assigned to the teacher's course/class |
| Active students | Students with a qualifying learning event in the selected period |
| Lesson completion | Completed lessons divided by lessons available to that student |
| Course progress | Weighted or simple completion measure; define the formula and display it |
| Assessment score | Score earned divided by maximum possible score |
| Attempts | Number of submitted attempts, not page opens |
| Last activity | Most recent qualifying learning event |
| At-risk signal | A transparent rule such as prolonged inactivity or repeated difficulty, not an unexplained AI judgement |

Display the time range and last-updated time. Make it clear whether scores are latest attempt, best attempt or average attempt. Choose one consistent definition for each metric.

## 6.4 Teacher dashboard access model

The API should expose teacher-scoped endpoints, for example:

- `GET /teacher/dashboard/overview`
- `GET /teacher/courses`
- `GET /teacher/courses/{course_id}/performance`
- `GET /teacher/students`
- `GET /teacher/students/{student_id}/performance`
- `GET /teacher/reports/assessment-results`

These are proposed routes. The backend must verify course assignment and tenant membership for every request. Never accept a teacher ID from the browser as proof of access.

---

# 7. Gamification, ALBY and learning progression

The learning experience should feel like a coherent academy, not a pile of unrelated quizzes.

## 7.1 Curriculum structure

Use a hierarchy such as:

`Programme → Hall → Unit → Lesson → Scene / Activity`

The initial Data Science curriculum from the earlier product handoff contains six halls and 53 lessons:

- Foundations: 6 lessons
- Python: 9 lessons
- Data Handling: 10 lessons
- SQL: 9 lessons
- Statistics: 9 lessons
- Machine Learning: 10 lessons

This can expand later into visualisation, EDA, deep learning, computer vision, NLP, Big Data, evaluation and capstone work. Keep curriculum definitions in data/configuration, not hard-coded into frontend components.

## 7.2 Lesson structure

A lesson can contain:
- Learning objective.
- ALBY introduction/narration.
- Visual explanation or generated video.
- Worked example.
- Interactive knowledge check.
- Practical task where appropriate.
- Recap.
- XP and mastery update.

Target short, focused lessons. The earlier learning handoff proposed roughly 3–5 minute micro-lessons, with expanded lessons around 5–8 minutes where needed.

## 7.3 XP and rewards

- XP is calculated and awarded by the backend.
- Maintain an append-only or auditable XP ledger.
- Prevent duplicate awards from retries or repeated requests using idempotency keys.
- Define XP values and eligibility rules before launch.
- Do not charge students for explanations, hints, remediation or retrying a learning activity.
- Do not award streak credit for merely opening the app.
- Make recovery possible if a student misses a day; avoid punitive mechanics.

## 7.4 ALBY

ALBY is the 3D wizard-owl mentor. Keep ALBY's teaching content and learning decisions separate from the visual rendering layer. A reusable GLB/glTF model and animation states can be introduced after the core web learning flow works. Start with a lightweight web-compatible implementation and test performance on ordinary student devices before committing to a complex 3D stack.

Advanced adaptive learning, Bayesian Knowledge Tracing (BKT), spaced repetition and ALBY SENSE/EVOLVE are later phases. Do not present these as implemented until they are built, tested and evaluated.

---

# 8. Data model: minimum shared source of truth

Use PostgreSQL for production relational data. The following is a logical model; exact columns and constraints are decided during schema design.

| Area | Core records |
|---|---|
| Identity | `users`, `roles`, `user_roles`, `sessions` |
| Institution | `institutions`, `institution_memberships`, `classes`, `teacher_assignments` |
| Course | `courses`, `course_versions`, `modules`, `lessons`, `lesson_scenes` |
| Source | `source_documents`, `document_extractions`, `source_references` |
| Generation | `generation_jobs`, `generation_job_events`, `generation_attempts` |
| Media | `media_assets`, `media_variants`, `subtitles` |
| Learning | `enrollments`, `learning_events`, `lesson_progress` |
| Assessment | `assessments`, `questions`, `assessment_attempts`, `answers` |
| Gamification | `xp_ledger`, `badges`, `student_badges`, `streaks` |
| Governance | `publication_reviews`, `audit_logs`, `consent_records` |
| Commerce (later) | `plans`, `subscriptions`, `payments`, `invoices`, `usage_records` |

Important relationships:
- A teacher is linked to an institution and to assigned courses/classes.
- A student is linked to an institution and to enrolled courses/classes.
- A course has versioned modules and lessons.
- A source document is linked to the generated course/module version.
- A lesson has ordered scenes and media assets.
- Student events and assessment attempts reference the student and relevant course/lesson.
- Teacher analytics are derived from these records, with access enforced by teacher assignments.

Do not store video/audio binaries in PostgreSQL. Store object-storage keys and metadata in the database.

---

# 9. API and frontend implementation plan

## 9.1 Recommended technology

| Layer | Recommendation | Notes |
|---|---|---|
| Student web | React + TypeScript + Vite | Responsive web app first |
| Teacher web | React + TypeScript + Vite | Separate role-specific application |
| Developer web | React + TypeScript + Vite | Internal application, full version later |
| Future mobile | React Native + Expo + TypeScript | Reuse backend and domain contracts |
| Backend | Python + FastAPI | Shared API and business rules |
| ORM/migrations | SQLAlchemy + Alembic | Database schema management |
| Database | PostgreSQL | Production source of truth |
| Background jobs | Redis + Celery (or equivalent) | Long-running AI/media tasks |
| File/media storage | S3-compatible object storage | Source files and generated media |
| Media processing | FFmpeg | Assembly, conversion and validation |
| Deployment | Docker | Reproducible services |
| Monitoring | Structured logs + error monitoring | Add metrics and tracing as the platform grows |

Do not introduce a technology merely because it is fashionable. Confirm library compatibility, hosting cost, maintenance burden and team capability before locking the stack.

## 9.2 Frontend separation

Suggested repository structure:

```text
arcova/
  apps/
    student-web/
    teacher-web/
    developer-web/          # later full dashboard
    student-mobile/         # later
  backend/
    app/
      auth/
      users/
      institutions/
      courses/
      content/
      generation/
      publishing/
      learning/
      assessments/
      analytics/
      rewards/
      audit/
  ai_pipeline/
    ingestion/
    extraction/
    lesson_planning/
    voice_engine/
    video_engine/
    integration/
    quality_checks/
  workers/
  shared/
    contracts/
    types/
  infrastructure/
  docs/
  tests/
```

This is a proposed structure. Inspect the existing repository first and adapt it rather than blindly moving or overwriting working code.

## 9.3 API groups

Suggested API areas:

- `/auth/*` — sign-in, sign-out, refresh, password reset.
- `/student/*` — courses, lessons, lesson progress, assessments, rewards.
- `/teacher/*` — assigned courses, students, performance and reports.
- `/developer/*` — internal upload, generation jobs, review and publishing.
- `/institutions/*` — institution and membership management.
- `/media/*` — authorised media metadata and playback access.
- `/health/*` — service health, restricted operational diagnostics.

The mobile app will use the same student endpoints. Do not create a second set of business rules for mobile.

---

# 10. Development machine and infrastructure requirements

## 10.1 Current development machine

The known development machine is:

| Component | Current machine |
|---|---|
| Laptop | HP OMEN 15, 15-dc0xxx series |
| CPU | Intel Core i7-8750H, 6 cores / 12 threads |
| RAM | 16 GB DDR4 |
| GPU | NVIDIA GTX 1050 Ti, 4 GB VRAM |
| Integrated graphics | Intel UHD Graphics 630 |
| OS | Windows 10 Home Single Language, 64-bit |
| System SSD | Toshiba 128 GB-class NVMe (about 118 GB usable) |
| Additional storage | Toshiba 1 TB-class HDD plus additional data volumes |
| Development layout previously used | Tools/downloads on D:, projects on E:/F: |

This machine is suitable for:
- Frontend development and browser testing.
- FastAPI backend development.
- PostgreSQL/Redis development instances with sensible resource limits.
- Document extraction and small/medium CPU workloads.
- Integration testing and FFmpeg experiments.
- Calling hosted AI APIs or sending jobs to a remote GPU worker.

This machine is **not a sensible target for locally generating large AI video models**. The GTX 1050 Ti has only 4 GB VRAM. Keep heavy video generation, large-model inference and production media jobs on a suitable cloud GPU/provider or a separately provisioned worker. Do not make the local laptop a production server.

## 10.2 Recommended local development setup

- Keep the operating system and essential applications on the SSD.
- Keep repositories, datasets and generated test media on a data drive with sufficient free space.
- Use Python virtual environments or `uv` for backend dependencies.
- Use Node.js LTS for React applications.
- Use Docker Desktop or an approved local PostgreSQL/Redis setup, subject to available RAM and disk.
- Keep `.env` files out of Git. Commit `.env.example` with variable names and safe placeholders only.
- Use Git branches and small, reviewable commits.
- Avoid running every worker and all services simultaneously on 16 GB RAM. Start only the services needed for the current task.

## 10.3 Practical upgrade guidance

For a smoother full-stack development experience, target **32 GB RAM** and a larger SSD (at least 1 TB if the budget allows). This is an improvement, not a blocker for beginning web development. The current machine can build the first web release if heavy AI generation is remote.

## 10.4 Production infrastructure

Production needs separate, managed or properly hosted components:
- Web hosting/CDN for the three web frontends.
- Backend application hosting.
- Managed PostgreSQL with backups.
- Redis/job queue.
- Object storage for uploaded documents and generated media.
- Worker compute sized for extraction, TTS, video generation and FFmpeg.
- GPU compute only for pipeline stages that require it.
- Monitoring, alerting, secrets management and disaster recovery.

Production capacity cannot be determined from the laptop specification. It depends on concurrent students, file sizes, generation volume, model/provider choice and retention requirements.

---

# 11. Security, privacy and operational safeguards

- Enforce institution and teacher boundaries on every backend query.
- Use least-privilege roles for internal staff.
- Require MFA for privileged internal accounts.
- Encrypt traffic with HTTPS; encrypt storage and backups where supported.
- Use signed, time-limited media URLs or an authenticated media delivery layer.
- Validate uploads and scan files before processing.
- Run document parsers and untrusted code in isolated workers/containers with resource limits.
- Never execute student-submitted code inside the main FastAPI process.
- Keep secrets in environment/secret management, not source code.
- Maintain audit logs for uploads, approvals, publication, role changes and exports.
- Define data retention, deletion, consent and student/guardian policies appropriate to the institutions and applicable law.
- Collect only learning data required to deliver and improve the service.
- Do not expose individual student data in public leaderboards.
- Do not claim AI-generated educational content is guaranteed correct. Keep review and correction workflows.

---

# 12. Build order: one connected milestone at a time

The order below honours the user's priority: **web first, mobile later, full developer dashboard last**.

## Phase 0 — Repository and product baseline

1. Inspect the current repository and running backend.
2. Identify existing authentication, student records, progress APIs and database schema.
3. Record what works, what is incomplete and what is only mock data.
4. Preserve working functionality and create a migration plan before changing schemas.
5. Agree the first-release student and teacher screens.

**Exit condition:** the team has a verified map of the existing code and a safe development branch. No assumptions about existing code are treated as facts.

## Phase 1 — Shared backend and student/teacher connectivity

This is the first major implementation priority.

1. Confirm shared user identity and roles.
2. Implement or verify student and teacher login.
3. Add institution, class/course and teacher-student assignment relationships.
4. Connect student web to real course and lesson APIs.
5. Record student lesson and assessment events in the backend.
6. Build teacher dashboard APIs scoped to assigned courses and students.
7. Build teacher web dashboard using those APIs.
8. Verify that a student action appears correctly in the teacher dashboard.
9. Test access boundaries with multiple teachers, students and institutions.

**Exit condition:** a student logs in, opens an assigned course, completes a lesson or assessment, and the correct teacher can see the updated result. An unrelated teacher cannot see it.

## Phase 2 — Student web learning experience

1. Build Home, Learn, Practice, Rewards and Profile.
2. Display published course/module/lesson structure.
3. Implement lesson player with video, audio and subtitles.
4. Implement assessment delivery and scoring.
5. Implement server-authoritative progress and XP.
6. Add ALBY's initial web presentation.
7. Add responsive layouts and accessibility basics.

**Exit condition:** a student can complete a real end-to-end learning journey in the browser, with persistent progress.

## Phase 3 — Minimum internal content operations

Build only what is needed to make the real module workflow possible:
1. Restricted internal operator login.
2. Upload source module and enter course metadata.
3. Create and monitor a generation job.
4. Review extracted content and generated lesson assets.
5. Approve and publish a course/module version.
6. Confirm it appears for the intended students.

The full developer analytics dashboard remains deferred.

**Exit condition:** a teacher-submitted module can be uploaded by ARCOVA staff, processed, reviewed, published and consumed by an authorised student.

## Phase 4 — AI pipeline and media automation

1. Harden document extraction and source references.
2. Finalise the versioned voice/video contract.
3. Build independent voice and visual generation modules.
4. Build FFmpeg integration and subtitle handling.
5. Add retries, job state, idempotency and failure recovery.
6. Add automated quality checks and human review.
7. Measure cost, latency and quality per generated lesson.

**Exit condition:** the pipeline can reliably produce a reviewable lesson from a supported source document.

## Phase 5 — Full developer portal

1. Platform-wide operational dashboard.
2. Institution and account administration.
3. AI job monitoring and cost/usage dashboards.
4. Content approval queue and publication controls.
5. Platform-wide learning analytics with strict access controls.
6. Audit, incident and system-health views.

**Exit condition:** authorised ARCOVA staff can operate the platform without database edits or manual scripts for routine tasks.

## Phase 6 — Student mobile app

1. Reuse shared authentication and API contracts.
2. Implement the same student learning journey in React Native/Expo.
3. Sync course progress, assessment results and XP with web.
4. Add mobile-specific push notifications and offline behaviour only after sync correctness is tested.

**Exit condition:** the same student can switch between web and mobile without losing or duplicating progress.

## Later enhancements

- Advanced BKT/adaptive learning and spaced repetition.
- Full 3D ALBY interactions, expressions and lip-sync.
- More coding-lab languages and isolated execution environments.
- Institution self-service module submission.
- Subscription billing, invoices and advanced commercial analytics.
- Certificates, expanded curriculum and additional languages.

---

# 13. First demonstrable end-to-end test

Do not begin by building every screen. Prove the connection with one controlled vertical slice:

1. Create one institution.
2. Create one teacher account with email and password.
3. Create a small set of student accounts.
4. Assign those students to the teacher's course.
5. Publish one test course with one lesson and one assessment.
6. Log in as a student and complete the lesson and assessment.
7. Verify the backend stored the event, progress and result.
8. Log in as the assigned teacher.
9. Verify the teacher dashboard shows the correct student, completion and score.
10. Log in as an unrelated teacher and verify access is denied.
11. Change a result or complete another lesson and verify the dashboard refreshes from backend data.

After this works, connect the real AI-generated module pipeline. This avoids spending time generating videos before the essential student-teacher data connection is proven.

---

# 14. Acceptance criteria for the first web release

The first release is not complete until all of the following are true:

### Student
- [ ] Student can sign in and sign out.
- [ ] Student sees only published courses they are entitled to access.
- [ ] Student can open lessons and play available media.
- [ ] Student can complete an assessment and see the result.
- [ ] Progress persists after logout and login.
- [ ] XP is awarded once according to server rules.

### Teacher
- [ ] Teacher can sign in using their registered email and password.
- [ ] Teacher sees only assigned students and courses.
- [ ] Teacher sees lesson completion and assessment results.
- [ ] Teacher can filter by course and date range.
- [ ] Dashboard values match the underlying stored records.
- [ ] Teacher cannot access another teacher's students by changing a URL or API identifier.

### Shared backend
- [ ] Both portals use the same identity and data source.
- [ ] Student events are stored reliably.
- [ ] Role, institution and assignment checks happen server-side.
- [ ] Errors and audit-relevant actions are logged.
- [ ] No mock data is presented as real student performance.

### Content operations
- [ ] An authorised internal operator can upload a supported module.
- [ ] The source file and generation status are recorded.
- [ ] A reviewed/published lesson appears only to its intended audience.
- [ ] Failed generation can be retried without duplicate content.

### Mobile readiness
- [ ] API contracts are not tied to browser-only behaviour.
- [ ] Progress and XP are backend-owned.
- [ ] Responsive student web works on a phone browser.
- [ ] Native mobile development is deferred until the web flow is stable.

---

# 15. Decisions to confirm before implementation

These are genuine product decisions, not details to silently guess:

1. **Institution structure:** Does each teacher belong to one institution only, or can a teacher teach across multiple institutions?
2. **Student assignment:** Are students assigned by class/cohort, by individual course enrolment, or both?
3. **Teacher account creation:** Does ARCOVA staff create teacher accounts, or does an institution administrator invite them?
4. **Teacher analytics detail:** Should teachers see individual answer-level history, or only scores/progress by default? Apply institution policy and student privacy requirements.
5. **Publication authority:** Is final publication always controlled by ARCOVA staff, or can a teacher approve their own institution's content later?
6. **Assessment policy:** Is the teacher dashboard showing latest score, best score or average score? Define this per assessment type.
7. **Module formats and limits:** Confirm supported file formats, maximum upload size and language support.
8. **AI provider strategy:** Which models/providers are used for extraction, lesson planning, voice and video? Verify cost, licensing, privacy and quality before selection.
9. **Hosting and budget:** Choose providers only after estimating expected student concurrency and monthly generation volume.
10. **Brand and domain:** Confirm ARCOVA naming/domain/trademark availability before public launch.

---

# 16. Immediate next engineering task

**Do not start with the full developer dashboard or native mobile app.**

The next task is a repository audit followed by the **student ↔ backend ↔ teacher vertical slice**:

1. Inspect the existing backend, authentication, database and student progress implementation.
2. Map existing endpoints and schemas.
3. Identify the smallest changes needed for teacher accounts, course assignments and teacher-scoped analytics.
4. Connect the student web app to real backend data.
5. Build the teacher dashboard against real analytics endpoints.
6. Demonstrate that a student's completed lesson/assessment appears in the correct teacher account.

Only after this data connection is reliable should the team expand the AI generation pipeline and complete internal operations interface.

---

# Appendix A — Engineering principles

- One platform, one authoritative backend, one student progress record.
- Three portals with separate permissions and user experiences.
- Web first; mobile later, reusing the same backend.
- Teacher performance is based on stored learning events, not frontend guesses.
- Teachers see only their assigned students/courses.
- Internal staff own module intake and publishing in the initial workflow.
- AI generation is asynchronous, observable, retryable and versioned.
- Voice and video engines remain independent and integrate through a shared contract.
- Human review is required before publication.
- Preserve existing working code and data; inspect before modifying.
- Never present proposals, mock data or planned features as completed implementation.

# Appendix B — Environment variable categories

Use `.env.example` to document names without secrets. Actual secret values belong in local ignored `.env` files or a secrets manager.

```dotenv
APP_ENV=
DATABASE_URL=
REDIS_URL=
JWT_SIGNING_KEY=
OBJECT_STORAGE_ENDPOINT=
OBJECT_STORAGE_BUCKET=
OBJECT_STORAGE_ACCESS_KEY=
OBJECT_STORAGE_SECRET_KEY=
AI_TEXT_PROVIDER=
AI_TEXT_API_KEY=
AI_VOICE_PROVIDER=
AI_VOICE_API_KEY=
AI_VIDEO_PROVIDER=
AI_VIDEO_API_KEY=
```

The exact variables depend on selected providers and deployment. Do not commit real keys.

# Appendix C — Scope boundary

This document defines the intended product and proposed architecture. It does not prove that any feature, endpoint, model, dashboard, database table or deployment already exists. The current repository must be inspected and the implementation status recorded before development. The first milestone is successful student-to-teacher data connectivity in the web applications.
