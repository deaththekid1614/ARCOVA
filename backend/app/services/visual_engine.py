from __future__ import annotations

import ast
import hashlib
import itertools
import json
import math
import re
import shutil
import subprocess
import textwrap
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pydantic import ValidationError

from app.config import settings
from app.services.lesson_plan_schema import (
    VisualElement,
    VisualPosition,
    VisualSpecification,
    VisualType,
)
from app.services.lesson_planning import clean_section_content
from app.services.media import safe_media_path


class VisualEngineError(RuntimeError):
    """Raised when a scene visual cannot be safely rendered."""


@dataclass(frozen=True)
class VisualRenderResult:
    scene_id: str
    asset_key: str
    width: int
    height: int
    duration_ms: int
    renderer: str
    checksum_sha256: str
    cached: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "asset_key": self.asset_key,
            "width": self.width,
            "height": self.height,
            "duration_ms": self.duration_ms,
            "renderer": self.renderer,
            "checksum_sha256": self.checksum_sha256,
            "cached": self.cached,
        }


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/arialbd.ttf", "arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/arial.ttf", "arial.ttf"]
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrapped_lines(text: str, width: int, font: ImageFont.ImageFont) -> list[str]:
    words = (text or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and font.getlength(candidate) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def _clean_visual_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    for codepoint in (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212):
        value = value.replace(chr(codepoint), "-")
    value = value.replace(chr(0x2192), " to ").replace(chr(0x21D2), " to ")
    value = value.replace(chr(0x2022), " ")
    value = value.replace(chr(0x200B), "").replace(chr(0xFEFF), "")
    value = value.replace(chr(0xFFFD), "-")
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    value = re.sub(r"[_/]+", " ", value)
    return " ".join(value.split()).strip()


_PRESENTATION_LABELS: dict[str, tuple[str, str]] = {
    "input 6": ("Input sequence", "Six token positions, padded to one fixed length"),
    "embedding 6 16": ("Embedding vectors", "Each of six tokens becomes a 16-value vector"),
    "lstm 6 32": ("LSTM sequence", "Keeps a 32-feature state at every token"),
    "attention 6 32": ("Attention weights", "Highlights the token features that matter"),
    "pool 32": ("Pooled context", "Compresses the sequence into 32 values"),
    "sentiment analysis task": ("Sentiment classification", "Read a review and predict its polarity"),
    "positive label 1": ("Positive review", "Encoded as class 1 in the training labels"),
    "negative label 0": ("Negative review", "Encoded as class 0 in the training labels"),
    "text input": ("Review text", "The sentence the model will classify"),
    "positive class": ("Positive", "A probability above the chosen threshold"),
    "negative class": ("Negative", "A probability at or below the threshold"),
    "tokenizer": ("Tokenizer", "Builds a word-to-integer vocabulary"),
    "padding": ("Padding", "Makes each token sequence the same length"),
    "sigmoid": ("Sigmoid score", "Turns the model output into a value from 0 to 1"),
    "dense": ("Dense layer", "Combines features before the final prediction"),
    "volume": ("Volume", "how much data"),
    "velocity": ("Velocity", "how fast it arrives"),
    "variety": ("Variety", "different data types"),
    "veracity": ("Veracity", "how reliable it is"),
    "value": ("Value", "useful insight from data"),
    "social media": ("Social media", "posts, messages, and activity"),
    "iot sensor": ("IoT sensors", "live readings from devices"),
    "legacy db": ("Traditional database", "struggles as data grows"),
    "overload": ("System overload", "queries become slow"),
    "file system": ("File processing", "store records in files"),
    "dbms": ("Relational database", "organize data in tables"),
    "data warehouse": ("Data warehouse", "combine data for analysis"),
    "distributed": ("Distributed computing", "share work across machines"),
    "volume up": ("More data", "larger datasets to process"),
    "complexity up": ("More complexity", "more formats and relationships"),
    "hadoop icon": ("Hadoop", "distributed storage and processing"),
    "hdfs": ("HDFS", "stores data across cluster nodes"),
    "mapreduce": ("MapReduce", "processes data in parallel"),
    "map reduce": ("MapReduce", "processes data in parallel"),
    "yarn": ("YARN", "allocates cluster resources"),
    "namenode": ("NameNode", "tracks files and block locations"),
    "name node": ("NameNode", "tracks files and block locations"),
    "data node": ("DataNode", "stores the data blocks"),
    "map": ("Map", "creates key-value pairs"),
    "shuffle sort": ("Shuffle and sort", "groups matching keys"),
    "reduce": ("Reduce", "combines values into results"),
    "input record": ("Input record", "one piece of source data"),
    "key value": ("Key-value pair", "a key linked to its value"),
    "word": ("Word", "the item being counted"),
    "count": ("Count", "number of times it appears"),
    "hive": ("Hive", "query data with HiveQL"),
    "pig": ("Pig", "write data flows with Pig Latin"),
    "sql query": ("SQL query", "describe the data request"),
    "mapreduce job": ("MapReduce job", "runs the request in parallel"),
    "map reduce job": ("MapReduce job", "runs the request in parallel"),
    "pig script": ("Pig Latin script", "describe each processing step"),
    "job": ("Processing job", "runs across the cluster"),
    "hbase": ("HBase", "access large tables by row key"),
    "h base": ("HBase", "access large tables by row key"),
    "hive ql": ("HiveQL", "query and summarize data"),
    "table": ("Table", "rows grouped by a key"),
    "column family": ("Column family", "related columns stored together"),
    "recommendation": ("Recommendation", "suggest an item to a user"),
    "pipeline": ("Data pipeline", "storage, processing, and analysis"),
    "insight": ("Insight", "a useful finding in the data"),
    "master node": ("Master node", "coordinates cluster work"),
    "worker nodes": ("Worker nodes", "process assigned data"),
    "coordination": ("Coordination", "assign, process, report"),
    "scale": ("Scalability", "add nodes as data grows"),
    "cost": ("Cost", "share resources efficiently"),
    "open source": ("Open source", "code can be inspected and improved"),
    "fault tolerance": ("Fault tolerance", "recover when a node fails"),
    "cost effective": ("Cost effective", "use groups of standard machines"),
    "flexible formats": ("Flexible formats", "handle varied source data"),
    "high scalability": ("High scalability", "grow storage and processing"),
    "block": ("Data block", "a chunk stored in HDFS"),
    "replica": ("Replica", "a backup copy on another node"),
    "node failure": ("Node failure", "one machine becomes unavailable"),
    "recovery": ("Recovery", "another copy keeps data available"),
    "uptime": ("Continuous operation", "the cluster keeps serving work"),
}


def _presentation_label(text: str) -> str:
    cleaned = _clean_visual_text(text)
    key = re.sub(r"[^a-z0-9 ]+", " ", cleaned.casefold())
    key = " ".join(key.split())
    heading, detail = _PRESENTATION_LABELS.get(key, (cleaned, ""))
    return f"{heading}|{detail}" if detail else heading


def _draw_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[int, int, int, int],
    *,
    font: ImageFont.ImageFont,
    fill: str,
    line_gap: int = 8,
    max_lines: int = 5,
) -> int:
    left, top, right, bottom = box
    lines = _wrapped_lines(_clean_visual_text(text), right - left, font)[:max_lines]
    y = top
    line_height = max(1, font.getbbox("Ag")[3] - font.getbbox("Ag")[1])
    for line in lines:
        if y + line_height > bottom:
            break
        draw.text((left, y), line, font=font, fill=fill)
        y += line_height + line_gap
    return y


