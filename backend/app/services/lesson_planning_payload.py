
"""Build a stable generation-pipeline payload from lesson planning results.

The legacy lesson plan remains unchanged. AI-generated metadata and planning
diagnostics are exposed as separate, JSON-compatible fields.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.services.lesson_director_metadata import (
    serialize_lesson_director_metadata,
)


class LessonPlanningPayloadError(ValueError):
    """Raised when a lesson planning outcome cannot form a pipeline payload."""


@dataclass(frozen=True)
class LessonPlanningPayload:
    """Combined output for the existing generation pipeline."""

    legacy_plan: Any
    ai_metadata_json: str
    used_ai: bool
    used_fallback: bool
    warnings: tuple[str, ...]
    visual_director_used_ai: bool = False
    visual_director_used_fallback: bool = False

    @property
    def has_ai_metadata(self) -> bool:
        return self.ai_metadata_json != ""

    def metadata_as_dict(self) -> dict[str, Any]:
        """Return metadata as a dictionary when metadata is available."""

        if not self.ai_metadata_json:
            return {}

        value = json.loads(self.ai_metadata_json)

        if not isinstance(value, dict):
            raise LessonPlanningPayloadError(
                "Serialized AI metadata must contain a JSON object."
            )

        return value


def _read_attribute(value: Any, name: str, default: Any = None) -> Any:
    """Read a value from either an object or a mapping."""

    if isinstance(value, dict):
        return value.get(name, default)

    return getattr(value, name, default)


def _normalize_warnings(value: Any) -> tuple[str, ...]:
    """Convert warning objects or strings into stable display strings."""

    if value is None:
        return ()

    if isinstance(value, str):
        return (value,) if value.strip() else ()

    if not isinstance(value, (list, tuple)):
        value = [value]

    normalized: list[str] = []

    for warning in value:
        if warning is None:
            continue

        if isinstance(warning, str):
            message = warning.strip()
        else:
            code = _read_attribute(warning, "code", "")
            message = _read_attribute(warning, "message", "")

            if not message:
                message = str(warning)
            elif code:
                message = f"{code}: {message}"

            message = str(message).strip()

        if message:
            normalized.append(message)

    return tuple(normalized)


def build_lesson_planning_payload(
    outcome: Any,
) -> LessonPlanningPayload:
    """Convert a LessonPlanningOutcome into a pipeline-ready payload.

    This function does not write to the database, alter lesson objects,
    synthesize audio, or execute any generated visual instructions.
    """

    if outcome is None:
        raise LessonPlanningPayloadError(
            "Lesson planning outcome cannot be None."
        )

    legacy_plan = _read_attribute(outcome, "legacy_plan")

    if legacy_plan is None:
        raise LessonPlanningPayloadError(
            "Lesson planning outcome does not contain a legacy plan."
        )

    ai_plan = _read_attribute(outcome, "ai_plan")

    used_ai = bool(_read_attribute(outcome, "used_ai", False))
    used_fallback = bool(
        _read_attribute(outcome, "used_fallback", False)
    )

    warnings = _normalize_warnings(
        _read_attribute(outcome, "warnings", ())
    )
    visual_storyboards = _read_attribute(outcome, "visual_storyboards", [])
    visual_used_ai = bool(
        _read_attribute(outcome, "visual_director_used_ai", False)
    )
    visual_used_fallback = bool(
        _read_attribute(outcome, "visual_director_used_fallback", False)
    )

    metadata: dict[str, Any] = {}

    if ai_plan is not None:
        try:
            metadata = json.loads(serialize_lesson_director_metadata(ai_plan))
        except Exception as exc:
            raise LessonPlanningPayloadError(
                "Could not serialize Lesson Director metadata."
            ) from exc

    if isinstance(visual_storyboards, list) and visual_storyboards:
        metadata["visual_director"] = {
            "used_ai": visual_used_ai,
            "used_fallback": visual_used_fallback,
            "lessons": visual_storyboards,
        }

    ai_metadata_json = (
        json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))
        if metadata else ""
    )

    return LessonPlanningPayload(
        legacy_plan=legacy_plan,
        ai_metadata_json=ai_metadata_json,
        used_ai=used_ai,
        used_fallback=used_fallback,
        warnings=warnings,
        visual_director_used_ai=visual_used_ai,
        visual_director_used_fallback=visual_used_fallback,
    )
