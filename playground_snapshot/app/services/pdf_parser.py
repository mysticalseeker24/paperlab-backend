"""
PDF parsing service.

Extracts structured text from uploaded PDFs using PyMuPDF.
Handles:
- Full-text extraction with page tracking
- Section detection (heading hierarchy)
- Table of contents extraction
- Metadata extraction (title, authors, etc.)
"""

from __future__ import annotations

import re
import logging
from pathlib import Path
from dataclasses import dataclass, field

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


@dataclass
class ParsedPaper:
    """Result of parsing a PDF."""
    title: str = ""
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    full_text: str = ""
    sections: dict[str, str] = field(default_factory=dict)  # section_name -> text
    page_count: int = 0
    metadata: dict = field(default_factory=dict)


def parse_pdf(file_path: str | Path) -> ParsedPaper:
    """
    Parse a PDF file and extract structured content.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    doc = fitz.open(str(path))
    result = ParsedPaper(page_count=len(doc))

    # Extract metadata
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

    # Extract text page by page
    pages_text: list[str] = []
    for page in doc:
        text = page.get_text("text")
        if text:
            pages_text.append(text)

    doc.close()

    full_text = "\n\n".join(pages_text)
    result.full_text = full_text

    # Try to extract abstract
    abstract_match = re.search(
        r"(?:^|\n)\s*(?:Abstract|ABSTRACT)\s*[:\.\-]?\s*\n?(.*?)(?=\n\s*(?:\d+\.?\s+)?(?:Introduction|INTRODUCTION|Keywords|KEYWORDS|1\s)|\Z)",
        full_text,
        re.DOTALL | re.IGNORECASE,
    )
    if abstract_match:
        result.abstract = abstract_match.group(1).strip()[:3000]

    # Try to detect sections
    result.sections = _extract_sections(full_text)

    # If title is empty, try to get from first line
    if not result.title:
        first_lines = full_text.strip().split("\n")
        for line in first_lines[:5]:
            line = line.strip()
            if len(line) > 10 and not line[0].isdigit():
                result.title = line[:300]
                break

    return result


def _extract_sections(text: str) -> dict[str, str]:
    """
    Extract named sections from paper text.
    Uses heading patterns commonly found in academic papers.
    """
    # Pattern for numbered sections: "1. Introduction", "2 Methods"
    section_pattern = re.compile(
        r"^(\d+\.?\s+[A-Z][^\n]{3,80})$",
        re.MULTILINE,
    )

    matches = list(section_pattern.finditer(text))

    if len(matches) < 2:
        # Try unnumbered sections
        section_pattern = re.compile(
            r"^((?:Abstract|Introduction|Background|Related Work|Methodology|Methods?|"
            r"Experiments?|Results?|Discussion|Conclusion|Conclusions|References|"
            r"Appendix|Acknowledgments?|Limitations?|Future Work|Evaluation)[^\n]*)$",
            re.MULTILINE | re.IGNORECASE,
        )
        matches = list(section_pattern.finditer(text))

    if len(matches) < 2:
        return {"Full Text": text}

    sections: dict[str, str] = {}

    # Text before first section
    pre_text = text[:matches[0].start()].strip()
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
    """Extract plain text from PDF bytes (for in-memory processing)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    texts = []
    for page in doc:
        text = page.get_text("text")
        if text:
            texts.append(text)
    doc.close()
    return "\n\n".join(texts)
