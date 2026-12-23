
"""Serialize AI Lesson Director metadata for safe, additive persistence.

This module deliberately does not modify database models or execute generated
visual content. It converts validated Pydantic output into JSON-compatible
metadata that can be stored separately from the legacy lesson plan.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any


class LessonDirectorMetadataError(ValueError):
    """Raised when Lesson Director metadata cannot be serialized safely."""


# These fields are handled by the existing lesson/scene persistence pipeline.
_CORE_SCENE_FIELDS = {
    "scene_id",
    "sequence_index",
    "narration_text",
    "voice_profile",
    "source_refs",
    "target_duration_ms",
    "duration_ms",
}

# Only metadata fields relevant to the Lesson Director's additional output
# are included. Matching is case-insensitive.
_METADATA_FIELD_NAMES = {
    "visual_spec",
    "visual_specification",
    "visual",
    "key_terms",
    "pronunciation",
    "pronunciation_guide",
    "pronunciation_notes",
    "on_screen_text",
    "teaching_notes",
    "visual_notes",
    "interaction_notes",
}


def _to_plain_data(value: Any, *, path: str = "metadata") -> Any:
    """Convert supported values into JSON-compatible Python data."""

    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")

    elif hasattr(value, "dict") and callable(value.dict):
        value = value.dict()

    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            raise LessonDirectorMetadataError(
                f"Non-finite number found at {path}."
            )
        return value

    if isinstance(value, Mapping):
        converted: dict[str, Any] = {}

        for key, item in value.items():
            if not isinstance(key, str):
                raise LessonDirectorMetadataError(
                    f"Non-string object key found at {path}."
                )

            converted[key] = _to_plain_data(
                item,
                path=f"{path}.{key}",
            )

        return converted

    if isinstance(value, Sequence) and not isinstance(
        value, (str, bytes, bytearray)
    ):
        return [
            _to_plain_data(item, path=f"{path}[{index}]")
            for index, item in enumerate(value)
        ]

    raise LessonDirectorMetadataError(
        f"Unsupported metadata value at {path}: "
        f"{type(value).__name__}."
    )


def _model_data(value: Any, *, path: str) -> dict[str, Any]:
    """Return a model or mapping as a plain dictionary."""

    data = _to_plain_data(value, path=path)

    if not isinstance(data, dict):
        raise LessonDirectorMetadataError(
            f"Expected an object at {path}."
        )

    return data


def _is_metadata_field(field_name: str) -> bool:
    """Identify additional Lesson Director metadata fields."""

    normalized = field_name.strip().lower()

    if normalized in _METADATA_FIELD_NAMES:
        return True

    # Accommodate future schema additions with clearly named metadata fields.
    return (
        normalized.startswith("visual_")
        or normalized.startswith("pronunciation_")
        or normalized.endswith("_key_terms")
    )


def _extract_scene_metadata(scene: Mapping[str, Any]) -> dict[str, Any]:
    """Extract additional metadata without duplicating legacy scene fields."""

    metadata: dict[str, Any] = {}

    for field_name, value in scene.items():
        normalized = field_name.strip().lower()

        if normalized in _CORE_SCENE_FIELDS:
            continue

        if _is_metadata_field(field_name):
            metadata[field_name] = value

    return metadata


def build_lesson_director_metadata(plan: Any) -> dict[str, Any]:
    """Build a JSON-compatible metadata document from a validated AI plan.

    The returned structure preserves lesson and scene ordering. It includes
    only additional Lesson Director metadata, leaving legacy lesson content
    and persistence untouched.
    """

    plan_data = _model_data(plan, path="plan")

    lessons = plan_data.get("lessons")

    if not isinstance(lessons, list):
        raise LessonDirectorMetadataError(
            "Lesson plan must contain a lessons list."
        )

    metadata_lessons: list[dict[str, Any]] = []

    for lesson_index, lesson_value in enumerate(lessons, start=1):
        lesson = _model_data(
            lesson_value,
            path=f"lessons[{lesson_index - 1}]",
        )

        scenes = lesson.get("scenes", [])

        if not isinstance(scenes, list):
            raise LessonDirectorMetadataError(
                f"Lesson {lesson_index} scenes must be a list."
            )

        metadata_scenes: list[dict[str, Any]] = []

        for scene_index, scene_value in enumerate(scenes, start=1):
            scene = _model_data(
                scene_value,
                path=(
                    f"lessons[{lesson_index - 1}]"
                    f".scenes[{scene_index - 1}]"
                ),
            )

            scene_metadata = _extract_scene_metadata(scene)

            if not scene_metadata:
                continue

            metadata_scenes.append(
                {
                    "scene_id": scene.get(
                        "scene_id",
                        f"scene_{scene_index}",
                    ),
                    "sequence_index": scene.get(
                        "sequence_index",
                        scene_index,
                    ),
                    "metadata": scene_metadata,
                }
            )

        if metadata_scenes:
            metadata_lessons.append(
                {
                    "lesson_index": lesson_index,
                    "title": lesson.get("title"),
                    "scenes": metadata_scenes,
                }
            )

    result = {
        "metadata_version": "1.0",
        "contract_version": plan_data.get("contract_version"),
        "lessons": metadata_lessons,
    }

    # Confirm that the complete result can be serialized as strict JSON.
    try:
        json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise LessonDirectorMetadataError(
            "Lesson Director metadata is not valid JSON."
        ) from exc

    return result


def serialize_lesson_director_metadata(plan: Any) -> str:
    """Return compact UTF-8-compatible JSON text for database persistence."""

    metadata = build_lesson_director_metadata(plan)

    return json.dumps(
        metadata,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
