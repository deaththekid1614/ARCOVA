from __future__ import annotations

from pathlib import Path

from app.services.assembly import assemble_lesson_media
from app.services.audio_qa import run_audio_qa_for_scenes
from app.services.media import get_media_root
from app.services.scene_contract import load_scene_contract_file
from app.services.voice_engine import synthesize_lesson_voice_scenes

CONTRACT_PATH = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "stage4_scene_contract.json"


def run_stage4_demo(force_regenerate: bool = False) -> None:
    contract = load_scene_contract_file(CONTRACT_PATH)
    lesson_key = contract.lesson_id

    scene_inputs = [
        {
            "scene_id": scene.scene_id,
            "sequence_index": scene.sequence_index,
            "narration_text": scene.narration_text,
            "voice_profile": scene.voice_profile,
            "target_duration_ms": scene.target_duration_ms,
        }
        for scene in contract.sorted_scenes()
    ]

    voice_results = synthesize_lesson_voice_scenes(
        lesson_key=lesson_key,
        scenes=scene_inputs,
        language=contract.language,
        contract_version=contract.contract_version,
        force_regenerate=force_regenerate,
    )

    qa_scenes = [
        {
            "scene_id": vr.scene_id,
            "voice_asset_key": vr.voice_asset_key,
            "subtitle_asset_key": vr.subtitle_asset_key,
            "word_timings_key": vr.word_timings_key,
            "playback_asset_key": vr.playback_asset_key,
            "duration_ms": vr.duration_ms,
        }
        for vr in voice_results
    ]
    qa_report = run_audio_qa_for_scenes(
        lesson_key=lesson_key,
        scenes=qa_scenes,
        normalize=True,
        refresh_playback=True,
    )

    assembly_scenes = []
    for vr in voice_results:
        visual_key = f"video/{lesson_key}/{vr.scene_id}.mp4"
        visual_path = get_media_root() / visual_key
        assembly_scenes.append(
            {
                "scene_id": vr.scene_id,
                "sequence_index": vr.sequence_index,
                "voice_asset_key": vr.voice_asset_key,
                "visual_asset_key": visual_key if visual_path.is_file() else None,
                "subtitle_asset_key": vr.subtitle_asset_key,
                "duration_ms": vr.duration_ms,
            }
        )

    assembly = assemble_lesson_media(
        lesson_key=lesson_key,
        scenes=assembly_scenes,
    )

    print("STAGE 4 DEMO COMPLETE")
    print(f"contract_version: {contract.contract_version}")
    print(f"lesson_id: {lesson_key}")
    print(f"scenes: {len(voice_results)}")
    for vr in voice_results:
        print(
            f"  {vr.scene_id} | seq={vr.sequence_index} | {vr.duration_ms} ms | "
            f"cached={vr.cached} | words={vr.words_count} | "
            f"audio={vr.voice_asset_key} | vtt={vr.subtitle_asset_key}"
        )
    print(f"audio_qa_passed: {qa_report.passed} | items: {len(qa_report.items)} | normalized: {qa_report.normalized_scenes}")
    print(
        f"assembly: total={assembly.total_duration_ms} ms | "
        f"audio={assembly.assembled_audio_key} | vtt={assembly.assembled_subtitle_key}"
    )
    for sc in assembly.scenes:
        print(
            f"  assembled {sc.scene_id}: action={sc.sync_action} "
            f"video={sc.assembled_video_key}"
        )


if __name__ == "__main__":
    run_stage4_demo()