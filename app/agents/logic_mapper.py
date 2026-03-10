"""
Logic Mapper Agent
==================
Stage 2: Analyzes the structured paper and identifies exactly WHERE
diagrams are needed, WHAT TYPE of diagram, and WHAT entities/relationships
each diagram should contain.

AI Backend: OpenRouter primary, local heuristic fallback.
"""

import re
import json
import logging
from typing import Optional

from app.models.schemas import (
    PaperAnalysis,
    MappingResult,
    DiagramPlan,
    DiagramEntity,
    DiagramRelationship,
    DiagramType,
)
from app.config import OPENROUTER_API_KEY

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────
#  AI PROMPTS
# ──────────────────────────────────────────────────────
MAPPING_PROMPT = """You are an expert academic diagram planner. Given a parsed research paper, your job is to identify exactly where professional diagrams are needed to explain the concepts.

PAPER METADATA:
Title: {title}
Thesis: {thesis}
Methodology: {methodology}

SECTIONS:
{sections_text}

TASK: Analyze each section and identify where diagrams would strengthen the paper. Return a JSON object:

{{
  "diagrams": [
    {{
      "diagram_id": "fig_architecture",
      "title": "System Architecture Overview",
      "diagram_type": "architecture",
      "target_section": "sec_X",
      "caption": "Professional caption for the figure...",
      "entities": [
        {{
          "entity_id": "e1",
          "label": "Component Name",
          "entity_type": "component",
          "description": "What this component does",
          "group": "Subsystem Group Name or null"
        }}
      ],
      "relationships": [
        {{
          "source_id": "e1",
          "target_id": "e2",
          "label": "Data flow description",
          "protocol": "HTTPS/JSON/etc."
        }}
      ],
      "context_text": "The 1-2 sentences from the paper that justify this diagram"
    }}
  ],
  "reasoning": "Explain why each diagram was chosen and what section it clarifies"
}}

RULES:
1. diagram_type must be one of: architecture, flowchart, sequence, data_flow, block_diagram, comparison, pipeline
2. entity_type must be one of: component, database, api, actor, hardware, cloud
3. Each diagram must have at least 3 entities and 2 relationships
4. Every entity_id referenced in relationships must exist in the entities list
5. Generate 3-8 diagrams depending on paper complexity
6. Always include an "architecture" or "pipeline" diagram for the methodology section
7. If tables compare things, create a "comparison" diagram
8. If there's a step-by-step process, create a "flowchart" or "pipeline" diagram

Return ONLY valid JSON, no markdown fences."""


# ──────────────────────────────────────────────────────
#  OPENROUTER-POWERED MAPPING
# ──────────────────────────────────────────────────────
async def map_with_openrouter(analysis: PaperAnalysis) -> MappingResult:
    """Use OpenRouter to identify diagram opportunities."""
    from app.utils.openrouter_client import openrouter_generate

    sections_text = "\n\n".join(
        f"[{s.section_id}] {s.title} (level {s.level}):\n{s.content[:2000]}"
        for s in analysis.sections
    )

    prompt = MAPPING_PROMPT.format(
        title=analysis.metadata.title,
        thesis=analysis.thesis_statement,
        methodology=analysis.methodology_summary,
        sections_text=sections_text[:100000],
    )

    response_text = await openrouter_generate(
        prompt=prompt,
        system_prompt="You are an expert at analyzing research papers and planning technical diagrams. Return only valid JSON.",
        temperature=0.3,
        max_tokens=16384,
    )

    if response_text.startswith("```"):
        response_text = re.sub(r"```(?:json)?\s*", "", response_text)
        response_text = response_text.rstrip("`").strip()

    data = json.loads(response_text)

    diagrams = []
    for d in data.get("diagrams", []):
        entities = [DiagramEntity(**e) for e in d.get("entities", [])]
        relationships = [DiagramRelationship(**r) for r in d.get("relationships", [])]
        diagrams.append(DiagramPlan(
            diagram_id=d["diagram_id"],
            title=d["title"],
            diagram_type=d.get("diagram_type", "architecture"),
            target_section=d.get("target_section", ""),
            caption=d.get("caption", ""),
            entities=entities,
            relationships=relationships,
            context_text=d.get("context_text", ""),
        ))

    return MappingResult(
        diagrams=diagrams,
        reasoning=data.get("reasoning", ""),
    )