def _draw_centered_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[int, int, int, int],
    *,
    font: ImageFont.ImageFont,
    fill: str,
    line_gap: int = 7,
    max_lines: int = 3,
) -> int:
    left, top, right, bottom = box
    lines = _wrapped_lines(_clean_visual_text(text), right - left, font)[:max_lines]
    line_height = max(1, font.getbbox("Ag")[3] - font.getbbox("Ag")[1])
    block_height = len(lines) * line_height + max(0, len(lines) - 1) * line_gap
    y = top + max(0, (bottom - top - block_height) // 2)
    for line in lines:
        x = left + max(0, round((right - left - font.getlength(line)) / 2))
        draw.text((x, y), line, font=font, fill=fill)
        y += line_height + line_gap
    return y


def _draw_card_label(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[int, int, int, int],
    *,
    font: ImageFont.ImageFont,
    fill: str,
    max_lines: int = 4,
    align: str = "center",
    show_explanation: bool = True,
) -> None:
    value = _presentation_label(text)
    if "|" not in value:
        if align == "center":
            _draw_centered_text_block(draw, value, box, font=font, fill=fill, max_lines=max_lines)
        else:
            left, top, right, bottom = box
            lines = _wrapped_lines(value, right - left, font)[:max_lines]
            line_height = font.getbbox("Ag")[3] - font.getbbox("Ag")[1]
            y = top + max(0, (bottom - top - len(lines) * (line_height + 5)) // 2)
            for line in lines:
                draw.text((left, y), line, font=font, fill=fill)
                y += line_height + 5
        return
    heading, detail = value.split("|", 1)
    if not show_explanation:
        value = heading
        if align == "center":
            _draw_centered_text_block(draw, value, box, font=font, fill=fill, max_lines=2)
        else:
            left, top, right, bottom = box
            lines = _wrapped_lines(value, right - left, font)[:2]
            line_height = font.getbbox("Ag")[3] - font.getbbox("Ag")[1]
            y = top + max(0, (bottom - top - len(lines) * line_height) // 2)
            for line in lines:
                draw.text((left, y), line, font=font, fill=fill)
                y += line_height + 4
        return
    left, top, right, bottom = box
    heading_size = max(17, min(23, getattr(font, "size", 19) + 1))
    heading_font = _font(heading_size, bold=True)
    while heading_size > 17 and max(heading_font.getlength(line) for line in heading.split()) > right - left:
        heading_size -= 1
        heading_font = _font(heading_size, bold=True)
    detail_font = _font(max(16, min(19, getattr(font, "size", 19) - 1)))
    heading_lines = _wrapped_lines(heading, right - left, heading_font)[:2]
    hline = heading_font.getbbox("Ag")[3] - heading_font.getbbox("Ag")[1]
    dline = detail_font.getbbox("Ag")[3] - detail_font.getbbox("Ag")[1]
    available_detail_lines = max(1, min(4, (bottom - top - 10 - len(heading_lines) * (hline + 3)) // (dline + 5)))
    detail_lines = _wrapped_lines(detail, right - left, detail_font)[:available_detail_lines]
    total_h = len(heading_lines) * hline + 10 + len(detail_lines) * dline + max(0, len(detail_lines) - 1) * 5
    y = top + max(0, (bottom - top - total_h) // 2)
    for line in heading_lines:
        x = (left if align != "center" else
             left + max(0, round((right - left - heading_font.getlength(line)) / 2)))
        draw.text((x, y), line, font=heading_font, fill=fill)
        y += hline + 3
    y += 7
    for line in detail_lines:
        x = (left if align != "center" else
             left + max(0, round((right - left - detail_font.getlength(line)) / 2)))
        draw.text((x, y), line, font=detail_font, fill=fill)
        y += dline + 5


def _draw_code_panel(
    draw: ImageDraw.ImageDraw,
    elements: list[VisualElement],
    *,
    width: int,
    height: int,
    margin: int,
    accent_a: str,
    accent_b: str,
    ink: str,
    panel_fill: str,
    explanation: str | None = None,
) -> None:
    """Render source code beside a short explanation of the active statement."""
    left = margin + 40
    canvas_right = width - margin - 40
    right = left + round((canvas_right - left) * 0.64) if explanation else canvas_right
    lines = [str(element.content).replace("\t", "    ") for element in elements[:8]]
    available_top, available_bottom = 246, height - 54
    panel_height = min(
        available_bottom - available_top,
        max(300, 150 + len(lines) * 60),
    )
    top = available_top
    bottom = top + panel_height

    # When the visible code creates a literal Python list, show its actual
    # index/value mapping above the code. Selected indexes light up as the
    # walkthrough reveals those statements. This stays data-driven: other
    # code examples keep the regular code-and-explanation layout.
    list_name: str | None = None
    list_values: list[Any] | None = None
    selected_indices: set[int] = set()
    parsed_lines: list[ast.stmt] = []
    for code in lines:
        try:
            parsed_lines.extend(ast.parse(code).body)
        except (SyntaxError, ValueError):
            continue
    for statement in parsed_lines:
        if isinstance(statement, ast.Assign) and isinstance(statement.value, ast.List):
            try:
                candidate_values = ast.literal_eval(statement.value)
            except (ValueError, TypeError):
                continue
            if (
                isinstance(candidate_values, list)
                and candidate_values
                and len(candidate_values) <= 8
                and all(isinstance(item, (int, float, str, bool)) for item in candidate_values)
                and statement.targets
                and isinstance(statement.targets[0], ast.Name)
            ):
                list_name = statement.targets[0].id
                list_values = candidate_values
                break
    if list_name and list_values is not None:
        for statement in parsed_lines:
            for node in ast.walk(statement):
                if (
                    isinstance(node, ast.Subscript)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == list_name
                ):
                    try:
                        index = ast.literal_eval(node.slice)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(index, int) and 0 <= index < len(list_values):
                        selected_indices.add(index)
        strip_left = left
        strip_right = canvas_right
        strip_top = 224
        gap = 10
        chip_width = (strip_right - strip_left - gap * (len(list_values) - 1)) // len(list_values)
        index_font = _font(13, bold=True)
        value_font = _font(22, bold=True)
        for index, item in enumerate(list_values):
            chip_left = strip_left + index * (chip_width + gap)
            chip_right = chip_left + chip_width
            active = index in selected_indices
            edge = accent_b if active else "#53657a"
            fill = "#17334a" if active else "#142236"
            draw.rounded_rectangle(
                (chip_left, strip_top, chip_right, strip_top + 78),
                radius=13,
                fill=fill,
                outline=edge,
                width=3 if active else 1,
            )
            index_text = f"INDEX {index}"
            index_box = draw.textbbox((0, 0), index_text, font=index_font)
            index_x = chip_left + (chip_width - (index_box[2] - index_box[0])) // 2
            draw.text((index_x, strip_top + 8), index_text, font=index_font, fill="#b6c4d6")
            value_text = str(item)
            value_box = draw.textbbox((0, 0), value_text, font=value_font)
            value_x = chip_left + (chip_width - (value_box[2] - value_box[0])) // 2
            draw.text((value_x, strip_top + 34), value_text, font=value_font, fill=ink)
    draw.rounded_rectangle(
        (left, top, right, bottom), radius=18,
        fill="#111827", outline=accent_a, width=3,
    )
    draw.rounded_rectangle((left, top, right, top + 42), radius=16, fill="#1f2937")
    for index, color in enumerate(("#fb7185", "#fbbf24", "#34d399")):
        x = left + 22 + index * 24
        draw.ellipse((x, top + 15, x + 11, top + 26), fill=color)
    draw.text((right - 134, top + 11), "PYTHON", font=_font(15, bold=True), fill=accent_b)

    code_font_path = "C:/Windows/Fonts/consola.ttf"
    try:
        code_font = ImageFont.truetype(code_font_path, size=18 if explanation else 20)
    except OSError:
        code_font = _font(18)
    number_font = _font(16)
    inner_top = top + 54
    row_height = min(68, max(52, (bottom - inner_top - 12) // max(1, len(lines))))
    number_x = left + 24
    code_x = left + 76
    max_code_width = right - code_x - 24
    for index, code in enumerate(lines):
        y = inner_top + index * row_height
        if index == len(lines) - 1:
            draw.rounded_rectangle(
                (left + 12, y - 3, right - 12, y + row_height - 1),
                radius=8, fill="#263449",
            )
            draw.rounded_rectangle(
                (left + 12, y - 3, left + 17, y + row_height - 1),
                radius=2, fill=accent_a,
            )
        draw.text((number_x, y + 5), f"{index + 1:02d}", font=number_font, fill="#94a3b8")
        color = accent_b if code.lstrip().startswith("#") else "#e5e7eb"
        wrapped = textwrap.wrap(
            code, width=max(20, int(max_code_width / max(1, code_font.getlength("0")))),
            subsequent_indent="    ", replace_whitespace=False, drop_whitespace=False,
        ) or [""]
        line_y = y + 4
        for part in wrapped[:2]:
            draw.text((code_x, line_y), part, font=code_font, fill=color)
            line_y += max(20, code_font.getbbox("Ag")[3] - code_font.getbbox("Ag")[1]) + 2

    if explanation:
        note_left = right + 22
        note_top = top
        note_right = canvas_right
        note_bottom = bottom
        draw.rounded_rectangle(
            (note_left, note_top, note_right, note_bottom),
            radius=18, fill=panel_fill, outline=accent_b, width=3,
        )
        label_font = _font(15, bold=True)
        note_font = _font(18)
        draw.text((note_left + 22, note_top + 18), "WHAT THIS STEP DOES", font=label_font, fill=accent_a)
        average_char_width = max(1, note_font.getlength("abcdefghijklmnopqrstuvwxyz") / 26)
        wrap_width = max(18, round((note_right - note_left - 44) / average_char_width))
        note_lines = textwrap.wrap(explanation, width=wrap_width)[:4]
        line_height = note_font.getbbox("Ag")[3] - note_font.getbbox("Ag")[1] + 6
        note_y = note_top + 52
        for part in note_lines:
            draw.text((note_left + 22, note_y), part, font=note_font, fill=ink)
            note_y += line_height


def _explain_code_line(line: str) -> str:
    value = line.strip()
    if re.match(r"(?:from\s+\w|import\s+\w)", value):
        return "Loads the library so the program can use its array tools."
    assignment = re.match(r"([A-Za-z_]\w*)\s*=\s*(.*)", value)
    if assignment:
        name, expression = assignment.groups()
        if expression.lstrip().startswith("["):
            try:
                statement = ast.parse(value).body[0]
                list_value = ast.literal_eval(statement.value)  # type: ignore[attr-defined]
                if isinstance(list_value, list):
                    count = len(list_value)
                    noun = "value" if count == 1 else "values"
                    return f"Creates {name} as an ordered list with {count} {noun}. Positions start at index zero."
            except (SyntaxError, ValueError, TypeError, AttributeError):
                pass
            return f"Creates the list and stores it in {name}. Each value gets an index, starting at zero."
        try:
            statement = ast.parse(value).body[0]
            expression_node = statement.value  # type: ignore[attr-defined]
            if isinstance(expression_node, ast.Subscript):
                source = ast.unparse(expression_node.value)
                index = ast.literal_eval(expression_node.slice)
                if isinstance(index, int) and index >= 0:
                    ordinal = ("first" if index == 0 else "second" if index == 1 else "third" if index == 2 else f"item {index + 1}")
                    return f"Reads index {index} from {source}: the {ordinal} item. Python starts counting at zero."
                return f"Reads the selected position from {source}; Python list positions start at zero."
        except (SyntaxError, ValueError, TypeError, AttributeError):
            pass
        if "array(" in expression or ".array(" in expression:
            return f"Builds an array from the values and saves it as {name}."
        if re.match(r"[A-Za-z_]\w*\s*[+-/*]", expression):
            return f"Combines the values on the right and saves the result in {name}."
        return f"Runs the expression on the right, then stores its result in {name}."
    if re.match(r"print\s*\(", value):
        if re.search(r"\[-?\d+\]", value):
            return "Reads the selected position from the array and displays that value."
        return "Displays the array or value so you can inspect the result."
    if re.match(r"(?:for|while)\s+", value):
        return "Repeats the indented work for each item or until the condition changes."
    if value.startswith("return "):
        return "Sends this value back to the code that called the function."
    if value.startswith("#"):
        return "A comment for the reader; Python does not execute this line."
    return "This statement is part of the current operation. Follow its highlighted values through the next step."


def _valid_python_lines(values: list[Any]) -> list[str]:
    """Keep only complete Python statements from AI/OCR code examples."""
    output: list[str] = []
    for raw in values:
        candidate = str(raw).split("|", 1)[0].strip()
        candidate = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", candidate)
        if not candidate or len(candidate) > 300:
            continue
        try:
            tree = ast.parse(candidate)
        except (SyntaxError, ValueError):
            if not re.match(r"^(?:for|if|while|def|class)\b.+:\s*$", candidate):
                continue
            try:
                tree = ast.parse(candidate + "\n    pass")
            except (SyntaxError, ValueError):
                continue
        if len(tree.body) != 1:
            continue
        if candidate not in output:
            output.append(candidate)
        if len(output) >= 8:
            break
    return output


_CODE_STATEMENT_START = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"from\s+[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s+import\s+|"
    r"import\s+[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|"
    r"(?:[A-Za-z_]\w*(?:\[[^\]]+\])?)(?:\s*,\s*[A-Za-z_]\w*)*\s*=\s*(?=[A-Za-z_(\[])|"
    r"(?:def|class|return|for|if|while)\s+|"
    r"(?:print|len|range|enumerate|sum|min|max)\s*\(|"
    r"(?:model|tokenizer|optimizer|dataset|history|np|numpy|array)\.[A-Za-z_]\w*\s*\("
    r")"
)
_CODE_SIGNAL = re.compile(
    r"\b(?:Input|Embedding|LSTM|Dense|Attention|Tokenizer|pad_sequences|"
    r"Model|model\.fit|model\.compile|model\.predict|return_sequences)\b"
)


def _code_lines_from_visual(spec: VisualSpecification, extra_text: str | None = None) -> list[str]:
    """Recover compact source statements from a prose-shaped code scene."""
    if spec.visual_type == VisualType.CODE_EXAMPLE:
        exact_lines = _valid_python_lines([element.content for element in spec.elements[:12]])
        if exact_lines:
            return exact_lines

    element_source = " ".join(
        element.content.strip()
        for element in spec.elements
        if element.content.strip()
    )
    candidates = [element_source, extra_text or ""]
    if not element_source.strip() and not (extra_text or "").strip():
        candidates.append(" ".join(part.strip() for part in (spec.title or "", spec.description) if part.strip()))

    def extract(source: str) -> list[str]:
        source = source.replace("\ufffd", "\n").replace("\u2022", "\n")
        matches = list(_CODE_STATEMENT_START.finditer(source))
        assignment_count = len(re.findall(
            r"(?<![A-Za-z0-9_])[A-Za-z_]\w*(?:\[[^\]]+\])?\s*=\s*(?=[A-Za-z_(\[])", source,
        ))
        signal_count = len(_CODE_SIGNAL.findall(source))
        call_count = len(re.findall(r"\b(?:print|len|range|enumerate|sum|min|max)\s*\(", source))
        if not matches or not (signal_count >= 2 or assignment_count >= 2 or (assignment_count >= 1 and call_count >= 1)):
            return []

        starts: list[int] = []
        depth = 0
        cursor = 0
        for match in matches:
            for char in source[cursor:match.start()]:
                if char in "([":
                    depth += 1
                elif char in ")]":
                    depth = max(0, depth - 1)
            if depth == 0 and (not starts or match.start() - starts[-1] > 12):
                starts.append(match.start())
            cursor = match.start()
        lines: list[str] = []
        for index, start in enumerate(starts[:8]):
            end = starts[index + 1] if index + 1 < len(starts) else len(source)
            line = source[start:end].strip(" \t,;.")
            line = re.split(r"\s+(?:Output|Output\s*[:：])\s*", line, maxsplit=1, flags=re.IGNORECASE)[0]
            line = re.sub(r"(?<=\))\s+Out\w*\b.*$", "", line, flags=re.IGNORECASE)
            line = re.sub(r"\s+#\s*Step\s+\d+\s*:[^#]*", "", line, flags=re.IGNORECASE)
            line = " ".join(line.split())
            if line and len(line) <= 300:
                lines.append(line)
        return lines

    extracted = [(candidate, extract(candidate)) for candidate in candidates if candidate.strip()]
    if not extracted:
        return []
    # Prefer the cleanest complete code sample. Narration often repeats code
    # and then appends printed output, so a longer OCR element sequence can be
    # more faithful than the narration string.
    _, best = max(extracted, key=lambda item: (len(item[1]), sum(len(line) for line in item[1])))
    return best


def _code_scene_title(title: str | None, lines: list[str]) -> str:
    value = (title or "").replace("\ufffd", " ").replace("\u2022", " ").strip()
    step_title = re.search(
        r"#\s*Step\s*\d+\s*:\s*(.*?)(?=\s+[A-Za-z_]\w*(?:\[[^\]]+\])?\s*=|$)",
        value,
        flags=re.IGNORECASE,
    )
    if step_title and step_title.group(1).strip():
        return textwrap.shorten(" ".join(step_title.group(1).split()), width=76, placeholder="…")
    if value:
        value = re.sub(r"^.*?#\s*Step\s*\d+\s*:\s*", "", value, flags=re.IGNORECASE)
        for line in lines:
            value = value.replace(line, " ")
        value = re.sub(r"\b(?:import|print|return|def|class)\b.*", " ", value, flags=re.IGNORECASE)
        value = " ".join(value.split()).strip(" +#:-")
        if value:
            return textwrap.shorten(value, width=76, placeholder="…")
    joined = " ".join(lines).lower()
    if "matrix" in joined or "np.array" in joined:
        return "Build and inspect a NumPy array"
    if "array" in joined or "numbers = [" in joined:
        return "Create and inspect a Python array"
    return "Code walkthrough"


def _resolve_palette(
    style_id: str | None,
    palette: dict[str, str] | None,
) -> tuple[str, str, str, str, str]:
    presets = {
        "scientific_light": ("#edf4fa", "#ffffff", "#18324a", "#2674c8", "#19a88a"),
        "illustrated_warm": ("#fff3e5", "#fffaf1", "#49352c", "#d7774d", "#498b76"),
        "historical_paper": ("#efe2c5", "#faf1dc", "#392d20", "#9c5a32", "#c08b38"),
        "technical_blue": ("#091726", "#10253a", "#eef6ff", "#00b7d8", "#63d471"),
        "map_ink": ("#f2eee2", "#fffdf6", "#343b35", "#328c8c", "#d08942"),
        "clean_educational": ("#f4f7fb", "#ffffff", "#17243a", "#536dfe", "#16a085"),
    }
    if palette is None:
        return presets.get(style_id or "clean_educational", presets["clean_educational"])
    required = ("background", "panel", "ink", "accent_a", "accent_b")
    if set(palette) != set(required) or any(
        not re.fullmatch(r"#[0-9a-fA-F]{6}", str(palette.get(key, "")))
        for key in required
    ):
        raise VisualEngineError("Scene palette failed color validation.")
    colors = {key: str(value).lower() for key, value in palette.items()}

    def luminance(color: str) -> float:
        values = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in values]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(first: str, second: str) -> float:
        light, dark = sorted((luminance(first), luminance(second)), reverse=True)
        return (light + 0.05) / (dark + 0.05)

    surfaces = (colors["background"], colors["panel"])
    if min(contrast(colors["ink"], surface) for surface in surfaces) < 4.5:
        options = ("#f4f7fb", "#17243a")
        colors["ink"] = max(
            options,
            key=lambda candidate: min(contrast(candidate, surface) for surface in surfaces),
        )
    if contrast(colors["accent_b"], colors["background"]) < 4.5:
        colors["accent_b"] = colors["ink"]
    return tuple(colors[key] for key in required)  # type: ignore[return-value]


def _scene_palette(style_id: str | None, scene_key: str) -> dict[str, str]:
    """Pick a legible, subject-friendly palette per scene instead of a fixed deck theme."""
    palettes = (
        ("#101b31", "#1a2a46", "#f2f6ff", "#53c8dc", "#f5b45f"),
        ("#24172e", "#382441", "#fff3ea", "#ff8291", "#6fddc4"),
        ("#092a31", "#12434a", "#edfff8", "#ffae69", "#72c9ff"),
        ("#20243c", "#303653", "#f5f4ff", "#a58cff", "#54d6b3"),
        ("#2d1d1b", "#49302b", "#fff2e4", "#e5a451", "#82c9aa"),
        ("#142c27", "#21443b", "#f4fff6", "#f3ca65", "#79c9f0"),
        ("#271b3c", "#3a2a55", "#f8f2ff", "#e28bc4", "#82d9ea"),
        ("#122631", "#1d3a46", "#f1fbff", "#6ad1b1", "#f39b76"),
    )
    digest = hashlib.sha256(f"{style_id or 'lesson'}:{scene_key}".encode()).digest()
    bg, panel, ink, accent_a, accent_b = palettes[digest[0] % len(palettes)]
    return {
        "background": bg,
        "panel": panel,
        "ink": ink,
        "accent_a": accent_a,
        "accent_b": accent_b,
    }


def _mix_hex(first: str, second: str, amount: float) -> str:
    a = [int(first[index:index + 2], 16) for index in (1, 3, 5)]
    b = [int(second[index:index + 2], 16) for index in (1, 3, 5)]
    return "#" + "".join(
        f"{round(x * (1 - amount) + y * amount):02x}" for x, y in zip(a, b)
    )


def _paint_liquid_backdrop(
    image: Image.Image,
    *,
    background: str,
    accent_a: str,
    accent_b: str,
    scene_seed: str,
) -> None:
    """Paint a restrained, layered color field that moves with the camera drift."""
    width, height = image.size
    digest = hashlib.sha256(scene_seed.encode()).digest()
    phase_a = digest[1] / 255 * math.tau
    phase_b = digest[2] / 255 * math.tau
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")

    def rgb(color: str) -> tuple[int, int, int]:
        return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))  # type: ignore[return-value]

    # Large overlapping, low-contrast forms create depth without competing with text.
    for idx, (cx, cy, radius, color, alpha) in enumerate((
        (width * (0.12 + 0.05 * math.sin(phase_a)), height * 0.16, width * 0.42, accent_a, 38),
        (width * (0.86 + 0.04 * math.cos(phase_b)), height * 0.80, width * 0.48, accent_b, 32),
        (width * 0.53, height * (0.50 + 0.04 * math.sin(phase_b)), width * 0.30, accent_a, 14),
    )):
        color_rgb = rgb(color)
        x_shift = (idx - 1) * width * 0.08
        draw.ellipse(
            (cx - radius + x_shift, cy - radius * 0.68,
             cx + radius + x_shift, cy + radius * 0.68),
            fill=(*color_rgb, alpha),
        )

    # Fine, flowing contour strokes suggest movement and give each scene a different visual signature.
    for strand in range(7):
        base_y = height * (0.20 + strand * 0.115)
        points = []
        for x in range(-20, width + 40, 28):
            nx = x / max(1, width)
            wave = math.sin(nx * math.tau * 1.15 + phase_a + strand * 0.48) * 25
            wave += math.sin(nx * math.tau * 0.55 + phase_b - strand * 0.31) * 16
            points.append((x, round(base_y + wave)))
        tint = accent_a if strand % 2 == 0 else accent_b
        draw.line(points, fill=(*rgb(tint), 24 if strand % 2 == 0 else 17), width=2)

    image.alpha_composite(overlay) if image.mode == "RGBA" else image.paste(
        Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    )


def _render_frame(
    spec: VisualSpecification,
    output: Path,
    width: int,
    height: int,
    *,
    visible_element_count: int | None = None,
    layout_element_count: int | None = None,
    show_explanation: bool = True,
    step_index: int = 0,
    step_count: int = 1,
    style_id: str | None = None,
    palette: dict[str, str] | None = None,
    scene_seed: str = "",
) -> None:
    background, panel_fill, ink, accent_a, accent_b = _resolve_palette(style_id, palette)
    image = Image.new("RGB", (width, height), background)
    _paint_liquid_backdrop(
        image,
        background=background,
        accent_a=accent_a,
        accent_b=accent_b,
        scene_seed=scene_seed or (style_id or "lesson"),
    )
    draw = ImageDraw.Draw(image)
    title_font = _font(max(28, width // 31), bold=True)
    body_font = _font(max(19, width // 54))
    small_font = _font(max(15, width // 72))
    margin = max(42, width // 18)

    # Each subject style gets its own marks on top of a changing liquid color field.
    if style_id == "technical_blue":
        draw.line((margin, 48, width - margin, 48), fill=accent_a, width=3)
    elif style_id == "illustrated_warm":
        draw.arc((width - 330, -110, width + 95, 225), 25, 205, fill=accent_b, width=3)
        draw.arc((-190, height - 240, 260, height + 170), 195, 345, fill=accent_a, width=3)
    elif style_id == "historical_paper":
        draw.line((margin, 48, width - margin, 48), fill=accent_b, width=2)
        for idx in range(8):
            x = margin + 18 + (idx * 137) % max(1, width - 2 * margin - 36)
            draw.ellipse((x, 57, x + 3, 60), fill=accent_a)
    elif style_id == "map_ink":
        for radius in range(130, 500, 78):
            draw.arc((width - radius, -radius // 3, width + radius, radius * 2), 35, 230, fill=accent_b, width=1)
    else:
        draw.line((margin, 48, margin + 96, 48), fill=accent_a, width=4)
        draw.line((margin + 106, 48, margin + 136, 48), fill=accent_b, width=2)

    title = (spec.title or "Lesson concept").strip()
    y = _draw_text_block(
        draw,
        title,
        (margin + 38, 76, width - margin - 38, 142),
        font=title_font,
        fill=ink,
        max_lines=2,
    )
    y = _draw_text_block(
        draw,
        spec.description,
        (margin + 40, max(150, y + 4), width - margin - 40, 260),
        font=small_font,
        fill=accent_b,
        max_lines=3,
    )

    elements = spec.elements[:8]
    if not elements:
        elements = []
    elif visible_element_count is not None:
        elements = elements[: max(0, min(len(elements), visible_element_count))]

    visual_type = spec.visual_type.value
    if visual_type == "code_example":
        _draw_code_panel(
            draw,
            elements,
            width=width,
            height=height,
            margin=margin,
            accent_a=accent_a,
            accent_b=accent_b,
            ink=ink,
            panel_fill=panel_fill,
            explanation=(spec.description or _explain_code_line(elements[-1].content)) if elements else None,
        )
        image.save(output, format="PNG", optimize=True)
        return

    if visual_type in {"bullet_list", "heading", "text"}:
        row_top = max(258, y + 24)
        row_gap = 14
        row_height = max(76, min(128, (height - row_top - 112 - row_gap * max(0, len(elements) - 1)) // max(1, len(elements))))
        left = margin + 40
        right = width - margin - 40
        for idx, element in enumerate(elements):
            card_top = row_top + idx * (row_height + row_gap)
            card_bottom = card_top + row_height
            accent = accent_a if idx % 2 == 0 else accent_b
            if style_id == "historical_paper":
                draw.rectangle((left, card_top, right, card_bottom), fill=panel_fill, outline=accent, width=2)
            else:
                draw.rounded_rectangle((left, card_top, right, card_bottom), radius=22,
                                       fill=panel_fill, outline=accent, width=2)
            center_y = card_top + row_height // 2
            radius = 11 if visual_type == "bullet_list" else 7
            draw.ellipse((left + 24, center_y - radius, left + 24 + radius * 2, center_y + radius), fill=accent)
            _draw_card_label(draw, element.content,
                             (left + 62, card_top + 8, right - 24, card_bottom - 8),
                             font=body_font if visual_type == "heading" or element.emphasis else small_font,
                             fill=ink, max_lines=3, align="left",
                             show_explanation=show_explanation)
            if idx < len(elements) - 1:
                next_y = card_bottom + row_gap // 2
                draw.ellipse((left + 34, next_y - 3, left + 40, next_y + 3), fill=accent_b)
        image.save(output, format="PNG", optimize=True)
        return

    if visual_type == "formula":
        formula = ("     " + chr(0x00B7) + "     ").join(_clean_visual_text(element.content) for element in elements[:4])
        formula_font = _font(max(28, width // 34), bold=True)
        _draw_text_block(
            draw,
            formula,
            (margin + 48, max(300, y + 45), width - margin - 48, height - 150),
            font=formula_font,
            fill=ink,
            line_gap=28,
            max_lines=4,
        )
        image.save(output, format="PNG", optimize=True)
        return

    if visual_type == "table":
        table_left, table_top = margin + 46, max(290, y + 34)
        table_right, table_bottom = width - margin - 46, height - 128
        columns_count = min(3, max(1, len(elements)))
        cell_width = (table_right - table_left) // columns_count
        if len(elements) == 1:
            cell_width = min(cell_width, round(width * 0.54))
            table_left = (width - cell_width) // 2
            table_right = table_left + cell_width
        cell_height = max(76, min(130, (table_bottom - table_top) // 2))
        for idx, element in enumerate(elements[:6]):
            row, col = divmod(idx, columns_count)
            left = table_left + col * cell_width
            cell_top = table_top + row * cell_height
            box = (left, cell_top, left + cell_width, cell_top + cell_height)
            draw.rectangle(box, fill=panel_fill, outline=accent_a if row == 0 else accent_b, width=2)
            _draw_text_block(
                draw,
                element.content,
                (left + 16, cell_top + 14, box[2] - 12, box[3] - 10),
                font=small_font,
                fill=ink,
                max_lines=3,
            )
        image.save(output, format="PNG", optimize=True)
        return

    # The timeline marker makes the reveal progression visible even when a
    # scene has just one visual idea. It is a visual cue, not model supplied
    # geometry or executable content.
    progress_left = margin + 40
    progress_right = width - margin - 40
    progress_y = height - 96
    draw.rounded_rectangle(
        (progress_left, progress_y, progress_right, progress_y + 5),
        radius=3,
        fill="#e4eaf2",
    )
    progress_end = progress_left + round(
        (progress_right - progress_left) * (step_index + 1) / max(1, step_count)
    )
    draw.rounded_rectangle(
        (progress_left, progress_y, progress_end, progress_y + 5),
        radius=3,
        fill=accent_a,
    )

    top = max(230, y + 18)
    bottom = height - 116
    gap = 18
    layout = (spec.layout or "centered").lower()
    layout_count = max(len(elements), min(8, layout_element_count or len(elements)))
    if layout in {"left_to_right", "timeline"}:
        columns = min(5, max(1, layout_count))
    elif layout == "radial":
        columns = 1
    elif spec.visual_type.value == "flowchart" and layout_count > 1:
        columns = min(3, layout_count)
    else:
        columns = 2 if layout_count > 3 or layout == "split" else 1
    rows = max(1, (layout_count + columns - 1) // columns)
    card_width = (width - 2 * (margin + 40) - gap * (columns - 1)) // columns
    card_height = (
        min(292, max(252, bottom - top - 34)) if layout == "timeline"
        else min(250, max(190, bottom - top - 34)) if layout == "left_to_right"
        else max(82, min(292, (bottom - top - gap * (rows - 1)) // rows))
    )
    if layout_count == 1 and layout not in {"radial", "timeline"}:
        card_width = min(card_width, round(width * 0.56))
        card_height = min(292, max(230, bottom - top - 34))
        top += max(0, (bottom - top - card_height) // 2)
    boxes: list[tuple[int, int, int, int]] = []
    if layout == "radial" and layout_count:
        center_x, center_y = width // 2, (top + bottom) // 2
        radial_width = min(250, width // 5)
        radial_height = min(110, max(90, (bottom - top) // 3))
        radial_x = max(0, width // 2 - margin - 40 - radial_width // 2)
        radial_y = max(0, (bottom - top - radial_height) // 2 + 20)
        boxes.append((center_x - radial_width // 2, center_y - radial_height // 2,
                      center_x + radial_width // 2, center_y + radial_height // 2))
        for idx in range(1, layout_count):
            angle = -math.pi / 2 + 2 * math.pi * (idx - 1) / max(1, layout_count - 1)
            cx = round(center_x + radial_x * math.cos(angle))
            cy = round(center_y + radial_y * math.sin(angle))
            boxes.append((cx - radial_width // 2, cy - radial_height // 2,
                          cx + radial_width // 2, cy + radial_height // 2))
    else:
        for idx in range(layout_count):
            row, col = divmod(idx, columns)
            center_last_comparison = (
                spec.visual_type.value == "comparison"
                and layout == "split"
                and layout_count % 2 == 1
                and row == rows - 1
                and col == 0
            )
            left = (
                (width - card_width) // 2
                if layout_count == 1 or center_last_comparison
                else margin + 40 + col * (card_width + gap)
            )
            card_top = top + row * (card_height + gap)
            boxes.append((left, card_top, left + card_width, card_top + card_height))

    if spec.visual_type.value == "comparison":
        mid_x = width // 2
        draw.line((mid_x, top - 14, mid_x, bottom + 6), fill=accent_b, width=3)

    timeline_points: list[tuple[int, int]] = []
    if (spec.visual_type.value == "timeline" or layout == "timeline") and boxes:
        timeline_points = [
            ((box[0] + box[2]) // 2, top + 40 + round(math.sin(idx * 0.85) * 18))
            for idx, box in enumerate(boxes)
        ]
        if len(timeline_points) > 1:
            draw.line(timeline_points, fill=panel_fill, width=7, joint="curve")
            if len(elements) > 1:
                draw.line(timeline_points[:len(elements)], fill=accent_b, width=7, joint="curve")

    visible_boxes = boxes[:len(elements)]
    if layout == "radial" and len(visible_boxes) > 1:
        origin = ((visible_boxes[0][0] + visible_boxes[0][2]) // 2,
                  (visible_boxes[0][1] + visible_boxes[0][3]) // 2)
        for target in visible_boxes[1:]:
            destination = ((target[0] + target[2]) // 2, (target[1] + target[3]) // 2)
            draw.line((*origin, *destination), fill=accent_a, width=4)
    if (
        spec.visual_type.value in {"diagram", "flowchart"}
        and layout not in {"timeline", "radial"}
        and len(visible_boxes) > 1
    ):
        for first, second in itertools.pairwise(visible_boxes):
            x1, y1 = (first[0] + first[2]) / 2, (first[1] + first[3]) / 2
            x2, y2 = (second[0] + second[2]) / 2, (second[1] + second[3]) / 2
            dx, dy = x2 - x1, y2 - y1
            if dx == 0 and dy == 0:
                continue
            scale1 = min(
                (first[2] - first[0]) / 2 / abs(dx) if dx else float("inf"),
                (first[3] - first[1]) / 2 / abs(dy) if dy else float("inf"),
            )
            scale2 = min(
                (second[2] - second[0]) / 2 / abs(dx) if dx else float("inf"),
                (second[3] - second[1]) / 2 / abs(dy) if dy else float("inf"),
            )
            start = (x1 + dx * scale1, y1 + dy * scale1)
            end = (x2 - dx * scale2, y2 - dy * scale2)
            draw.line((*start, *end), fill=accent_a, width=5)
            angle = math.atan2(end[1] - start[1], end[0] - start[0])
            wing = 8
            back_x = end[0] - 15 * math.cos(angle)
            back_y = end[1] - 15 * math.sin(angle)
            draw.polygon(
                [
                    end,
                    (back_x + wing * math.sin(angle), back_y - wing * math.cos(angle)),
                    (back_x - wing * math.sin(angle), back_y + wing * math.cos(angle)),
                ],
                fill=accent_a,
            )

    for idx, element in enumerate(elements):
        box = boxes[idx]
        left, card_top = box[0], box[1]
        accent = accent_a if idx % 2 == 0 else accent_b
        card_fill = panel_fill
        card_ink = ink
        content = element.content.strip()
        if spec.visual_type.value == "timeline" or layout == "timeline":
            center_x = (box[0] + box[2]) // 2
            node_y = box[1] + 24
            node_radius = 8 if style_id in {"illustrated_warm", "map_ink"} else 7
            if style_id == "historical_paper":
                draw.rectangle(box, fill=panel_fill, outline=accent, width=3)
            elif style_id == "map_ink":
                draw.ellipse(box, fill=panel_fill, outline=accent, width=3)
            else:
                draw.rounded_rectangle(box, radius=28 if style_id == "illustrated_warm" else 18,
                                       fill=panel_fill, outline=accent, width=3)
            draw.ellipse((center_x - node_radius, node_y - node_radius,
                          center_x + node_radius, node_y + node_radius), fill=accent)
            _draw_card_label(
                draw,
                content,
                (left + 14, node_y + 22, box[2] - 14, box[3] - 12),
                font=body_font,
                fill=card_ink,
                max_lines=4,
                show_explanation=show_explanation,
            )
            continue
        flow_heading = content.split("|", 1)[0].strip()
        flowchart_diamond = (
            spec.visual_type.value == "flowchart"
            and layout_count > 1
            and len(flow_heading) <= 13
            and len(content) <= 42
        )
        if flowchart_diamond:
            center_x = (box[0] + box[2]) // 2
            center_y = (box[1] + box[3]) // 2
            draw.polygon(
                [(center_x, box[1]), (box[2], center_y), (center_x, box[3]), (box[0], center_y)],
                fill=card_fill,
                outline=accent,
            )
        elif spec.visual_type.value == "flowchart" and layout_count > 1:
            draw.rounded_rectangle(box, radius=24, fill=card_fill, outline=accent, width=3)
        elif layout == "radial":
            draw.ellipse(box, fill=card_fill, outline=accent, width=3)
        elif spec.visual_type.value == "comparison":
            draw.rounded_rectangle(box, radius=24, fill=card_fill, outline=accent, width=3)
        else:
            if style_id == "historical_paper":
                draw.rectangle(box, fill=card_fill, outline=accent, width=2)
                draw.line((left + 12, card_top + 8, left + 12, box[3] - 8), fill=accent, width=3)
            elif style_id == "technical_blue":
                draw.rounded_rectangle(box, radius=8, fill=background, outline=accent, width=2)
            elif style_id == "map_ink":
                draw.ellipse(box, fill=card_fill, outline=accent, width=2)
            elif style_id == "illustrated_warm":
                draw.rounded_rectangle(box, radius=32, fill=card_fill, outline=accent, width=2)
            else:
                draw.rounded_rectangle(box, radius=18, fill=card_fill, outline=accent, width=2)
                draw.rounded_rectangle((left, card_top, left + 8, card_top + card_height), radius=4, fill=accent)
        text_box = (left + 24, card_top + 18, box[2] - 20, box[3] - 13)
        if len(elements) == 1:
            _draw_card_label(
                draw,
                content,
                text_box,
                font=body_font if element.emphasis else small_font,
                fill=card_ink,
                max_lines=3,
                show_explanation=show_explanation,
            )
        else:
            _draw_card_label(
                draw,
                content,
                text_box,
                font=body_font if element.emphasis else small_font,
                fill=card_ink,
                max_lines=3,
                show_explanation=show_explanation,
            )

    draw.text(
        (margin + 38, height - 72),
        "ARCOVA  " + chr(0x2022) + "  LEARN THE IDEA",
        font=small_font,
        fill=accent_b,
    )
    image.save(output, format="PNG", optimize=True)


def _probe_video(path: Path, timeout_seconds: int) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise VisualEngineError("ffprobe is required to validate rendered visuals.")
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height,codec_name",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VisualEngineError("Could not inspect the rendered visual video.") from exc
    if result.returncode != 0:
        raise VisualEngineError("ffprobe rejected the rendered visual video.")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise VisualEngineError("ffprobe returned invalid visual metadata.") from exc
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video or int(video.get("width") or 0) <= 0 or int(video.get("height") or 0) <= 0:
        raise VisualEngineError("Rendered asset has no valid video stream.")
    duration = float((data.get("format") or {}).get("duration") or 0)
    if duration <= 0 or path.stat().st_size <= 0:
        raise VisualEngineError("Rendered visual is empty or has no duration.")
    return {"width": int(video["width"]), "height": int(video["height"]), "duration_ms": round(duration * 1000)}


def render_scene_visual(
    *,
    lesson_key: str,
    scene_id: str,
    visual_spec: VisualSpecification | dict[str, Any],
    visual_timeline: list[dict[str, Any]] | None = None,
    style_id: str | None = None,
    palette: dict[str, str] | None = None,
    duration_ms: int,
    asset_key: str | None = None,
    narration_text: str | None = None,
) -> VisualRenderResult:
    """Render a validated visual specification using a trusted Pillow/FFmpeg renderer."""
    if not lesson_key or not scene_id or any(part in {".", ".."} for part in (lesson_key, scene_id)):
        raise VisualEngineError("Lesson and scene identifiers are invalid.")
    if duration_ms < 100 or duration_ms > 600_000:
        raise VisualEngineError("Visual duration must be between 100 ms and 10 minutes.")
    try:
        spec = (
            visual_spec
            if isinstance(visual_spec, VisualSpecification)
            else VisualSpecification.model_validate(visual_spec)
        )
    except (ValidationError, TypeError) as exc:
        raise VisualEngineError("Visual specification failed schema validation.") from exc

    code_lines = _code_lines_from_visual(spec, narration_text)
    if code_lines:
        style_id = style_id or "technical_blue"
        code_title = _code_scene_title(spec.title, code_lines)
        spec = VisualSpecification(
            visual_type=VisualType.CODE_EXAMPLE,
            title=code_title,
            description="Follow each statement to see how the model is built.",
            elements=[
                VisualElement(
                    element_type=VisualType.TEXT,
                    content=line,
                    position=VisualPosition.CENTER,
                    emphasis=index == len(code_lines) - 1,
                )
                for index, line in enumerate(code_lines)
            ],
            layout="code_walkthrough",
        )
        if visual_timeline is None:
            timeline: list[dict[str, Any]] = []
            for end in range(2, len(code_lines) + 1, 2):
                visible_lines = code_lines[:end]
                timeline.append({
                    "narration_span": " ".join(visible_lines),
                    "title": code_title,
                    "focus": _explain_code_line(visible_lines[-1]),
                    "visual_type": VisualType.CODE_EXAMPLE.value,
                    "layout": "code_walkthrough",
                    "elements": visible_lines,
                    "action": "reveal",
                    "transition": "crossfade",
                })
            if len(code_lines) % 2:
                visible_lines = code_lines
                timeline.append({
                    "narration_span": " ".join(visible_lines[-1:]),
                    "title": code_title,
                    "focus": _explain_code_line(visible_lines[-1]),
                    "visual_type": VisualType.CODE_EXAMPLE.value,
                    "layout": "code_walkthrough",
                    "elements": visible_lines,
                    "action": "highlight",
                    "transition": "crossfade",
                })
            visual_timeline = timeline

    # The timeline is data only. Each beat is converted to the renderer's
    # existing allowlisted schema before it can affect a frame.
    _resolve_palette(style_id, palette)
    beats: list[tuple[VisualSpecification, int, str, str]] = []
    for item in (visual_timeline or [])[:6]:
        if not isinstance(item, dict):
            continue
        try:
            visual_type = VisualType(item.get("visual_type", "diagram"))
            layout = str(item.get("layout", "left_to_right"))
            raw_elements = item.get("elements", [])
            if visual_type == VisualType.CODE_EXAMPLE:
                statements = _valid_python_lines(raw_elements[:8]) if isinstance(raw_elements, list) else []
                if not statements:
                    statements = code_lines[:5]
                if not statements:
                    continue
                elements = [
                    VisualElement(
                        element_type=VisualType.TEXT,
                        content=statement,
                        position=VisualPosition.CENTER,
                        emphasis=index == len(statements) - 1,
                    )
                    for index, statement in enumerate(statements)
                ]
            else:
                elements = [
                    VisualElement(
                        element_type="text",
                        content=str(content)[:180],
                        position="center" if index == 0 else "bottom",
                        emphasis=index == 0,
                    )
                    for index, content in enumerate(raw_elements[:5])
                    if str(content).strip()
                ] if isinstance(raw_elements, list) else []
            if not elements:
                elements = spec.elements[:5]
            focus = (
                str(item.get("focus") or _explain_code_line(elements[-1].content))
                if visual_type == VisualType.CODE_EXAMPLE
                else (
                    str(item.get("focus") or "")
                    if "focus" in item
                    else spec.description
                )
            )
            beat_spec = VisualSpecification(
                visual_type=visual_type,
                title=(
                    _code_scene_title(str(item.get("title") or spec.title), [e.content for e in elements])
                    if visual_type == VisualType.CODE_EXAMPLE
                    else str(item.get("title") or spec.title)
                )[:120],
                description=focus[:240],
                elements=elements,
                layout=layout,
            )
            span = str(item.get("narration_span", ""))
            action = str(item.get("action", "reveal"))
            transition = str(item.get("transition", "crossfade"))
            if transition not in {"cut", "crossfade", "slide", "transform"}:
                transition = "crossfade"
            beats.append((beat_spec, max(1, len(span.split())), action, transition))
        except (ValidationError, TypeError, ValueError):
            continue
    if not beats:
        source_elements = spec.elements or [VisualElement(
            element_type="text", content=spec.description or spec.title,
            position="center", emphasis=True,
        )]
        # Deterministic, distinct views preserve the old call contract while
        # making legacy plans progress through concept, relation, and recap.
        labels = ("The key idea", "How the parts connect", "Remember this")
        layouts = ("centered", "left_to_right", "split")
        types = (VisualType.CALLOUT, VisualType.DIAGRAM, VisualType.COMPARISON)
        for index in range(3):
            selected = source_elements[index::3] or source_elements[index:index + 1] or source_elements
            beats.append((VisualSpecification(
                visual_type=types[index],
                title=labels[index] if index else spec.title,
                description=spec.description,
                elements=selected[:4],
                layout=layouts[index],
            ), max(1, len(" ".join(e.content for e in selected).split())),
                ("reveal", "draw_path", "highlight")[index], "crossfade"))

    if any(beat.visual_type == VisualType.CODE_EXAMPLE for beat, *_ in beats):
        style_id = style_id or "technical_blue"

    # A director may provide an explicit palette. Otherwise derive a stable
    # scene palette so a lesson does not inherit one repeated white template.
    if palette is None:
        palette = _scene_palette(style_id, f"{lesson_key}/{scene_id}")

    width = int(getattr(settings, "VISUAL_RENDER_WIDTH", 1280))
    height = int(getattr(settings, "VISUAL_RENDER_HEIGHT", 720))
    fps = int(settings.ASSEMBLY_VIDEO_FPS)
    timeout = int(getattr(settings, "VISUAL_RENDER_TIMEOUT_SECONDS", 120))
    engine = str(getattr(settings, "VISUAL_ENGINE", "pillow_ffmpeg")).strip().lower()
    if engine not in {"pillow_ffmpeg", "pillow-ffmpeg"}:
        raise VisualEngineError(
            f"VISUAL_ENGINE '{engine}' is unavailable; configure pillow_ffmpeg."
        )
    output_key = asset_key or f"video/{lesson_key}/{scene_id}.mp4"
    output_path = safe_media_path(output_key)
    if output_path is None:
        raise VisualEngineError("Visual asset key is not a safe media path.")

    spec_data = spec.model_dump(mode="json")
    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "spec": spec_data,
                "timeline": [
                    {
                        "spec": beat.model_dump(mode="json"),
                        "action": action,
                        "transition": transition,
                        "weight": weight,
                    }
                    for beat, weight, action, transition in beats
                ],
                "style_id": style_id,
                "palette": palette,
                "duration_ms": duration_ms,
                "width": width,
                "height": height,
                "fps": fps,
                "renderer": engine,
                "renderer_version": "storyboard-2d-v32-stable-drift-fuller-code-canvas",
                "narration_text": narration_text,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    sidecar = output_path.with_suffix(".visual.json")
    if output_path.is_file() and sidecar.is_file():
        try:
            metadata = json.loads(sidecar.read_text(encoding="utf-8"))
            if metadata.get("fingerprint") == fingerprint:
                probe = _probe_video(output_path, timeout)
                if abs(probe["duration_ms"] - duration_ms) > max(250, round(1000 / fps) * 2):
                    raise VisualEngineError("Cached visual duration differs from its target.")
                return VisualRenderResult(
                    scene_id=scene_id,
                    asset_key=output_key,
                    width=probe["width"],
                    height=probe["height"],
                    duration_ms=probe["duration_ms"],
                    renderer="pillow-ffmpeg-storyboard-fluid-v2",
                    checksum_sha256=hashlib.sha256(output_path.read_bytes()).hexdigest(),
                    cached=True,
                )
        except (OSError, ValueError, VisualEngineError):
            pass

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise VisualEngineError("ffmpeg is required to render scene visuals.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    reveal_counts = [1 for _ in beats]
    reveal_budget = max(0, 6 - len(beats))
    for beat_index, (beat_spec, *_rest) in enumerate(beats):
        if reveal_budget <= 0:
            break
        if len(beat_spec.elements) != 2:
            reveal_counts[beat_index] = 2
            reveal_budget -= 1
    # Keep the input frame list and FFmpeg filter graph the same length. A
    # one-beat code example may need only one frame; padding this to three
    # created missing-input references and an FFmpeg graph error.
    frame_count = max(1, min(6, sum(reveal_counts)))
    frame_paths = [
        output_path.with_name(f".{scene_id}.frame_{index:02d}.png")
        for index in range(frame_count)
    ]
    temp_path = output_path.with_name(f".{scene_id}.render.tmp.mp4")
    try:
        weights = [item[1] for item in beats]
        total_weight = max(1, sum(weights))
        beat_durations = [duration_ms * value / total_weight for value in weights]
        # Render two reveal states for each beat, giving each concept a
        # visible entrance and a held explanatory view.
        frame_specs: list[tuple[VisualSpecification, int, int, int, int, str]] = []
        for beat_index, ((beat_spec, _weight, _action, transition), _beat_ms) in enumerate(zip(beats, beat_durations)):
            count = reveal_counts[beat_index]
            for reveal_index in range(count):
                visible_count = len(beat_spec.elements)
                if (
                    beat_spec.visual_type == VisualType.CODE_EXAMPLE
                    and reveal_index < count - 1
                ):
                    visible_count = max(1, (len(beat_spec.elements) + 1) // 2)
                frame_specs.append((
                    beat_spec,
                    visible_count,
                    beat_index,
                    len(beats),
                    reveal_index,
                    "crossfade" if reveal_index else transition,
                ))
        for index, (frame_path, frame_data) in enumerate(zip(frame_paths, frame_specs)):
            beat_spec, visible, beat_index, beat_total, _reveal_index, _transition = frame_data
            _render_frame(
                beat_spec,
                frame_path,
                width,
                height,
                visible_element_count=visible,
                layout_element_count=len(beat_spec.elements),
                show_explanation=_reveal_index == reveal_counts[beat_index] - 1,
                step_index=beat_index,
                step_count=beat_total,
                style_id=style_id,
                palette=palette,
                scene_seed=f"{lesson_key}/{scene_id}/{beat_index}/{_reveal_index}",
            )
        frame_durations = [
            beat_durations[frame_data[2]] / reveal_counts[frame_data[2]] / 1000
            for frame_data in frame_specs
        ]
        transition_seconds = 0.28 if len(frame_paths) > 1 else 0.0
        input_durations = list(frame_durations)
        if transition_seconds:
            # Xfades overlap adjacent states. Extend the final hold by the
            # overlap total so the rendered visual still matches the narration.
            input_durations[-1] += transition_seconds * (len(frame_paths) - 1)
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        for frame_path, frame_seconds in zip(frame_paths, input_durations):
            command.extend([
                "-loop", "1", "-framerate", str(fps),
                "-t", f"{frame_seconds:.6f}",
                "-i", str(frame_path),
            ])
        filters = [
            f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS,fps={fps},format=yuv420p[frame{index}]"
            for index in range(len(frame_paths))
        ]
        if len(frame_paths) == 1:
            filters.append("[frame0]null[sequence]")
        else:
            previous = "frame0"
            elapsed_seconds = input_durations[0]
            for index in range(1, len(frame_paths)):
                output_label = f"xfade{index}"
                offset_seconds = elapsed_seconds - transition_seconds
                filters.append(
                    f"[{previous}][frame{index}]xfade=transition=fade:"
                    f"duration={transition_seconds:.3f}:offset={offset_seconds:.6f}[{output_label}]"
                )
                previous = output_label
                elapsed_seconds += input_durations[index] - transition_seconds
            filters.append(f"[{previous}]null[sequence]")
        filters.append(
            f"[sequence]zoompan=z='1+0.003*on/{max(1, round(duration_ms * fps / 1000))}':"
            f"x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={fps},format=yuv420p[outv]"
        )
        filter_graph = ";".join(filters)
        command.extend([
            "-filter_complex", filter_graph,
            "-map", "[outv]",
            "-t", f"{duration_ms / 1000:.3f}",
            "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(temp_path),
        ])
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode != 0 or not temp_path.is_file():
            details = (result.stderr or result.stdout or "").strip().splitlines()
            reason = details[-1][:240] if details else "unknown FFmpeg error"
            raise VisualEngineError(
                f"FFmpeg failed to encode the scene visual: {reason}"
            )
        probe = _probe_video(temp_path, timeout)
        if abs(probe["duration_ms"] - duration_ms) > max(250, round(1000 / fps) * 2):
            raise VisualEngineError("Rendered visual duration differs from its target.")
        temp_path.replace(output_path)
        checksum = hashlib.sha256(output_path.read_bytes()).hexdigest()
        sidecar.write_text(
            json.dumps({"fingerprint": fingerprint, "checksum_sha256": checksum}, separators=(",", ":")),
            encoding="utf-8",
        )
        return VisualRenderResult(
            scene_id=scene_id,
            asset_key=output_key,
            width=probe["width"],
            height=probe["height"],
            duration_ms=probe["duration_ms"],
                renderer="pillow-ffmpeg-storyboard-fluid-v2",
            checksum_sha256=checksum,
            cached=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise VisualEngineError("Scene visual rendering timed out.") from exc
    finally:
        for frame_path in frame_paths:
            frame_path.unlink(missing_ok=True)
        temp_path.unlink(missing_ok=True)


def fallback_visual_spec(narration_text: str) -> dict[str, Any]:
    """Build a safe readable visual when deterministic planning has no visual metadata."""
    cleaned = " ".join((narration_text or "").split())
    if not cleaned:
        raise VisualEngineError("Cannot create a fallback visual without narration.")
    cleaned = " ".join(clean_section_content(cleaned).split())
    title = textwrap.shorten(cleaned, width=90, placeholder=chr(0x2026))
    sentences = split_visual_beats(cleaned)
    if len(sentences) < 2:
        words = cleaned.split()
        if len(words) > 12:
            midpoint = len(words) // 2
            sentences = [" ".join(words[:midpoint]), " ".join(words[midpoint:])]
    beats = sentences[:4] or [cleaned]
    return {
        "visual_type": "callout",
        "title": title,
        "description": "Follow the idea step by step.",
        "elements": [
            {
                "element_type": "text",
                "content": beat[:700],
                "position": "center" if index == 0 else "bottom",
                "emphasis": index == 0,
            }
            for index, beat in enumerate(beats)
        ],
        "layout": "centered",
    }


def split_visual_beats(text: str) -> list[str]:
    """Split narration into short, source-faithful beats for fallback visuals."""
    parts = [
        " ".join(part.split())
        for part in re.split(r"(?<=[.!?])\s+|\s*[;:]\s*", text)
        if part.strip()
    ]
    if len(parts) > 1:
        return parts
    words = text.split()
    return [" ".join(words[index:index + 12]) for index in range(0, len(words), 12)]
