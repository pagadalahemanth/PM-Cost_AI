"""Pure Markdown section and paragraph chunking rules."""

import re

_HEADING = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$")
_SENTENCE_BOUNDARY = re.compile(r"[.!?][\"')\]]*\s+")


def split_markdown_by_headings(
    content_markdown: str,
    max_chars: int = 900,
) -> list[tuple[str, str]]:
    """Split Markdown at level-two/three headings and paragraph boundaries."""
    if max_chars < 1:
        raise ValueError("max_chars must be a positive integer.")
    if not content_markdown.strip():
        return []

    sections: list[tuple[str, str]] = []
    current_heading = "Introduction"
    current_lines: list[str] = []
    for line in content_markdown.splitlines():
        heading = _HEADING.match(line)
        if heading is None:
            current_lines.append(line)
            continue
        _append_section(sections, current_heading, current_lines, max_chars)
        current_heading = heading.group(2).strip()
        current_lines = []
    _append_section(sections, current_heading, current_lines, max_chars)
    return sections


def _append_section(
    sections: list[tuple[str, str]],
    heading: str,
    lines: list[str],
    max_chars: int,
) -> None:
    content = "\n".join(lines).strip()
    if not content:
        return

    paragraphs = [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", content)
        if paragraph.strip()
    ]
    chunk_parts: list[str] = []
    chunk_length = 0
    for paragraph in paragraphs:
        for fragment in _split_long_paragraph(paragraph, max_chars):
            separator_length = 2 if chunk_parts else 0
            if chunk_parts and chunk_length + separator_length + len(fragment) > max_chars:
                sections.append((heading, "\n\n".join(chunk_parts)))
                chunk_parts = []
                chunk_length = 0
                separator_length = 0
            chunk_parts.append(fragment)
            chunk_length += separator_length + len(fragment)
    if chunk_parts:
        sections.append((heading, "\n\n".join(chunk_parts)))


def _split_long_paragraph(paragraph: str, max_chars: int) -> list[str]:
    fragments: list[str] = []
    remaining = paragraph
    while len(remaining) > max_chars:
        window = remaining[: max_chars + 1]
        sentence_ends = [
            match.end()
            for match in _SENTENCE_BOUNDARY.finditer(window)
            if match.end() <= max_chars
        ]
        if sentence_ends:
            split_at = sentence_ends[-1]
        else:
            split_at = remaining.rfind(" ", 1, max_chars + 1)
            if split_at < 1:
                split_at = max_chars
        fragment = remaining[:split_at].strip()
        if not fragment:
            split_at = max_chars
            fragment = remaining[:split_at].strip()
        fragments.append(fragment)
        remaining = remaining[split_at:].strip()
    if remaining:
        fragments.append(remaining)
    return fragments
