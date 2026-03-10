"""
Ingestion Agent
===============
Stage 1: Reads the paper (PDF or raw text) and produces a structured
PaperAnalysis object containing metadata, sections, thesis, and methodology.

AI Backend: OpenRouter primary, local heuristic fallback.
"""

import re
import json
import logging
from typing import Optional

from app.models.schemas import (
    PaperAnalysis,
    PaperMetadata,
    PaperSection,
)
from app.config import OPENROUTER_API_KEY
from app.utils.pdf_reader import extract_text_from_pdf

logger = logging.getLogger(__name__)


ANALYSIS_PROMPT = """You are an expert academic paper analyst. Analyze the following research paper text and return a JSON object with this exact structure:

{{
  "metadata": {{
    "title": "...",
    "authors": ["Author 1", "Author 2"],
    "abstract": "...",
    "keywords": ["keyword1", "keyword2"],
    "institution": "..."
  }},
  "sections": [
    {{
      "section_id": "sec_1",
      "title": "Introduction",
      "content": "Full text of this section...",
      "level": 1,
      "order": 1
    }}
  ],
  "thesis_statement": "One-sentence thesis of the paper",
  "methodology_summary": "2-3 sentence summary of the methodology"
}}

RULES:
- Extract ALL sections including Introduction, Related Work, Methodology, Results, Discussion, Conclusion
- Include subsections with level=2
- Preserve the full content of each section
- The thesis_statement should capture the paper's central argument
- The methodology_summary should explain the experimental approach

PAPER TEXT:
{paper_text}

Return ONLY valid JSON, no markdown fences."""


# ──────────────────────────────────────────────────────
#  OPENROUTER-POWERED ANALYSIS
# ──────────────────────────────────────────────────────
async def analyze_with_openrouter(text: str) -> PaperAnalysis:
    """Use OpenRouter to analyze the paper."""
    from app.utils.openrouter_client import openrouter_generate

    prompt = ANALYSIS_PROMPT.format(paper_text=text[:120000])
    response_text = await openrouter_generate(
        prompt=prompt,
        system_prompt="You are an expert academic paper analyst. Return only valid JSON.",
        temperature=0.2,
        max_tokens=16384,
    )
    if response_text.startswith("```"):
        response_text = re.sub(r"```(?:json)?\s*", "", response_text)
        response_text = response_text.rstrip("`").strip()

    data = json.loads(response_text)

    meta = PaperMetadata(**data.get("metadata", {}))
    sections = [PaperSection(**s) for s in data.get("sections", [])]

    return PaperAnalysis(
        metadata=meta,
        sections=sections,
        raw_text=text,
        thesis_statement=data.get("thesis_statement", ""),
        methodology_summary=data.get("methodology_summary", ""),
    )


# ──────────────────────────────────────────────────────
#  LOCAL HEURISTIC PARSER (fallback when no API key)
# ──────────────────────────────────────────────────────
SECTION_PATTERNS = [
    # Roman numeral sections: "I. INTRODUCTION", "II. RELATED WORKS"
    r"^(I{1,3}V?|VI{0,3}|IX|X{0,3})\.\s+(.+)$",
    # Numbered sections: "1. Introduction", "2.1 Subsection"
    r"^(\d+(?:\.\d+)?)\.\s+(.+)$",
    # Lettered subsections: "A. Dataset Construction"
    r"^([A-Z])\.\s+(.+)$",
]


