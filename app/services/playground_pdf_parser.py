"""Playground PDF parsing helpers for staged integration."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz


@dataclass
class ParsedPaper:
    title: str = ""
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    full_text: str = ""
    sections: dict[str, str] = field(default_factory=dict)
    page_count: int = 0
    metadata: dict = field(default_factory=dict)


def parse_pdf(file_path: str | Path) -> ParsedPaper:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    doc = fitz.open(str(path))
    result = ParsedPaper(page_count=len(doc))

    meta = doc.metadata or {}
    result.title = meta.get("title", "") or ""
    result.metadata = {
        "author": meta.get("author", ""),
        "subject": meta.get("subject", ""),
        "creator": meta.get("creator", ""),
        "producer": meta.get("producer", ""),
    }
    if meta.get("author"):
        result.authors = [a.strip() for a in meta["author"].split(",") if a.strip()]

    pages_text: list[str] = []
    for page in doc:
        text = page.get_text("text")
        if text:
            pages_text.append(text)
    doc.close()

    full_text = "\n\n".join(pages_text)
    result.full_text = full_text

    abstract_match = re.search(
        r"(?:^|\\n)\\s*(?:Abstract|ABSTRACT)\\s*[:\\.\\-]?\\s*\\n?(.*?)(?=\\n\\s*(?:\\d+\\.?\\s+)?(?:Introduction|INTRODUCTION|Keywords|KEYWORDS|1\\s)|\\Z)",
        full_text,
        re.DOTALL | re.IGNORECASE,
    )
    if abstract_match:
        result.abstract = abstract_match.group(1).strip()[:3000]

    result.sections = _extract_sections(full_text)

    if not result.title:
        first_lines = full_text.strip().split("\n")
        for line in first_lines[:5]:
            line = line.strip()
            if len(line) > 10 and not line[0].isdigit():
                result.title = line[:300]
                break

    return result


def _extract_sections(text: str) -> dict[str, str]:
    section_pattern = re.compile(r"^(\\d+\\.?\\s+[A-Z][^\\n]{3,80})$", re.MULTILINE)
    matches = list(section_pattern.finditer(text))

    if len(matches) < 2:
        section_pattern = re.compile(
            r"^((?:Abstract|Introduction|Background|Related Work|Methodology|Methods?|"
            r"Experiments?|Results?|Discussion|Conclusion|Conclusions|References|"
            r"Appendix|Acknowledgments?|Limitations?|Future Work|Evaluation)[^\\n]*)$",
            re.MULTILINE | re.IGNORECASE,
        )
        matches = list(section_pattern.finditer(text))

    if len(matches) < 2:
        return {"Full Text": text}

    sections: dict[str, str] = {}
    pre_text = text[: matches[0].start()].strip()
    if pre_text:
        sections["Preamble"] = pre_text

    for i, match in enumerate(matches):
        section_name = match.group(1).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        section_text = text[start:end].strip()
        if section_text:
            sections[section_name] = section_text

    return sections


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    texts = []
    for page in doc:
        text = page.get_text("text")
        if text:
            texts.append(text)
    doc.close()
    return "\n\n".join(texts)
