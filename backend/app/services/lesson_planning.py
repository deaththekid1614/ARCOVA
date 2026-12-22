from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.models import DocumentExtraction
from app.services.scene_contract import CONTRACT_VERSION, make_scene_id


class LessonPlanningError(ValueError):
    pass


@dataclass
class PlanWarning:
    code: str
    message: str
    ref_label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "ref_label": self.ref_label}


@dataclass
class PlannedScene:
    scene_id: str
    sequence_index: int
    narration_text: str
    voice_profile: str = "alby_default"
    source_refs: list[str] = field(default_factory=list)


@dataclass
class PlannedQuestion:
    sequence_index: int
    prompt: str
    correct_answer: str
    points: float
    hint: str
    explanation: str
    source_ref: str


@dataclass
class PlannedAssessment:
    title: str
    max_score: float
    questions: list[PlannedQuestion] = field(default_factory=list)


@dataclass
class PlannedLesson:
    title: str
    summary: str
    learning_objective: str
    worked_example: str
    recap_text: str
    xp_reward: int
    source_refs: list[str]
    scenes: list[PlannedScene] = field(default_factory=list)
    assessment: PlannedAssessment | None = None


@dataclass
class LessonPlanResult:
    contract_version: str
    lessons: list[PlannedLesson] = field(default_factory=list)
    warnings: list[PlanWarning] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.lessons) > 0

    def warnings_dicts(self) -> list[dict[str, Any]]:
        return [w.to_dict() for w in self.warnings]


_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your", "about",
    "have", "will", "what", "when", "where", "which", "their", "used", "using",
    "can", "are", "was", "were", "not", "you", "our", "lesson", "module", "page",
    "slide", "section", "also", "then", "than", "there", "these", "those", "they",
    "them", "such", "more", "most", "some", "any", "each", "many", "much", "very",
    "just", "like", "over", "under", "into", "onto", "upon", "between", "through",
}


def normalize_whitespace(text: str | None) -> str:
    return " ".join((text or "").split())


def split_sentences(text: str | None) -> list[str]:
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


def extract_keywords(text: str | None, *, limit: int = 8) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text or "")
    seen: set[str] = set()
    out: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in _STOPWORDS or low in seen:
            continue
        seen.add(low)
        out.append(low)
        if len(out) >= limit:
            break
    return out


def _sections_from_extraction(extraction: DocumentExtraction) -> list[dict[str, Any]]:
    structure = extraction.structure_json or {}
    raw_sections = structure.get("sections")
    if isinstance(raw_sections, list) and raw_sections:
        sections = [s for s in raw_sections if isinstance(s, dict)]
        if sections:
            return sections

    raw = (extraction.raw_text or "").strip()
    if not raw:
        return []
    chunks = [c.strip() for c in re.split(r"\n{2,}", raw) if c.strip()]
    return [
        {
            "ref_type": "page",
            "ref_label": f"page:{i}",
            "sequence_index": i,
            "text": chunk,
        }
        for i, chunk in enumerate(chunks, start=1)
    ]


def _title_for_section(section: dict[str, Any], index: int) -> str:
    explicit = normalize_whitespace(section.get("title") or "")
    if explicit:
        return explicit[:120]
    text = normalize_whitespace(section.get("text") or "")
    if text:
        first_line = text.split(".")[0].strip()
        if first_line:
            return first_line[:90]
    return f"Lesson {index}"


def _chunk_text_for_scenes(text: str, *, max_words: int = 40) -> list[str]:
    """Split section text into digestible scene narration chunks (~40 words each)."""
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return []

    sentences = split_sentences(cleaned)
    if not sentences:
        sentences = [cleaned]

    # Split any single over-long sentence into word chunks
    expanded: list[str] = []
    for sentence in sentences:
        words = sentence.split()
        if len(words) <= max_words:
            expanded.append(sentence)
        else:
            for i in range(0, len(words), max_words):
                expanded.append(" ".join(words[i : i + max_words]))

    chunks: list[str] = []
    current_words: list[str] = []

    for sentence in expanded:
        sw = sentence.split()
        if current_words and len(current_words) + len(sw) > max_words:
            chunks.append(" ".join(current_words))
            current_words = list(sw)
        else:
            current_words.extend(sw)

    if current_words:
        chunks.append(" ".join(current_words))

    return chunks or [cleaned]


