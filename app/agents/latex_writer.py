"""
LaTeX Writer Agent
==================
Stage 4: Writes professional LaTeX documents from the paper analysis,
inserting generated figures at the right locations.

Supports IEEE and ACM templates.
"""

import re
import logging
from pathlib import Path
from typing import Optional

from app.models.schemas import (
    PaperAnalysis,
    MappingResult,
    GeneratedDiagram,
    GeneratedLatex,
    LatexTemplate,
)
from app.config import OPENROUTER_API_KEY, TEMPLATE_DIR

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────
#  LATEX UTILITIES
# ──────────────────────────────────────────────────────
def _escape_latex(text: str) -> str:
    """Escape special LaTeX characters."""
    chars = {
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    for char, replacement in chars.items():
        text = text.replace(char, replacement)
    return text


def _clean_for_latex(text: str) -> str:
    """Clean text for LaTeX: escape chars but preserve structure."""
    # Don't escape already-LaTeX content
    if "\\begin{" in text or "\\section" in text:
        return text
    return _escape_latex(text)


def _section_level_cmd(level: int) -> str:
    """Return LaTeX section command for a heading level."""
    if level <= 1:
        return "section"
    elif level == 2:
        return "subsection"
    else:
        return "subsubsection"


# ──────────────────────────────────────────────────────
#  FIGURE INSERTION
# ──────────────────────────────────────────────────────
def _make_figure_block(diagram: GeneratedDiagram) -> str:
    """Generate a LaTeX figure environment for a diagram."""
    img_file = diagram.image_filename or diagram.drawio_filename.replace(".drawio", ".png")
    caption = _escape_latex(diagram.caption)
    label = diagram.figure_label

    return f"""
\\begin{{figure}}[htbp]
    \\centering
    \\includegraphics[width=0.9\\columnwidth]{{figures/{img_file}}}
    \\caption{{{caption}}}
    \\label{{{label}}}
\\end{{figure}}
"""


# ──────────────────────────────────────────────────────
#  BIBLIOGRAPHY GENERATION
# ──────────────────────────────────────────────────────
def _extract_references(text: str) -> str:
    """Extract references from paper text and format as BibTeX."""
    # Find references section
    ref_match = re.search(r"REFERENCES\s*\n(.*)", text, re.DOTALL | re.IGNORECASE)
    if not ref_match:
        return ""

    ref_text = ref_match.group(1)

    # Parse individual references [1], [2], etc.
    refs = re.findall(r"\[(\d+)\]\s*(.+?)(?=\[\d+\]|$)", ref_text, re.DOTALL)

    bib_entries = []
    for num, content in refs:
        content = content.strip().replace("\n", " ")

        # Try to extract author, title, venue, year
        # Pattern: "F. Last, ... , "Title," in Venue, Year, pp. X-Y."
        author_match = re.match(r'(.+?),\s*["\u201c](.+?)["\u201d],?\s*(?:in\s+)?(.+?)(?:,\s*(\d{4}))?', content)

        if author_match:
            author = author_match.group(1).strip()
            title = author_match.group(2).strip()
            venue = author_match.group(3).strip() if author_match.group(3) else ""
            year = author_match.group(4) or "2024"

            # Create a cite key
            first_author = re.sub(r"[^a-zA-Z]", "", author.split(",")[0].split()[-1] if author else "unknown")
            cite_key = f"{first_author.lower()}{year}ref{num}"

            bib_entries.append(f"""@inproceedings{{{cite_key},
  author    = {{{author}}},
  title     = {{{title}}},
  booktitle = {{{venue}}},
  year      = {{{year}}},
}}""")
        else:
            bib_entries.append(f"""@misc{{ref{num},
  note = {{{_escape_latex(content[:200])}}},
}}""")

    return "\n\n".join(bib_entries)


# ──────────────────────────────────────────────────────
#  AI-POWERED LATEX WRITING
# ──────────────────────────────────────────────────────
LATEX_PROMPT = """You are an expert academic LaTeX writer. Convert the following paper content into professional LaTeX.

PAPER TITLE: {title}
AUTHORS: {authors}
TEMPLATE: {template} conference format

SECTIONS TO WRITE:
{sections}

FIGURES TO INSERT (insert each at the end of its target section):
{figures}

RULES:
1. Use proper LaTeX formatting throughout
2. Use \\section{{}}, \\subsection{{}}, \\subsubsection{{}} appropriately
3. Insert \\begin{{figure}}[htbp]...\\end{{figure}} blocks at the correct locations
4. Use \\cite{{}} for any references mentioned in the text
5. Format mathematical expressions with $ or \\begin{{equation}}
6. Use \\textbf{{}}, \\textit{{}}, \\emph{{}} for emphasis
7. Format lists with \\begin{{itemize}} or \\begin{{enumerate}}
8. Do NOT include the preamble — only the document body content
9. Start from \\begin{{document}} content, not the preamble

Return ONLY the LaTeX body content."""


async def write_with_openrouter(
    analysis: PaperAnalysis,
    diagrams: list[GeneratedDiagram],
    template: LatexTemplate,
) -> str:
    """Use OpenRouter to write professional LaTeX."""
    from app.utils.openrouter_client import openrouter_generate

    sections_text = "\n\n".join(
        f"{'#' * s.level} {s.title}\n{s.content}"
        for s in analysis.sections
    )

    figures_text = "\n".join(
        f"- {d.figure_label}: \"{d.caption}\" → insert after section {d.target_section}"
        for d in diagrams
    )

    prompt = LATEX_PROMPT.format(
        title=analysis.metadata.title,
        authors=", ".join(analysis.metadata.authors) or "Authors",
        template=template.value.upper(),
        sections=sections_text[:50000],
        figures=figures_text,
    )

    return await openrouter_generate(
        prompt=prompt,
        system_prompt="You are an expert LaTeX writer for academic papers. Output ONLY the LaTeX body content.",
        temperature=0.2,
    )


# ──────────────────────────────────────────────────────
#  LOCAL LATEX WRITER
# ──────────────────────────────────────────────────────
def write_locally(
    analysis: PaperAnalysis,
    diagrams: list[GeneratedDiagram],
    template: LatexTemplate,
) -> GeneratedLatex:
    """Write LaTeX using local template engine (no API needed)."""

    # Build diagram lookup: section_id → list of diagrams
    section_diagrams: dict[str, list[GeneratedDiagram]] = {}
    for d in diagrams:
        section_diagrams.setdefault(d.target_section, []).append(d)

    # ── PREAMBLE ──
    if template == LatexTemplate.ACM:
        preamble = _acm_preamble(analysis)
    else:
        preamble = _ieee_preamble(analysis)

    # ── BODY ──
    body_parts = []

    # Title & Abstract
    body_parts.append("\\begin{document}\n")
    body_parts.append("\\maketitle\n")

    if analysis.metadata.abstract:
        body_parts.append("\\begin{abstract}")
        body_parts.append(_clean_for_latex(analysis.metadata.abstract))
        body_parts.append("\\end{abstract}\n")

    if analysis.metadata.keywords:
        body_parts.append("\\begin{IEEEkeywords}")
        body_parts.append(", ".join(_escape_latex(k) for k in analysis.metadata.keywords))
        body_parts.append("\\end{IEEEkeywords}\n")

    # Sections
    for sec in analysis.sections:
        cmd = _section_level_cmd(sec.level)
        title = _escape_latex(sec.title)
        body_parts.append(f"\\{cmd}{{{title}}}")

        # Process content: clean and format
        content = sec.content.strip()
        if content:
            # Convert bullet points
            if re.search(r"^\s*[•\-–]\s+", content, re.MULTILINE):
                lines = content.split("\n")
                in_list = False
                for line in lines:
                    stripped = line.strip()
                    if re.match(r"^[•\-–]\s+", stripped):
                        if not in_list:
                            body_parts.append("\\begin{itemize}")
                            in_list = True
                        item_text = re.sub(r"^[•\-–]\s+", "", stripped)
                        body_parts.append(f"  \\item {_clean_for_latex(item_text)}")
                    else:
                        if in_list:
                            body_parts.append("\\end{itemize}")
                            in_list = False
                        if stripped:
                            body_parts.append(_clean_for_latex(stripped))
                if in_list:
                    body_parts.append("\\end{itemize}")
            else:
                body_parts.append(_clean_for_latex(content))

        # Insert diagrams for this section
        if sec.section_id in section_diagrams:
            for diag in section_diagrams[sec.section_id]:
                body_parts.append(_make_figure_block(diag))

    # Bibliography
    body_parts.append("\n\\bibliographystyle{IEEEtran}")
    body_parts.append("\\bibliography{references}")
    body_parts.append("\n\\end{document}")

    main_tex = preamble + "\n" + "\n".join(body_parts)

    # Generate references.bib
    bib_content = _extract_references(analysis.raw_text)

    return GeneratedLatex(
        main_tex=main_tex,
        references_bib=bib_content,
        preamble=preamble,
    )


def _ieee_preamble(analysis: PaperAnalysis) -> str:
    """Generate IEEE conference preamble."""
    title = _escape_latex(analysis.metadata.title)
    authors = analysis.metadata.authors

    author_block = ""
    if authors:
        author_entries = []
        for a in authors:
            author_entries.append(f"\\IEEEauthorblockN{{{_escape_latex(a)}}}")
        if analysis.metadata.institution:
            author_entries.append(
                f"\\IEEEauthorblockA{{{_escape_latex(analysis.metadata.institution)}}}"
            )
        author_block = "\n".join(author_entries)
    else:
        author_block = "\\IEEEauthorblockN{Authors}"

    return f"""\\documentclass[conference]{{IEEEtran}}
\\usepackage[utf8]{{inputenc}}
\\usepackage{{graphicx}}
\\usepackage{{amsmath}}
\\usepackage{{amssymb}}
\\usepackage{{hyperref}}
\\usepackage{{booktabs}}
\\usepackage{{xcolor}}
\\usepackage{{float}}
\\usepackage{{subcaption}}
\\usepackage{{algorithm}}
\\usepackage{{algpseudocode}}

\\title{{{title}}}

\\author{{
{author_block}
}}
"""


def _acm_preamble(analysis: PaperAnalysis) -> str:
    """Generate ACM conference preamble."""
    title = _escape_latex(analysis.metadata.title)

    author_cmds = ""
    for a in analysis.metadata.authors:
        author_cmds += f"\\author{{{_escape_latex(a)}}}\n"
        if analysis.metadata.institution:
            author_cmds += f"\\affiliation{{\\institution{{{_escape_latex(analysis.metadata.institution)}}}}}\n"

    return f"""\\documentclass[sigconf]{{acmart}}
\\usepackage{{graphicx}}
\\usepackage{{booktabs}}
\\usepackage{{xcolor}}

\\title{{{title}}}
{author_cmds}
"""


# ──────────────────────────────────────────────────────
#  PUBLIC API
# ──────────────────────────────────────────────────────
async def write_latex(
    analysis: PaperAnalysis,
    diagrams: list[GeneratedDiagram],
    template: LatexTemplate = LatexTemplate.IEEE,
    output_dir: Optional[str] = None,
) -> GeneratedLatex:
    """
    Main entry point for the LaTeX Writer Agent.
    Produces main.tex and references.bib.
    """
    out = Path(output_dir) if output_dir else Path("output")
    out.mkdir(parents=True, exist_ok=True)

    # Try AI-powered writing first (OpenRouter → local)
    if OPENROUTER_API_KEY:
        logger.info("Using OpenRouter (primary) for LaTeX writing...")
        try:
            body = await write_with_openrouter(analysis, diagrams, template)
            local_result = write_locally(analysis, diagrams, template)
            local_result.main_tex = local_result.preamble + "\n" + body

            # Save files
            (out / "main.tex").write_text(local_result.main_tex, encoding="utf-8")
            if local_result.references_bib:
                (out / "references.bib").write_text(local_result.references_bib, encoding="utf-8")

            logger.info(f"  ✓ main.tex written ({len(local_result.main_tex)} chars)")
            logger.info(f"  ✓ references.bib written ({len(local_result.references_bib)} chars)")
            return local_result
        except Exception as e:
            logger.warning(f"OpenRouter LaTeX writing failed: {e}")

    logger.info("Using local template engine for LaTeX...")
    result = write_locally(analysis, diagrams, template)

    # Save files
    (out / "main.tex").write_text(result.main_tex, encoding="utf-8")
    if result.references_bib:
        (out / "references.bib").write_text(result.references_bib, encoding="utf-8")

    logger.info(f"  ✓ main.tex written ({len(result.main_tex)} chars)")
    logger.info(f"  ✓ references.bib written ({len(result.references_bib)} chars)")

    return result
