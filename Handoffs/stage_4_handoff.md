# Stage 4 Handoff — ARCOVA
Date: 22 December 2026
Stage: 4
Status: complete

## 1. What was done
- Added versioned scene-contract v1 loader/validator/serializer and deterministic SHA-256 scene cache keys.
- Added audio provider abstraction (`local_synth` default offline deterministic WAV + proportional word timings; `hosted_tts` adapter slot ready for API keys) selectable via `AI_VOICE_PROVIDER`.
- Built voice engine: per-scene master WAV, playback MP3, word-timings JSON, aligned VTT subtitles, deterministic idempotent cache (no duplicate synthesis on retry or repeat).
- Built grounded lesson planner from `DocumentExtraction` + `SourceReference` with explicit `PlanWarning`s instead of invented facts.
- Built audio QA + normalization service: duration/format/clipping/silence checks, FFmpeg loudnorm to `-16 LUFS / -1.5 dBTP`, playback MP3 refresh, timings/VTT validation, optional `.orig.wav` backup.
- Built deterministic assembly engine using FFmpeg: matches strictly by `scene_id` + `sequence_index`, treats narration as duration authority (never truncates narration; loops/freezes/extents visual when shorter; trims only the assembled visual output when longer; originals preserved), produces per-scene assembled MP4s, combined lesson MP3, and cumulative-time lesson VTT.
- Upgraded `generation_pipeline.py` to Stage 4 stages with rich `metadata_json` (`audio_qa`, `assembly`, `telemetry`, `plan_warnings`), retries, idempotent re-runs, and single-scene audio regeneration helper.
- Added `POST /developer/scenes/{scene_row_id}/regenerate-audio`, enriched job detail with `audio_qa` / `assembly` / `telemetry`, and enriched scene preview with audio provider/model/cache key + live QA.
- Updated developer-web to display per-scene audio provider/model/cache, audio QA, regenerate-audio button, telemetry/assembly JSON, and job-level Audio QA list.

## 2. Verified tests
- `pytest tests/test_stage4_audio_pipeline.py -v` → **3 passed**
  - contract fixture + deterministic cache key
  - voice engine cache/idempotency + audio QA + normalization + audio-authority assembly
  - full pipeline from uploaded DOCX → audio QA pass → assembly pass → telemetry → regenerate scene audio → edit narration re-synth
- Full regression:
  - `pytest tests/test_stage1_vertical_slice.py tests/test_stage2_student_experience.py tests/test_stage3_content_ops.py tests/test_stage4_audio_pipeline.py -v` → **7 passed**
- `apps/developer-web`: `npx tsc --noEmit` clean; `npx vite build` succeeded.

## 3. Key files added/updated
### Backend
- `backend/app/config.py` *(Stage 4 audio settings)*
- `backend/app/schemas/developer.py` *(AudioQaItem, RegenerateSceneAudioResponse, enriched job/scene schemas)*
- `backend/app/services/scene_contract.py` *(NEW)*
- `backend/app/services/audio_provider.py` *(NEW)*
- `backend/app/services/voice_engine.py` *(NEW)*
- `backend/app/services/audio_qa.py` *(NEW)*
- `backend/app/services/lesson_planning.py` *(NEW)*
- `backend/app/services/assembly.py` *(NEW)*
- `backend/app/services/media_synth.py` *(updated to delegate to voice_engine + QA)*
- `backend/app/services/generation_pipeline.py` *(Stage 4 pipeline integration)*
- `backend/app/routers/developer.py` *(audio QA/assembly/telemetry + regenerate-audio)*
- `backend/app/workers/tasks.py` *(added regenerate_scene_audio_task)*
- `backend/tests/fixtures/stage4_scene_contract.json` *(NEW)*
- `backend/tests/test_stage4_audio_pipeline.py` *(NEW)*
- `backend/scripts/seed_stage4_demo.py` *(NEW)*

### Developer Web
- `apps/developer-web/src/api.ts` *(Stage 4 types + regenerateSceneAudio)*
- `apps/developer-web/src/App.tsx` *(audio QA/telemetry/assembly display + Regenerate audio button)*
- `apps/developer-web/src/styles.css` *(polish for long mono strings + `.btn-regen`)*

## 4. Defaults applied
- `AI_VOICE_PROVIDER=local_synth` (offline deterministic; hosted TTS adapter stub ready for keys)
- Audio: 24 kHz mono master WAV; playback MP3 @ 128 kbps
- Loudness: `-16 LUFS` integrated, true peak `-1.5 dBTP` (FFmpeg `loudnorm`; original saved as `.orig.wav` on first normalization)
- Assembly sync policy: `extend_visual_never_truncate_narration`
- Cache/idempotency: SHA-256 of `(contract_version, lesson_id, scene_id, normalized_narration, voice_profile, speed, provider, model, format)`
- Scene regeneration: editing narration invalidates only that scene’s cache key; re-synth + QA + lesson reassembly

## 5. Anti-clash boundaries preserved
- No friend 3D/video engine code added; placeholder visual remains under `video/...`; friend engines will plug into the same contract via config flags in Stage 5.
- Visuals are read only via `visual_asset_key` in contract; assembly never inspects engine internals.
- Audio is the duration authority; narration is never silently truncated.
- Original generated assets are kept alongside assembled output.

## 6. Known limitations / deferred work
- `local_synth` produces deterministic tone audio (not speech); real TTS can be plugged via `AI_VOICE_PROVIDER` without changing pipeline/frontend.
- Word timings for `local_synth` are deterministic proportional estimates; a real TTS provider with word boundaries can supply exact timings.
- S3/object-storage swap for generated assets is infrastructure later; local filesystem (`MEDIA_DIR`) is used now.
- Full developer analytics/cost dashboard, mobile app, friend 3D/video engines remain future stages.

## 7. Next stage entry checklist
- All Stage 1–4 tests green (`7 passed`).
- `scene_contract.v1.json` versioned; breaking changes bump `contract_version`.
- Before Stage 5 friend integration: confirm engine selection flags (`VISUAL_ENGINE`, `VIDEO_ENGINE`) and that friend engines write to `video/{lesson_key}/{scene_id}.mp4` with durations validated against narration.

## 8. Scope confirmation
- No friend 3D/video engine code added.
- No mock/planned feature claimed as implemented.
- Existing Stage 1–3 flows untouched and still passing.