# ──────────────────────────────────────────────────────
#  LOCAL HEURISTIC MAPPER (no API key required)
# ──────────────────────────────────────────────────────
def _detect_diagram_opportunities(analysis: PaperAnalysis) -> list[DiagramPlan]:
    """
    Heuristic: scan sections for keywords that indicate diagram needs.
    Picks the single best diagram type per qualifying section and caps total count.
    """
    MAX_DIAGRAMS = 10
    diagrams = []
    fig_counter = 0

    # Keyword groups with priority weights
    DIAGRAM_PROFILES = [
        (DiagramType.ARCHITECTURE, "arch", "System Architecture", [
            "architecture", "system design", "framework", "proposed system",
            "proposed method", "model overview", "module",
        ]),
        (DiagramType.PIPELINE, "pipe", "Processing Pipeline", [
            "pipeline", "workflow", "end-to-end", "stage 1", "stage 2",
            "step 1", "step 2", "procedure",
        ]),
        (DiagramType.FLOWCHART, "flow", "Process Flow", [
            "algorithm", "process flow", "decision", "if then",
            "preprocessing", "training procedure",
        ]),
        (DiagramType.DATA_FLOW, "data", "Data Flow", [
            "data flow", "data processing", "feature extraction",
            "embedding", "tokenization", "encoding",
        ]),
        (DiagramType.COMPARISON, "compare", "Comparison", [
            "comparison", "versus", "compared to", "outperforms",
            "ablation study", "baseline",
        ]),
    ]

    # Skip very short sections and boilerplate
    SKIP_TITLES = {"abstract", "acknowledgement", "acknowledgements", "references", "preamble"}

    for sec in analysis.sections:
        if sec.title.lower().strip() in SKIP_TITLES:
            continue
        if len(sec.content) < 200:
            continue

        content_lower = sec.content.lower()
        title_lower = sec.title.lower()

        # Score each diagram type by counting keyword hits
        best_type = None
        best_suffix = ""
        best_desc = ""
        best_score = 0

        for dtype, suffix, desc, keywords in DIAGRAM_PROFILES:
            score = sum(1 for kw in keywords if kw in content_lower or kw in title_lower)
            if score > best_score:
                best_score = score
                best_type = dtype
                best_suffix = suffix
                best_desc = desc

        # Only create a diagram if at least 2 keyword hits
        if best_score >= 2 and best_type is not None:
            fig_counter += 1
            entities, rels = _extract_entities_from_text(sec.content, best_suffix)
            diagrams.append(DiagramPlan(
                diagram_id=f"fig_{fig_counter}_{best_suffix}",
                title=f"{sec.title} — {best_desc}",
                diagram_type=best_type,
                target_section=sec.section_id,
                caption=f"{best_desc} diagram for {sec.title.lower()}.",
                entities=entities,
                relationships=rels,
                context_text=sec.content[:300],
            ))

        if len(diagrams) >= MAX_DIAGRAMS:
            break

    return diagrams


def _extract_entities_from_text(text: str, diagram_type: str) -> tuple[list[DiagramEntity], list[DiagramRelationship]]:
    """
    Heuristic entity extraction from section text.
    Looks for capitalized terms, bullet points, technical nouns.
    """
    entities = []
    relationships = []

    # Find bullet points / enumerated items
    bullets = re.findall(r"[•\-–]\s*(.+?)(?:\n|$)", text)

    # Find capitalized multi-word terms (potential components)
    cap_terms = re.findall(r"\b([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)+)\b", text)
    # Also find terms in bold-like context or quoted
    tech_terms = re.findall(r"(?:called|named|termed|using|via)\s+(\w+(?:\s+\w+)?)", text, re.IGNORECASE)

    # Combine and deduplicate
    all_terms = []
    for b in bullets[:8]:
        term = b.strip()[:50]
        if len(term) > 3:
            all_terms.append(term)
    for t in cap_terms[:5]:
        if len(t) > 3 and t not in all_terms:
            all_terms.append(t)
    for t in tech_terms[:3]:
        if len(t) > 3 and t not in all_terms:
            all_terms.append(t)

    # Ensure minimum entities
    if len(all_terms) < 3:
        all_terms = ["Input Data", "Processing Module", "Output Result"]

    # Create entities
    for i, term in enumerate(all_terms[:10]):
        etype = _guess_entity_type(term, text)
        entities.append(DiagramEntity(
            entity_id=f"e{i + 1}",
            label=term,
            entity_type=etype,
            description="",
        ))

    # Create sequential relationships
    for i in range(len(entities) - 1):
        relationships.append(DiagramRelationship(
            source_id=entities[i].entity_id,
            target_id=entities[i + 1].entity_id,
            label="→",
        ))

    return entities, relationships


def _guess_entity_type(term: str, context: str) -> str:
    """Guess entity type from term name."""
    lower = term.lower()
    if any(k in lower for k in ["database", "db", "dataset", "corpus", "storage"]):
        return "database"
    if any(k in lower for k in ["api", "endpoint", "service", "rest"]):
        return "api"
    if any(k in lower for k in ["user", "author", "reader", "annotator"]):
        return "actor"
    if any(k in lower for k in ["gpu", "cpu", "server", "hardware", "device"]):
        return "hardware"
    if any(k in lower for k in ["cloud", "aws", "gcp", "azure"]):
        return "cloud"
    return "component"


def map_locally(analysis: PaperAnalysis) -> MappingResult:
    """Map diagrams using local heuristics."""
    diagrams = _detect_diagram_opportunities(analysis)

    # Ensure at least one overall architecture diagram
    has_arch = any(d.diagram_type == DiagramType.ARCHITECTURE for d in diagrams)
    if not has_arch and analysis.sections:
        # Create one from methodology or first substantial section
        target = analysis.sections[0]
        for s in analysis.sections:
            if "method" in s.title.lower() or "architecture" in s.title.lower():
                target = s
                break

        entities, rels = _extract_entities_from_text(target.content, "architecture")
        diagrams.insert(0, DiagramPlan(
            diagram_id="fig_0_main_arch",
            title=f"{analysis.metadata.title} — Architecture",
            diagram_type=DiagramType.ARCHITECTURE,
            target_section=target.section_id,
            caption="Overall system architecture of the proposed approach.",
            entities=entities,
            relationships=rels,
            context_text=target.content[:300],
        ))

    return MappingResult(
        diagrams=diagrams,
        reasoning="Diagrams identified via keyword heuristics in each section.",
    )


# ──────────────────────────────────────────────────────
#  PUBLIC API
# ──────────────────────────────────────────────────────
async def map_diagrams(analysis: PaperAnalysis) -> MappingResult:
    """
    Main entry point for the Logic Mapper Agent.
    Identifies diagram opportunities across the paper.
    """
    # Priority: OpenRouter → local
    if OPENROUTER_API_KEY:
        logger.info("Using OpenRouter (primary) for diagram mapping...")
        try:
            return await map_with_openrouter(analysis)
        except Exception as e:
            logger.warning(f"OpenRouter mapping failed: {e}")

    logger.info("Using local heuristic diagram mapping...")
    return map_locally(analysis)