def _parse_sections_heuristic(text: str) -> list[PaperSection]:
    """Split text into sections using regex pattern matching."""
    lines = text.split("\n")
    sections = []
    current_title = "Preamble"
    current_content = []
    current_level = 1
    order = 0

    for line in lines:
        matched = False
        stripped = line.strip()

        # Try Roman numeral pattern (level 1)
        m = re.match(r"^(I{1,3}V?|VI{0,3}|IX|X{0,3})\.\s+(.+)$", stripped)
        if m and len(stripped) < 80:
            if current_content:
                sections.append(PaperSection(
                    section_id=f"sec_{order}",
                    title=current_title,
                    content="\n".join(current_content).strip(),
                    level=current_level,
                    order=order,
                ))
            order += 1
            current_title = m.group(2).strip()
            current_content = []
            current_level = 1
            matched = True

        # Try lettered subsection (level 2): "A. Dataset Construction"
        if not matched:
            m2 = re.match(r"^([A-Z])\.\s+(.+)$", stripped)
            if m2 and len(stripped) < 80:
                if current_content:
                    sections.append(PaperSection(
                        section_id=f"sec_{order}",
                        title=current_title,
                        content="\n".join(current_content).strip(),
                        level=current_level,
                        order=order,
                    ))
                order += 1
                current_title = m2.group(2).strip()
                current_content = []
                current_level = 2
                matched = True

        if not matched:
            current_content.append(line)

    # Last section
    if current_content:
        sections.append(PaperSection(
            section_id=f"sec_{order}",
            title=current_title,
            content="\n".join(current_content).strip(),
            level=current_level,
            order=order,
        ))

    return sections


def _extract_metadata_heuristic(text: str) -> PaperMetadata:
    """Extract title, authors, abstract via regex heuristics."""
    lines = text.strip().split("\n")

    # Title: usually the first non-empty line(s) before author names
    title = ""
    for line in lines[:10]:
        stripped = line.strip()
        if stripped and len(stripped) > 10:
            title = stripped
            break

    # Abstract
    abstract = ""
    abs_match = re.search(
        r"Abstract[—–\-:.]?\s*(.*?)(?=\n(?:Index Terms|Keywords|I\.\s|1\.\s))",
        text, re.DOTALL | re.IGNORECASE
    )
    if abs_match:
        abstract = abs_match.group(1).strip()

    # Keywords
    keywords = []
    kw_match = re.search(r"(?:Index Terms|Keywords)[—–\-:.]?\s*(.+?)(?=\n\n|\nI\.)", text, re.IGNORECASE)
    if kw_match:
        keywords = [k.strip() for k in kw_match.group(1).split(",")]

    return PaperMetadata(
        title=title,
        abstract=abstract,
        keywords=keywords,
    )


def analyze_locally(text: str) -> PaperAnalysis:
    """Analyze paper using local heuristic (no API required)."""
    metadata = _extract_metadata_heuristic(text)
    sections = _parse_sections_heuristic(text)

    # Simple thesis extraction: first sentence of abstract
    thesis = ""
    if metadata.abstract:
        sentences = metadata.abstract.split(".")
        if len(sentences) >= 2:
            thesis = sentences[0].strip() + ". " + sentences[1].strip() + "."

    # Methodology: look for methodology section
    methodology = ""
    for sec in sections:
        if "method" in sec.title.lower():
            # First 3 sentences
            sents = sec.content.split(".")[:3]
            methodology = ". ".join(s.strip() for s in sents if s.strip()) + "."
            break

    return PaperAnalysis(
        metadata=metadata,
        sections=sections,
        raw_text=text,
        thesis_statement=thesis,
        methodology_summary=methodology,
    )


# ──────────────────────────────────────────────────────
#  PUBLIC API
# ──────────────────────────────────────────────────────
async def ingest_paper(
    pdf_path: Optional[str] = None,
    paper_text: Optional[str] = None,
    max_pages: int = 50,
) -> PaperAnalysis:
    """
    Main entry point for the Ingestion Agent.
    Reads PDF or raw text → produces PaperAnalysis.
    """
    # Step 1: Get raw text
    if pdf_path:
        logger.info(f"Extracting text from PDF: {pdf_path}")
        result = extract_text_from_pdf(pdf_path, max_pages)
        text = result["text"]
    elif paper_text:
        text = paper_text
    else:
        raise ValueError("Either pdf_path or paper_text must be provided")

    if not text.strip():
        raise ValueError("No text could be extracted from the input")

    logger.info(f"Extracted {len(text)} characters of text")

    # Step 2: Analyze with AI (OpenRouter → local)
    if OPENROUTER_API_KEY:
        logger.info("Using OpenRouter (primary) for paper analysis...")
        try:
            return await analyze_with_openrouter(text)
        except Exception as e:
            logger.warning(f"OpenRouter analysis failed: {e}")

    logger.info("Using local heuristic analysis...")
    return analyze_locally(text)
