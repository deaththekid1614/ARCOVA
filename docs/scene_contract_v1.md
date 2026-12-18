# Scene Contract v1

Rules:
- Audio is the duration authority. `duration_ms` (actual audio) wins over `target_duration_ms`.
- Never truncate narration to fit a shorter visual. Extend/freeze/loop/regenerate the visual instead.
- Match assets strictly by `scene_id` and `sequence_index`, never by filename order.
- Engines read only the contract and write only to their own asset prefix:
  - Voice: `audio/{lesson_id}/{scene_id}.wav` + `.timings.json`
  - Visual/Video: `video/{lesson_id}/{scene_id}.mp4`
  - Subtitles: `subtitles/{lesson_id}/{scene_id}.vtt`
- Engine swapping is via env flags (`VISUAL_ENGINE`, `VIDEO_ENGINE`), not code edits.
- Any breaking schema change bumps `contract_version` and requires sign-off.
