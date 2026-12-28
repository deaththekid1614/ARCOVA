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

_COVER_PAGE_MARKERS = re.compile(
    r"\b(definition|defined as|overview|learning objective|example|"
    r"key takeaways|conclusion|in summary|step\s+\d|question)\b",
    re.IGNORECASE,
)
_CATEGORY_PREFIX = re.compile(
    r"^(?:OVERVIEW|FOUNDATIONS|HISTORY|MOTIVATION|ARCHITECTURE|"
    r"CORE\s+CONCEPT|INFRASTRUCTURE|HADOOP|STORAGE|"
    r"RESOURCE\s+MANAGEMENT|PROCESSING|MAPREDUCE|HBASE|HIVE|PIG|"
    r"COMPARISON|ECOSYSTEM\s+SUMMARY)\s+(?=[A-Z][a-z])",
    re.IGNORECASE,
)

COVER_PAGE_PROMPT_TEXT = (
    "Cover page reference only. Do not repeat the document or module title. "
    "Attach this source reference to the opening teaching concept, using the "
    "actual lesson content from the other pages."
)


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
        sections = []
        for raw_section in raw_sections:
            if not isinstance(raw_section, dict):
                continue
            section = dict(raw_section)
            raw_text = str(section.get("text") or "")
            learning_text = clean_section_content(raw_text)
            # PDF/OCR extraction can leave only replacement glyphs and bullets
            # on an otherwise blank page. Do not turn those pages into lessons.
            if not re.search(r"[A-Za-z0-9]", learning_text):
                continue
            section["_learning_text"] = learning_text
            sections.append(section)
        if sections:
            for section in sections:
                section["_learning_text"] = clean_section_content(str(section.get("text") or ""))
            if sections and _is_cover_only_section(sections[0]):
                sections[0]["_context_only"] = True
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


def _is_cover_only_section(section: dict[str, Any]) -> bool:
    """Recognize a sparse first page/slide that names a module but teaches nothing."""
    ref_type = str(section.get("ref_type") or "").lower()
    ref_label = str(section.get("ref_label") or "").lower()
    sequence = section.get("sequence_index", 1)
    if ref_type not in {"page", "slide"} or sequence != 1:
        return False
    if ref_label not in {"page:1", "slide:1"}:
        return False
    text = normalize_whitespace(str(section.get("text") or ""))
    words = text.split()
    return bool(
        0 < len(words) <= 45
        and len([line for line in str(section.get("text") or "").splitlines() if line.strip()]) <= 5
        and not _COVER_PAGE_MARKERS.search(text)
    )


def clean_section_content(text: str) -> str:
    """Remove a slide-category eyebrow while keeping the actual concept title."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if (
        len(lines) > 1
        and lines[0].isupper()
        and len(lines[0].split()) <= 4
        and not lines[1].isupper()
    ):
        lines = lines[1:]
    elif lines:
        lines[0] = _CATEGORY_PREFIX.sub("", lines[0], count=1)
    return "\n".join(lines)


def _title_for_section(section: dict[str, Any], index: int) -> str:
    explicit = normalize_whitespace(section.get("title") or "")
    if explicit:
        return explicit[:120]
    raw_text = str(section.get("_learning_text") or section.get("text") or "")
    lines = [normalize_whitespace(line) for line in raw_text.splitlines() if line.strip()]
    if lines:
        first_line = lines[0]
        # Slide decks commonly put a category label such as OVERVIEW,
        # ARCHITECTURE, or STORAGE above the actual concept title.
        if first_line.isupper() and len(lines) > 1:
            first_line = lines[1]
        else:
            first_line = first_line.split(".")[0].strip()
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
    text = normalize_whitespace(
        section.get("_learning_text") or section.get("text") or ""
    )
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

    # Keep the lesson count bounded while covering every extracted page/slide.
    # The previous fallback used sections[:max_lessons], silently dropping the
    # rest of any multi-page document when AI planning failed validation.
    lesson_count = max(1, min(int(max_lessons), len(sections)))
    base_size, extra_sections = divmod(len(sections), lesson_count)
    groups: list[list[dict[str, Any]]] = []
    cursor = 0
    for group_index in range(lesson_count):
        group_size = base_size + (1 if group_index < extra_sections else 0)
        groups.append(sections[cursor : cursor + group_size])
        cursor += group_size

    for idx, group in enumerate(groups, start=1):
        labels = [
            str(section.get("ref_label") or f"page:{idx}")
            for section in group
        ]
        content_group = [section for section in group if not section.get("_context_only")]
        section_texts = [
            normalize_whitespace(
                section.get("_learning_text") or section.get("text") or ""
            )
            for section in content_group
        ]
        raw_text = "\n\n".join(text for text in section_texts if text)
        first_title = (
            _title_for_section(content_group[0], idx)
            if content_group
            else f"Introduction {idx}"
        )
        title = first_title

        content_labels = [
            str(section.get("ref_label") or f"page:{idx}")
            for section in content_group
        ]
        for label, section_text in zip(content_labels, section_texts):
            if len(section_text) < 40:
                warnings.append(
                    PlanWarning(
                        code="section_too_short",
                        message=f"Section '{label}' has very little text ({len(section_text)} chars); scene narration is minimal.",
                        ref_label=label,
                    )
                )

        scenes: list[PlannedScene] = []
        for section in content_group:
            for section_scene in _build_scenes_for_section(
                section,
                voice_profile=voice_profile,
            ):
                sequence_index = len(scenes) + 1
                scenes.append(
                    PlannedScene(
                        scene_id=make_scene_id(sequence_index),
                        sequence_index=sequence_index,
                        narration_text=section_scene.narration_text,
                        voice_profile=section_scene.voice_profile,
                        source_refs=list(section_scene.source_refs),
                    )
                )

        cover_labels = [
            str(section.get("ref_label"))
            for section in group
            if section.get("_context_only") and section.get("ref_label")
        ]
        if cover_labels and scenes:
            scenes[0].source_refs = list(
                dict.fromkeys([*cover_labels, *scenes[0].source_refs])
            )

        keywords = extract_keywords(f"{title} {raw_text}")
        assessment, assess_warnings = _build_assessment_for_section(
            title=title,
            section_text=raw_text,
            label=labels[0],
            keywords=keywords,
        )
        warnings.extend(assess_warnings)

        primary_narration = scenes[0].narration_text if scenes else title
        recap_narration = scenes[-1].narration_text if scenes else title
        lessons.append(
            PlannedLesson(
                title=title,
                summary=raw_text[:280] if raw_text else f"Lesson generated from {labels[0]}.",
                learning_objective=f"Understand {first_title.lower()} across {len(group)} source section(s).",
                worked_example=f"Source ({labels[0]}): {primary_narration}",
                recap_text=recap_narration[:280],
                xp_reward=xp_reward,
                source_refs=labels,
                scenes=scenes,
                assessment=assessment,
            )
        )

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
