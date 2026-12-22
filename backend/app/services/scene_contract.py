from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONTRACT_VERSION = "1.0"


class SceneContractError(ValueError):
    pass


@dataclass
class ContractScene:
    scene_id: str
    sequence_index: int
    narration_text: str
    voice_profile: str = "alby_default"
    target_duration_ms: int | None = None
    duration_ms: int | None = None
    voice_asset_key: str | None = None
    visual_asset_key: str | None = None
    subtitle_asset_key: str | None = None
    word_timings_key: str | None = None
    source_refs: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "sequence_index": self.sequence_index,
            "narration_text": self.narration_text,
            "voice_profile": self.voice_profile,
            "target_duration_ms": self.target_duration_ms,
            "duration_ms": self.duration_ms,
            "voice_asset_key": self.voice_asset_key,
            "visual_asset_key": self.visual_asset_key,
            "subtitle_asset_key": self.subtitle_asset_key,
            "word_timings_key": self.word_timings_key,
            "source_refs": self.source_refs,
        }


@dataclass
class LessonSceneContract:
    contract_version: str
    lesson_id: str
    language: str = "en"
    scenes: list[ContractScene] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "lesson_id": self.lesson_id,
            "language": self.language,
            "scenes": [s.to_dict() for s in self.scenes],
        }

    def sorted_scenes(self) -> list[ContractScene]:
        return sorted(self.scenes, key=lambda s: (s.sequence_index, s.scene_id))


def validate_scene_contract_dict(data: dict[str, Any]) -> LessonSceneContract:
    if not isinstance(data, dict):
        raise SceneContractError("Contract payload must be a JSON object.")

    version = str(data.get("contract_version") or "")
    if not version:
        raise SceneContractError("Missing contract_version.")

    lesson_id = str(data.get("lesson_id") or "")
    if not lesson_id:
        raise SceneContractError("Missing lesson_id.")

    language = str(data.get("language") or "en")
    raw_scenes = data.get("scenes")
    if not isinstance(raw_scenes, list) or len(raw_scenes) == 0:
        raise SceneContractError("Contract must include at least one scene.")

    scenes: list[ContractScene] = []
    seen_ids: set[str] = set()
    seen_seq: set[int] = set()

    for idx, item in enumerate(raw_scenes, start=1):
        if not isinstance(item, dict):
            raise SceneContractError(f"Scene #{idx} must be an object.")
        scene_id = str(item.get("scene_id") or "").strip()
        if not scene_id:
            raise SceneContractError(f"Scene #{idx} missing scene_id.")
        if scene_id in seen_ids:
            raise SceneContractError(f"Duplicate scene_id '{scene_id}'.")

        seq = item.get("sequence_index")
        if not isinstance(seq, int) or seq < 1:
            raise SceneContractError(f"Scene '{scene_id}' has invalid sequence_index.")
        if seq in seen_seq:
            raise SceneContractError(f"Duplicate sequence_index {seq}.")
        seen_ids.add(scene_id)
        seen_seq.add(seq)

        narration = str(item.get("narration_text") or "").strip()
        if not narration:
            raise SceneContractError(f"Scene '{scene_id}' missing narration_text.")

        source_refs = item.get("source_refs")
        if source_refs is None:
            source_refs = []
        elif not isinstance(source_refs, list):
            raise SceneContractError(f"Scene '{scene_id}' source_refs must be a list.")

        scenes.append(
            ContractScene(
                scene_id=scene_id,
                sequence_index=seq,
                narration_text=narration,
                voice_profile=str(item.get("voice_profile") or "alby_default"),
                target_duration_ms=item.get("target_duration_ms"),
                duration_ms=item.get("duration_ms"),
                voice_asset_key=item.get("voice_asset_key"),
                visual_asset_key=item.get("visual_asset_key"),
                subtitle_asset_key=item.get("subtitle_asset_key"),
                word_timings_key=item.get("word_timings_key"),
                source_refs=source_refs,
            )
        )

    scenes.sort(key=lambda s: (s.sequence_index, s.scene_id))
    return LessonSceneContract(
        contract_version=version,
        lesson_id=lesson_id,
        language=language,
        scenes=scenes,
    )


def load_scene_contract_file(path: str | Path) -> LessonSceneContract:
    file_path = Path(path)
    if not file_path.is_file():
        raise SceneContractError(f"Contract file not found: {file_path}")
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SceneContractError(f"Invalid JSON in contract file: {exc}") from exc
    return validate_scene_contract_dict(data)


def scene_cache_key(
    *,
    contract_version: str = CONTRACT_VERSION,
    lesson_id: str,
    scene_id: str,
    narration_text: str,
    voice_profile: str,
    speed: float = 1.0,
    provider: str,
    model: str,
    output_format: str = "wav",
) -> str:
    normalized_text = " ".join((narration_text or "").split())
    raw = "|".join(
        [
            str(contract_version),
            str(lesson_id),
            str(scene_id),
            normalized_text,
            str(voice_profile),
            f"{float(speed):.3f}",
            str(provider),
            str(model),
            str(output_format),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def make_scene_id(sequence_index: int) -> str:
    return f"scene_{sequence_index:03d}"