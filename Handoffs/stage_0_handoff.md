# Stage 0 Handoff — ARCOVA
Date: 18 December 2026
Stage: 0
Status: complete (pending user answers for Stage 1 decisions)

## 1. What was done
- Audited workspace: greenfield at E:\IDE\ARCOVA
- Verified local tools and FFmpeg 9.1
- Created backend virtual environment and installed all requirements
- Locked scene contract v1 and Stage 0 baseline files

## 2. Artifacts created
- backend/requirements.txt
- backend/.venv (local env)
- .gitignore
- .env.example
- shared/contracts/scene_contract.v1.json
- docs/scene_contract_v1.md
- docs/stage_0_audit.md
- docs/stage_0_handoff.md

## 3. Open decisions for Stage 1
1. Institution structure: single vs multi-institution per teacher
2. Student assignment: class/cohort, course enrolment, or both
3. Teacher account creation: ARCOVA staff vs institution admin invite
4. Publication authority: ARCOVA staff only vs teacher self-publish

## 4. Next stage
Stage 1 — Shared backend + student <-> backend <-> teacher vertical slice.
No Stage 1 code until user gives go.