from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Iterable

try:
    import markdown as markdown_lib
except ImportError:  # pragma: no cover - optional dependency
    markdown_lib = None


HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
BULLET_PAIR_RE = re.compile(r"^-\s+([^:]+):\s*(.*)$")


@dataclass(slots=True)
class MarkdownSection:
    level: int
    title: str
    body: str


def normalize_heading(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def split_sections(text: str) -> list[MarkdownSection]:
    sections: list[MarkdownSection] = []
    current_title = ""
    current_level = 0
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer, current_title, current_level
        if current_title:
            body = "\n".join(buffer).strip()
            sections.append(MarkdownSection(level=current_level, title=current_title, body=body))
        buffer = []

    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match:
            flush()
            current_level = len(match.group(1))
            current_title = match.group(2).strip()
            continue
        buffer.append(line)

    flush()
    return sections


def section_map(text: str) -> dict[str, MarkdownSection]:
    return {normalize_heading(section.title): section for section in split_sections(text)}


def find_section(text: str, title: str) -> MarkdownSection | None:
    return section_map(text).get(normalize_heading(title))


def extract_bullet_pairs(text: str) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for line in text.splitlines():
        match = BULLET_PAIR_RE.match(line.strip())
        if match:
            pairs[normalize_heading(match.group(1))] = match.group(2).strip()
    return pairs


def extract_list_items(body: str) -> list[str]:
    items: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            items.append(stripped[2:].strip())
        else:
            numbered = re.match(r"^\d+\.\s+(.*)$", stripped)
            if numbered:
                items.append(numbered.group(1).strip())
    return items


def first_heading(text: str, fallback: str = "Untitled") -> str:
    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match:
            return match.group(2).strip()
    return fallback


def non_heading_lines(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if HEADING_RE.match(stripped):
            continue
        lines.append(stripped)
    return lines


def strip_markdown(text: str) -> str:
    lines = []
    for line in non_heading_lines(text):
        cleaned = re.sub(r"[*_`>#-]", "", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def excerpt(text: str, limit: int = 180) -> str:
    plain = re.sub(r"\s+", " ", strip_markdown(text))
    if len(plain) <= limit:
        return plain
    return plain[: limit - 1].rstrip() + "…"


def extract_lines_from_section(text: str, title: str) -> list[str]:
    section = find_section(text, title)
    if not section:
        return []
    return extract_list_items(section.body)


def extract_scalar(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    if match:
        return match.group(1).strip()
    return None


def markdown_to_html(text: str) -> str:
    if markdown_lib is not None:
        return markdown_lib.markdown(
            text,
            extensions=["extra", "sane_lists", "tables", "fenced_code", "nl2br"],
        )
    return _basic_markdown_to_html(text)


def _basic_markdown_to_html(text: str) -> str:
    lines = text.splitlines()
    output: list[str] = []
    in_list = False
    in_code = False
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            output.append(f"<p>{html.escape(' '.join(paragraph))}</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            output.append("</ul>")
            in_list = False

    for raw_line in lines:
        line = raw_line.rstrip("\n")
        stripped = line.strip()

        if stripped.startswith("```"):
            flush_paragraph()
            close_list()
            if in_code:
                output.append("</code></pre>")
                in_code = False
            else:
                output.append("<pre><code>")
                in_code = True
            continue

        if in_code:
            output.append(html.escape(line))
            continue

        if not stripped:
            flush_paragraph()
            close_list()
            continue

        heading = HEADING_RE.match(stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = min(len(heading.group(1)), 6)
            output.append(f"<h{level}>{html.escape(heading.group(2).strip())}</h{level}>")
            continue

        if stripped.startswith("- "):
            flush_paragraph()
            if not in_list:
                output.append("<ul>")
                in_list = True
            output.append(f"<li>{html.escape(stripped[2:].strip())}</li>")
            continue

        numbered = re.match(r"^\d+\.\s+(.*)$", stripped)
        if numbered:
            flush_paragraph()
            if not in_list:
                output.append("<ul>")
                in_list = True
            output.append(f"<li>{html.escape(numbered.group(1).strip())}</li>")
            continue

        paragraph.append(stripped)

    flush_paragraph()
    close_list()
    if in_code:
        output.append("</code></pre>")
    return "\n".join(output)


def title_case_slug(slug: str) -> str:
    return slug.replace("_", " ").title()


def unique_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        cleaned = value.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(cleaned)
    return output
