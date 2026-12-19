from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.db.session import SessionLocal
from app.models import Assessment, Course, Lesson, LessonScene, Question
from app.services.gamification import ensure_default_badges
from app.services.media import get_media_root
from scripts.seed_stage1 import run_seed


def _write_wav(path: Path, duration_sec: float, freq_hz: float = 440.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    n_samples = int(sample_rate * duration_sec)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            # soft sine tone (quiet so it's not harsh)
            val = int(6000 * math.sin(2 * math.pi * freq_hz * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def _write_vtt(path: Path, text: str, duration_ms: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    end_ms = duration_ms
    def fmt(ms: int) -> str:
        h = ms // 3600000
        m = (ms % 3600000) // 60000
        s = (ms % 60000) // 1000
        r = ms % 1000
        return f"{h:02d}:{m:02d}:{s:02d}.{r:03d}"
    content = f"WEBVTT\n\n1\n{fmt(0)} --> {fmt(end_ms)}\n{text}\n"
    path.write_text(content, encoding="utf-8")


def _write_word_timings(path: Path, text: str, duration_ms: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    words = text.split()
    if not words:
        words = ["..."]
    step = max(1, duration_ms // len(words))
    timings = []
    for idx, word in enumerate(words):
        timings.append({
            "word": word,
            "start_ms": idx * step,
            "end_ms": min(duration_ms, (idx + 1) * step),
        })
    path.write_text(json.dumps({"duration_ms": duration_ms, "words": timings}, indent=2), encoding="utf-8")


def _write_placeholder_mp4(path: Path, duration_sec: float) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-f", "lavfi",
        "-i", f"color=c=0x141927:s=640x360:d={duration_sec}:r=24",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode == 0 and path.is_file() and path.stat().st_size > 0


def _enrich_lessons() -> None:
    db = SessionLocal()
    try:
        course = db.scalars(
            select(Course).where(Course.title == "Intro to Data Science")
        ).first()
        if course is None:
            raise RuntimeError("Stage 1 seed course 'Intro to Data Science' not found")

        lessons = list(
            db.scalars(
                select(Lesson)
                .where(Lesson.course_id == course.id)
                .order_by(Lesson.sequence_index.asc())
            ).all()
        )
        if len(lessons) < 2:
            raise RuntimeError("Expected at least 2 lessons from Stage 1 seed")

        media_root = get_media_root()
        media_root.mkdir(parents=True, exist_ok=True)

        lesson_meta = {
            0: {
                "learning_objective": "Understand what data science is and where it is applied.",
                "worked_example": "A retail company analyzes past sales to predict next month's demand.",
                "recap_text": "Data science combines domain questions, data, statistics, and code to guide decisions.",
                "xp_reward": 10,
                "scenes": [
                    ("scene_001", "Welcome to data science, where questions meet data and code.", 4000),
                    ("scene_002", "A retail example shows how past sales predict future demand.", 4000),
                ],
            },
            1: {
                "learning_objective": "Walk through the data science lifecycle from problem to communication.",
                "worked_example": "Define a churn question, collect logs, clean data, model, then share findings.",
                "recap_text": "The lifecycle loops: problem, collect, clean, explore, model, evaluate, communicate.",
                "xp_reward": 10,
                "scenes": [
                    ("scene_001", "Every project starts with a clear problem statement.", 4000),
                    ("scene_002", "Collect, clean, model, evaluate, and communicate results.", 4000),
                ],
            },
        }

        for idx, lesson in enumerate(lessons[:2]):
            meta = lesson_meta[idx]
            lesson.learning_objective = meta["learning_objective"]
            lesson.worked_example = meta["worked_example"]
            lesson.recap_text = meta["recap_text"]
            lesson.xp_reward = meta["xp_reward"]

            # Keep existing Stage 1 paths layout (lesson_001 / lesson_002) for stable keys
            lesson_key = "lesson_001" if idx == 0 else "lesson_002"
            lesson.target_duration_ms = sum(s[2] for s in meta["scenes"])

            existing_scenes = {s.scene_id: s for s in db.scalars(
                select(LessonScene).where(LessonScene.lesson_id == lesson.id)
            ).all()}

            for seq, (scene_id, narration, duration_ms) in enumerate(meta["scenes"], start=1):
                voice_key = f"audio/{lesson_key}/{scene_id}.wav"
                subtitle_key = f"subtitles/{lesson_key}/{scene_id}.vtt"
                timings_key = f"audio/{lesson_key}/{scene_id}.timings.json"
                visual_key = f"video/{lesson_key}/{scene_id}.mp4"

                audio_path = media_root / voice_key
                subtitle_path = media_root / subtitle_key
                timings_path = media_root / timings_key
                visual_path = media_root / visual_key

                _write_wav(audio_path, duration_sec=duration_ms / 1000.0)
                _write_vtt(subtitle_path, narration, duration_ms)
                _write_word_timings(timings_path, narration, duration_ms)
                video_ok = _write_placeholder_mp4(visual_path, duration_sec=duration_ms / 1000.0)

                if scene_id in existing_scenes:
                    scene = existing_scenes[scene_id]
                else:
                    scene = LessonScene(
                        lesson_id=lesson.id,
                        scene_id=scene_id,
                    )
                    db.add(scene)

                scene.sequence_index = seq
                scene.narration_text = narration
                scene.target_duration_ms = duration_ms
                scene.duration_ms = duration_ms
                scene.voice_asset_key = voice_key
                scene.visual_asset_key = visual_key if video_ok else None
                scene.subtitle_asset_key = subtitle_key
                scene.word_timings_key = timings_key
                scene.source_refs_json = [f"page:{seq}"]

                if seq == 1:
                    lesson.audio_asset_key = voice_key
                    lesson.subtitle_asset_key = subtitle_key
                    lesson.video_asset_key = visual_key if video_ok else None

        # Update question hints and explanations
        questions = list(
            db.scalars(
                select(Question)
                .join(Assessment, Question.assessment_id == Assessment.id)
                .where(Assessment.course_id == course.id)
                .order_by(Question.sequence_index.asc())
            ).all()
        )
        if len(questions) >= 2:
            questions[0].hint = "Think about the starting point of a data project."
            questions[0].explanation = "The lifecycle starts by framing the problem."
            questions[1].hint = "Name the programming language used for data tooling here."
            questions[1].explanation = "Python is the tooling language used in this module."

        ensure_default_badges(db)
        db.commit()

        print("STAGE 2 SEED COMPLETE")
        print(f"Course: {course.title} ({course.id})")
        print(f"Lessons enriched: {[l.title for l in lessons[:2]]}")
        print("Media generated under:", media_root)
        print("  audio files:", len(list((media_root / 'audio').rglob('*.wav'))))
        print("  subtitle files:", len(list((media_root / 'subtitles').rglob('*.vtt'))))
        print("  video placeholders:", len(list((media_root / 'video').rglob('*.mp4'))))
    finally:
        db.close()


def run_seed_stage2() -> None:
    run_seed()  # clean Stage 1 base (also cascades old scenes/xp/badges/streaks)
    _enrich_lessons()


if __name__ == "__main__":
    run_seed_stage2()