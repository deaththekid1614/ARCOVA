from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

from app.services.source_storage import SourceStorageError, read_source_file


class DocumentExtractionError(ValueError):
    pass


@dataclass
class ExtractedReference:
    ref_type: str
    ref_label: str
    excerpt: str | None
    sequence_index: int


@dataclass
class ExtractedDocument:
    file_type: str
    raw_text: str
    structure_json: dict[str, Any]
    page_count: int | None = None
    slide_count: int | None = None
    references: list[ExtractedReference] = field(default_factory=list)


def _normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return "\n".join(line.strip() for line in text.replace("\r\n", "\n").split("\n")).strip()


def _excerpt(text: str, max_len: int = 280) -> str | None:
    cleaned = text.strip()
    if not cleaned:
        return None
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip() + "..."


def _extract_pdf(data: bytes) -> ExtractedDocument:
    try:
        from pypdf import PdfReader
    except Exception as exc:
        raise DocumentExtractionError("pypdf is not available") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise DocumentExtractionError(f"Failed to parse PDF: {exc}") from exc

    sections: list[dict[str, Any]] = []
    references: list[ExtractedReference] = []
    all_texts: list[str] = []

    page_total = len(reader.pages)
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = _normalize_text(page.extract_text())
        except Exception:
            text = ""
        all_texts.append(text)
        sections.append({
            "ref_type": "page",
            "ref_label": f"page:{idx}",
            "sequence_index": idx,
            "text": text,
        })
        references.append(
            ExtractedReference(
                ref_type="page",
                ref_label=f"page:{idx}",
                excerpt=_excerpt(text),
                sequence_index=idx,
            )
        )

    raw_text = "\n\n".join(t for t in all_texts if t).strip()
    if not raw_text:
        raise DocumentExtractionError(
            "No extractable text found in PDF (may be scanned images without OCR)."
        )

    return ExtractedDocument(
        file_type="pdf",
        raw_text=raw_text,
        structure_json={"sections": sections},
        page_count=page_total,
        slide_count=None,
        references=references,
    )


def _is_docx_heading(paragraph: Any) -> bool:
    style_name = (getattr(paragraph.style, "name", "") or "").lower()
    return style_name.startswith("heading") or style_name == "title"


def _extract_docx(data: bytes) -> ExtractedDocument:
    try:
        import docx
    except Exception as exc:
        raise DocumentExtractionError("python-docx is not available") from exc

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentExtractionError(f"Failed to parse DOCX: {exc}") from exc

    sections: list[dict[str, Any]] = []
    references: list[ExtractedReference] = []
    current_lines: list[str] = []
    current_title: str | None = None
    section_index = 0

    def flush_section() -> None:
        nonlocal current_lines, current_title, section_index
        text = "\n".join(current_lines).strip()
        if not text and not current_title:
            return
        section_index += 1
        label = f"page:{section_index}"
        combined = text
        if current_title and current_title not in text:
            combined = f"{current_title}\n{text}".strip()
        sections.append({
            "ref_type": "page",
            "ref_label": label,
            "title": current_title,
            "sequence_index": section_index,
            "text": combined,
        })
        references.append(
            ExtractedReference(
                ref_type="page",
                ref_label=label,
                excerpt=_excerpt(combined),
                sequence_index=section_index,
            )
        )
        current_lines = []
        current_title = None

    for paragraph in document.paragraphs:
        text = _normalize_text(paragraph.text)
        if not text:
            continue
        if _is_docx_heading(paragraph):
            flush_section()
            current_title = text
        else:
            current_lines.append(text)

    # Include table text cells
    for table in getattr(document, "tables", []) or []:
        for row in table.rows:
            cells = [_normalize_text(cell.text) for cell in row.cells]
            row_text = " | ".join(c for c in cells if c)
            if row_text:
                current_lines.append(row_text)

    flush_section()

    if not sections:
        raise DocumentExtractionError("No extractable text found in DOCX.")

    raw_text = "\n\n".join(s["text"] for s in sections if s.get("text")).strip()
    return ExtractedDocument(
        file_type="docx",
        raw_text=raw_text,
        structure_json={"sections": sections},
        page_count=None,
        slide_count=None,
        references=references,
    )


def _extract_pptx(data: bytes) -> ExtractedDocument:
    try:
        from pptx import Presentation
    except Exception as exc:
        raise DocumentExtractionError("python-pptx is not available") from exc

    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise DocumentExtractionError(f"Failed to parse PPTX: {exc}") from exc

    sections: list[dict[str, Any]] = []
    references: list[ExtractedReference] = []
    all_texts: list[str] = []

    slide_total = len(presentation.slides)
    for idx, slide in enumerate(presentation.slides, start=1):
        slide_lines: list[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                text = _normalize_text(shape.text_frame.text)
                if text:
                    slide_lines.append(text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [_normalize_text(cell.text) for cell in row.cells]
                    row_text = " | ".join(c for c in cells if c)
                    if row_text:
                        slide_lines.append(row_text)

        slide_text = "\n".join(slide_lines).strip()
        all_texts.append(slide_text)
        label = f"slide:{idx}"
        sections.append({
            "ref_type": "slide",
            "ref_label": label,
            "sequence_index": idx,
            "text": slide_text,
        })
        references.append(
            ExtractedReference(
                ref_type="slide",
                ref_label=label,
                excerpt=_excerpt(slide_text),
                sequence_index=idx,
            )
        )

    raw_text = "\n\n".join(t for t in all_texts if t).strip()
    if not raw_text:
        raise DocumentExtractionError("No extractable text found in PPTX.")

    return ExtractedDocument(
        file_type="pptx",
        raw_text=raw_text,
        structure_json={"sections": sections},
        page_count=None,
        slide_count=slide_total,
        references=references,
    )


def extract_document_from_bytes(file_type: str, data: bytes) -> ExtractedDocument:
    ft = file_type.lower().strip()
    if ft == "pdf":
        return _extract_pdf(data)
    if ft == "docx":
        return _extract_docx(data)
    if ft == "pptx":
        return _extract_pptx(data)
    raise DocumentExtractionError(f"Unsupported file type '{file_type}' for extraction.")


def extract_document_from_storage(file_type: str, storage_key: str) -> ExtractedDocument:
    try:
        data = read_source_file(storage_key)
    except SourceStorageError as exc:
        raise DocumentExtractionError(str(exc)) from exc
    return extract_document_from_bytes(file_type, data)