def _build_scenes_for_section(
    section: dict[str, Any],
    *,
    voice_profile: str,
) -> list[PlannedScene]:
    label = str(section.get("ref_label") or "page:1")
    text = normalize_whitespace(section.get("text") or "")
    chunks = _chunk_text_for_scenes(text, max_words=40)

    if not chunks:
        chunks = ["Overview of this section."]

    if len(chunks) == 1:
        single = chunks[0]
        words = single.split()
        if len(words) >= 12:
            mid = max(1, len(words) // 2)
            chunks = [" ".join(words[:mid]), " ".join(words[mid:])]
        else:
            chunks = [single, f"Recap: {single}"]

    scenes: list[PlannedScene] = []
    for seq, narration in enumerate(chunks, start=1):
        scenes.append(
            PlannedScene(
                scene_id=make_scene_id(seq),
                sequence_index=seq,
                narration_text=narration[:1200],
                voice_profile=voice_profile,
                source_refs=[label],
            )
        )
    return scenes


def _build_assessment_for_section(
    *,
    title: str,
    section_text: str,
    label: str,
    keywords: list[str],
) -> tuple[PlannedAssessment, list[PlanWarning]]:
    warnings: list[PlanWarning] = []
    if len(keywords) < 1:
        warnings.append(
            PlanWarning(
                code="insufficient_keywords",
                message=f"Section '{label}' has no extractable keywords; assessment may be generic.",
                ref_label=label,
            )
        )

    first = keywords[0] if len(keywords) >= 1 else "concept"
    second = keywords[1] if len(keywords) >= 2 else first

    questions = [
        PlannedQuestion(
            sequence_index=1,
            prompt=f"Which key term is introduced in '{title}'?",
            correct_answer=first,
            points=50.0,
            hint=f"Look at source {label}.",
            explanation=f"Source {label} introduces '{first}'.",
            source_ref=label,
        ),
        PlannedQuestion(
            sequence_index=2,
            prompt=f"Name another key term from '{title}'.",
            correct_answer=second,
            points=50.0,
            hint=f"Review the main paragraph on {label}.",
            explanation=f"'{second}' appears in {label}.",
            source_ref=label,
        ),
    ]

    assessment = PlannedAssessment(
        title=f"{title} Check",
        max_score=100.0,
        questions=questions,
    )
    return assessment, warnings


def plan_lessons_from_extraction(
    extraction: DocumentExtraction,
    *,
    max_lessons: int = 6,
    voice_profile: str = "alby_default",
    xp_reward: int = 10,
) -> LessonPlanResult:
    if extraction is None:
        raise LessonPlanningError("DocumentExtraction is required for planning.")

    sections = _sections_from_extraction(extraction)
    if not sections:
        raise LessonPlanningError("No extractable sections available for planning.")

    warnings: list[PlanWarning] = []
    lessons: list[PlannedLesson] = []

    for idx, section in enumerate(sections[:max_lessons], start=1):
        label = str(section.get("ref_label") or f"page:{idx}")
        raw_text = normalize_whitespace(section.get("text") or "")
        title = _title_for_section(section, idx)

        if len(raw_text) < 40:
            warnings.append(
                PlanWarning(
                    code="section_too_short",
                    message=f"Section '{label}' has very little text ({len(raw_text)} chars); scene narration is minimal.",
                    ref_label=label,
                )
            )

        scenes = _build_scenes_for_section(section, voice_profile=voice_profile)
        keywords = extract_keywords(f"{title} {raw_text}")

        assessment, assess_warnings = _build_assessment_for_section(
            title=title,
            section_text=raw_text,
            label=label,
            keywords=keywords,
        )
        warnings.extend(assess_warnings)

        primary_narration = scenes[0].narration_text if scenes else title
        recap_narration = scenes[-1].narration_text if scenes else title

        lesson = PlannedLesson(
            title=title,
            summary=raw_text[:280] if raw_text else f"Lesson generated from {label}.",
            learning_objective=f"Understand {title.lower()} using source {label}.",
            worked_example=f"Source ({label}): {primary_narration}",
            recap_text=recap_narration[:280],
            xp_reward=xp_reward,
            source_refs=[label],
            scenes=scenes,
            assessment=assessment,
        )
        lessons.append(lesson)

    if not lessons:
        raise LessonPlanningError("Lesson planning produced zero lessons.")

    return LessonPlanResult(
        contract_version=CONTRACT_VERSION,
        lessons=lessons,
        warnings=warnings,
    )


def plan_lessons_from_structure(
    structure: dict[str, Any] | None,
    raw_text: str | None = None,
    *,
    max_lessons: int = 6,
    voice_profile: str = "alby_default",
) -> LessonPlanResult:
    """Convenience wrapper when you have structure_json/raw_text without a DB row."""
    extraction = DocumentExtraction(
        source_document_id=None,  # type: ignore[arg-type]
        status="completed",
        raw_text=raw_text,
        structure_json=structure or {},
    )
    return plan_lessons_from_extraction(
        extraction,
        max_lessons=max_lessons,
        voice_profile=voice_profile,
    )