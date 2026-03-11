"""
Text chunking service for papers.

Splits text into semantically meaningful chunks:
- Respects section boundaries
- Overlap for context continuity
- Token-aware sizing
"""

from __future__ import annotations

import re
import logging

import tiktoken

logger = logging.getLogger(__name__)

_encoder: tiktoken.Encoding | None = None


def _get_encoder() -> tiktoken.Encoding:
    global _encoder
    if _encoder is None:
        _encoder = tiktoken.get_encoding("cl100k_base")
    return _encoder


def count_tokens(text: str) -> int:
    """Count tokens in text using cl100k_base encoding."""
    return len(_get_encoder().encode(text))


# Common section headers in academic papers
SECTION_PATTERNS = [
    r"^#{1,3}\s+",                           # Markdown headers
    r"^\d+\.?\s+[A-Z]",                      # "1. Introduction", "2 Methods"
    r"^(?:Abstract|Introduction|Background|Related Work|Methods?|Methodology|"
    r"Experiments?|Results?|Discussion|Conclusion|References|Appendix|"
    r"Acknowledgments?|Limitations?|Future Work)\b",
]

_section_re = re.compile("|".join(SECTION_PATTERNS), re.MULTILINE | re.IGNORECASE)


def _detect_section(text: str) -> str | None:
    """Try to extract a section name from the beginning of a text block."""
    first_line = text.strip().split("\n")[0] if text.strip() else ""
    if _section_re.match(first_line):
        cleaned = re.sub(r"^[#\d.\s]+", "", first_line).strip()
        return cleaned[:100] if cleaned else None
    return None


def chunk_text(
    text: str,
    *,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    respect_sections: bool = True,
) -> list[dict]:
    """
    Split text into chunks.

    Returns list of dicts:
        [{"content": str, "section": str|None, "token_count": int, "chunk_index": int}]
    """
    if not text or not text.strip():
        return []

    encoder = _get_encoder()

    # Step 1: Split into paragraphs
    paragraphs = re.split(r"\n{2,}", text.strip())
    paragraphs = [p.strip() for p in paragraphs if p.strip()]

    if not paragraphs:
        return []

    chunks: list[dict] = []
    current_text = ""
    current_section: str | None = None
    current_tokens = 0
    chunk_index = 0

    for para in paragraphs:
        # Check if this paragraph starts a new section
        detected = _detect_section(para) if respect_sections else None
        para_tokens = len(encoder.encode(para))

        # If this paragraph alone exceeds max_tokens, split it by sentences
        if para_tokens > max_tokens:
            # Flush current buffer first
            if current_text.strip():
                chunks.append({
                    "content": current_text.strip(),
                    "section": current_section,
                    "token_count": current_tokens,
                    "chunk_index": chunk_index,
                })
                chunk_index += 1
                current_text = ""
                current_tokens = 0

            if detected:
                current_section = detected

            # Split long paragraph by sentences
            sentences = re.split(r"(?<=[.!?])\s+", para)
            for sentence in sentences:
                sent_tokens = len(encoder.encode(sentence))
                if current_tokens + sent_tokens > max_tokens and current_text.strip():
                    chunks.append({
                        "content": current_text.strip(),
                        "section": current_section,
                        "token_count": current_tokens,
                        "chunk_index": chunk_index,
                    })
                    chunk_index += 1
                    # Overlap: keep tail of previous chunk
                    if overlap_tokens > 0:
                        tail_tokens = encoder.encode(current_text.strip())
                        overlap_text = encoder.decode(tail_tokens[-overlap_tokens:])
                        current_text = overlap_text + " " + sentence
                        current_tokens = len(encoder.encode(current_text))
                    else:
                        current_text = sentence
                        current_tokens = sent_tokens
                else:
                    current_text = (current_text + " " + sentence).strip()
                    current_tokens += sent_tokens
            continue

        # Section boundary: flush current buffer
        if detected and current_text.strip() and respect_sections:
            chunks.append({
                "content": current_text.strip(),
                "section": current_section,
                "token_count": current_tokens,
                "chunk_index": chunk_index,
            })
            chunk_index += 1
            current_section = detected
            current_text = para
            current_tokens = para_tokens
            continue

        if detected:
            current_section = detected

        # Check if adding this paragraph would exceed limit
        if current_tokens + para_tokens > max_tokens and current_text.strip():
            chunks.append({
                "content": current_text.strip(),
                "section": current_section,
                "token_count": current_tokens,
                "chunk_index": chunk_index,
            })
            chunk_index += 1
            # Overlap
            if overlap_tokens > 0:
                tail_tokens = encoder.encode(current_text.strip())
                overlap_text = encoder.decode(tail_tokens[-overlap_tokens:])
                current_text = overlap_text + "\n\n" + para
                current_tokens = len(encoder.encode(current_text))
            else:
                current_text = para
                current_tokens = para_tokens
        else:
            current_text = (current_text + "\n\n" + para).strip()
            current_tokens = len(encoder.encode(current_text))

    # Flush remaining buffer
    if current_text.strip():
        chunks.append({
            "content": current_text.strip(),
            "section": current_section,
            "token_count": current_tokens,
            "chunk_index": chunk_index,
        })

    return chunks


def chunk_paper_sections(sections: dict[str, str], **kwargs) -> list[dict]:
    """
    Chunk a paper that's already split into named sections.

    Args:
        sections: {"Introduction": "text...", "Methods": "text...", ...}
    """
    all_chunks: list[dict] = []
    global_index = 0

    for section_name, section_text in sections.items():
        chunks = chunk_text(section_text, respect_sections=False, **kwargs)
        for chunk in chunks:
            chunk["section"] = section_name
            chunk["chunk_index"] = global_index
            global_index += 1
            all_chunks.append(chunk)

    return all_chunks
