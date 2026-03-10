"""
Diagram Generator Agent
=======================
Stage 3: Takes DiagramPlan objects and generates professional .drawio
(mxGraph XML) files using AI-powered generation via OpenRouter.

Falls back to a local template-based generator if AI is unavailable.
"""

import xml.etree.ElementTree as ET
from xml.dom import minidom
import math
import logging
from pathlib import Path
from typing import Optional

from app.models.schemas import (
    DiagramPlan,
    DiagramEntity,
    DiagramRelationship,
    DiagramType,
    GeneratedDiagram,
)
from app.config import DIAGRAM_STYLE, OUTPUT_DIR, OPENROUTER_API_KEY

logger = logging.getLogger(__name__)

FONT = DIAGRAM_STYLE["font"]
SW = DIAGRAM_STYLE["stroke_width"]
PALETTE = DIAGRAM_STYLE["palette"]
BOX_W = DIAGRAM_STYLE["default_box_width"]
BOX_H = DIAGRAM_STYLE["default_box_height"]
H_SPACE = DIAGRAM_STYLE["h_spacing"]
V_SPACE = DIAGRAM_STYLE["v_spacing"]

_id_counter = 1


def _next_id() -> str:
    global _id_counter
    _id_counter += 1
    return str(_id_counter)


def _reset_ids():
    global _id_counter
    _id_counter = 1


# ══════════════════════════════════════════════════════
#  AI-POWERED .DRAWIO GENERATION (primary path)
# ══════════════════════════════════════════════════════
async def _build_diagram_xml_with_ai(plan: DiagramPlan) -> Optional[str]:
    """
    Use the configured OpenRouter model to generate professional mxGraph XML.
    Returns the XML string, or None if AI generation fails.
    """
    if not OPENROUTER_API_KEY:
        return None

    from app.utils.openrouter_client import generate_drawio_xml

    try:
        entities = [
            {
                "entity_id": e.entity_id,
                "label": e.label,
                "entity_type": e.entity_type,
                "description": e.description or "",
                "group": e.group or "",
            }
            for e in plan.entities
        ]

        relationships = []
        entity_map = {e.entity_id: e.label for e in plan.entities}
        for r in plan.relationships:
            relationships.append({
                "source_id": r.source_id,
                "target_id": r.target_id,
                "source_label": entity_map.get(r.source_id, r.source_id),
                "target_label": entity_map.get(r.target_id, r.target_id),
                "label": r.label,
                "protocol": r.protocol or "",
            })

        xml = await generate_drawio_xml(
            title=plan.title,
            diagram_type=plan.diagram_type.value if hasattr(plan.diagram_type, 'value') else str(plan.diagram_type),
            entities=entities,
            relationships=relationships,
            context=plan.context_text or "",
        )

        if not xml or "<mxGraphModel" not in xml:
            logger.warning(f"  AI returned invalid drawio XML for {plan.diagram_id}")
            return None

        # Validate XML is parseable
        try:
            ET.fromstring(xml)
        except ET.ParseError as e:
            logger.warning(f"  AI-generated XML parse error: {e} — falling back to local")
            return None

        logger.info(f"  ✓ AI-generated .drawio XML ({len(xml)} chars)")
        return xml

    except Exception as e:
        logger.warning(f"  AI .drawio generation failed: {e}")
        return None


# ══════════════════════════════════════════════════════
#  LOCAL TEMPLATE-BASED .DRAWIO GENERATION (fallback)
# ══════════════════════════════════════════════════════


# ──────────────────────────────────────────────────────
#  STYLE BUILDERS
# ──────────────────────────────────────────────────────
def _box_style(fill: str, stroke: str, extra: str = "") -> str:
    return (
        f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};"
        f"strokeColor={stroke};strokeWidth={SW};"
        f"fontFamily={FONT};fontSize=12;shadow=1;arcSize=12;{extra}"
    )


def _db_style(fill: str, stroke: str) -> str:
    return (
        f"shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;"
        f"backgroundOutline=1;size=8;fillColor={fill};"
        f"strokeColor={stroke};strokeWidth={SW};"
        f"fontFamily={FONT};fontSize=12;shadow=1;"
    )


def _actor_style(fill: str, stroke: str) -> str:
    return (
        f"shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;"
        f"html=1;outlineConnect=0;fillColor={fill};strokeColor={stroke};"
        f"strokeWidth={SW};fontFamily={FONT};fontSize=11;"
    )


def _cloud_style(fill: str, stroke: str) -> str:
    return (
        f"ellipse;shape=cloud;whiteSpace=wrap;html=1;fillColor={fill};"
        f"strokeColor={stroke};strokeWidth={SW};"
        f"fontFamily={FONT};fontSize=12;shadow=1;"
    )


def _diamond_style(fill: str, stroke: str) -> str:
    return (
        f"rhombus;whiteSpace=wrap;html=1;fillColor={fill};"
        f"strokeColor={stroke};strokeWidth={SW};"
        f"fontFamily={FONT};fontSize=11;shadow=1;"
    )


def _container_style(fill: str, stroke: str) -> str:
    return (
        f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};"
        f"strokeColor={stroke};strokeWidth={SW};"
        f"fontFamily={FONT};fontSize=13;fontStyle=1;"
        f"verticalAlign=top;align=center;spacingTop=8;"
        f"container=1;collapsible=0;dashed=1;dashPattern=5 5;"
        f"arcSize=8;shadow=0;"
    )


def _edge_style(color: str = "#333333", dashed: bool = False) -> str:
    dash = "dashed=1;dashPattern=8 8;" if dashed else ""
    return (
        f"endArrow=classic;html=1;rounded=1;strokeWidth=2;"
        f"strokeColor={color};fontFamily={FONT};fontSize=10;"
        f"fontColor=#333333;labelBackgroundColor=#FFFFFF;"
        f"jumpStyle=arc;jumpSize=6;{dash}"
    )


def _get_type_style(entity_type: str, color_key: str = "blue") -> str:
    fill, stroke = PALETTE.get(color_key, PALETTE["blue"])
    if entity_type == "database":
        return _db_style(fill, stroke)
    elif entity_type == "actor":
        return _actor_style(fill, stroke)
    elif entity_type == "cloud":
        return _cloud_style(fill, stroke)
    elif entity_type == "api":
        return _box_style(fill, stroke, "fontStyle=1;")
    else:
        return _box_style(fill, stroke)


# ──────────────────────────────────────────────────────
#  COLOR ASSIGNMENT
# ──────────────────────────────────────────────────────
_TYPE_COLORS = {
    "component": "blue",
    "database":  "purple",
    "api":       "teal",
    "actor":     "green",
    "hardware":  "gray",
    "cloud":     "orange",
}

_GROUP_COLOR_CYCLE = ["blue", "green", "orange", "purple", "teal", "red", "gray"]


def _assign_colors(entities: list[DiagramEntity]) -> dict[str, str]:
    groups = set(e.group for e in entities if e.group)
    group_colors = {}
    for i, g in enumerate(sorted(groups)):
        group_colors[g] = _GROUP_COLOR_CYCLE[i % len(_GROUP_COLOR_CYCLE)]

    entity_colors = {}
    for e in entities:
        if e.group and e.group in group_colors:
            entity_colors[e.entity_id] = group_colors[e.group]
        else:
            entity_colors[e.entity_id] = _TYPE_COLORS.get(e.entity_type, "blue")

    return entity_colors


# ──────────────────────────────────────────────────────
#  LAYOUT ENGINE
# ──────────────────────────────────────────────────────
def _compute_layout(
    entities: list[DiagramEntity],
    relationships: list[DiagramRelationship],
    diagram_type: DiagramType,
) -> dict[str, tuple[int, int, int, int]]:
    n = len(entities)
    if n == 0:
        return {}

    layout = {}

    if diagram_type in (DiagramType.FLOWCHART, DiagramType.PIPELINE, DiagramType.SEQUENCE):
        x_center = 300
        y = 60
        for e in entities:
            w = max(BOX_W, len(e.label) * 10 + 30)
            h = BOX_H
            layout[e.entity_id] = (x_center - w // 2, y, w, h)
            y += V_SPACE

    elif diagram_type == DiagramType.DATA_FLOW:
        x = 40
        y_center = 200
        for e in entities:
            w = max(BOX_W, len(e.label) * 9 + 30)
            h = BOX_H
            layout[e.entity_id] = (x, y_center - h // 2, w, h)
            x += H_SPACE

    elif diagram_type == DiagramType.COMPARISON:
        cols = max(2, int(math.ceil(math.sqrt(n))))
        x_start, y_start = 40, 80
        for i, e in enumerate(entities):
            col = i % cols
            row = i // cols
            w = max(BOX_W, len(e.label) * 9 + 30)
            h = BOX_H + 20
            x = x_start + col * H_SPACE
            y = y_start + row * V_SPACE
            layout[e.entity_id] = (x, y, w, h)

    else:
        # Architecture / general: group-aware layered layout
        groups = {}
        ungrouped = []
        for e in entities:
            if e.group:
                groups.setdefault(e.group, []).append(e)
            else:
                ungrouped.append(e)

        y = 80
        x_start = 40

        for group_name, members in groups.items():
            x = x_start
            for e in members:
                w = max(BOX_W, len(e.label) * 9 + 30)
                h = BOX_H
                layout[e.entity_id] = (x, y, w, h)
                x += H_SPACE
            y += V_SPACE

        x = x_start
        for e in ungrouped:
            w = max(BOX_W, len(e.label) * 9 + 30)
            h = BOX_H
            layout[e.entity_id] = (x, y, w, h)
            x += H_SPACE
            if x > 900:
                x = x_start
                y += V_SPACE

    return layout


# ──────────────────────────────────────────────────────
#  XML BUILDER (local fallback)
# ──────────────────────────────────────────────────────
def _build_diagram_xml_local(plan: DiagramPlan) -> str:
    """Build mxGraph XML using local template-based layout."""
    _reset_ids()

    root_el = ET.Element("mxGraphModel")
    root_el.set("dx", "1200")
    root_el.set("dy", "900")
    root_el.set("grid", "1")
    root_el.set("gridSize", "10")
    root_el.set("guides", "1")
    root_el.set("tooltips", "1")
    root_el.set("connect", "1")
    root_el.set("arrows", "1")
    root_el.set("fold", "1")
    root_el.set("page", "1")
    root_el.set("pageScale", "1")
    root_el.set("pageWidth", "1400")
    root_el.set("pageHeight", "900")

    root = ET.SubElement(root_el, "root")
    c0 = ET.SubElement(root, "mxCell")
    c0.set("id", "0")
    c1 = ET.SubElement(root, "mxCell")
    c1.set("id", "1")
    c1.set("parent", "0")

    # Title
    title_id = _next_id()
    title_cell = ET.SubElement(root, "mxCell")
    title_cell.set("id", title_id)
    title_cell.set("value",
        f'<b style="font-size:16px;">{plan.title}</b>')
    title_cell.set("style",
        f"text;html=1;align=center;verticalAlign=middle;resizable=0;"
        f"points=[];autosize=0;strokeColor=none;fillColor=none;"
        f"fontFamily={FONT};fontSize=16;")
    title_cell.set("vertex", "1")
    title_cell.set("parent", "1")
    geo = ET.SubElement(title_cell, "mxGeometry")
    geo.set("x", "100")
    geo.set("y", "10")
    geo.set("width", "800")
    geo.set("height", "40")
    geo.set("as", "geometry")

    layout = _compute_layout(plan.entities, plan.relationships, plan.diagram_type)
    colors = _assign_colors(plan.entities)

    # Group containers
    groups_drawn = set()
    group_ids = {}
    groups = {}
    for e in plan.entities:
        if e.group:
            groups.setdefault(e.group, []).append(e)

    for group_name, members in groups.items():
        if group_name in groups_drawn:
            continue
        groups_drawn.add(group_name)

        min_x = min(layout[m.entity_id][0] for m in members) - 20
        min_y = min(layout[m.entity_id][1] for m in members) - 40
        max_x = max(layout[m.entity_id][0] + layout[m.entity_id][2] for m in members) + 20
        max_y = max(layout[m.entity_id][1] + layout[m.entity_id][3] for m in members) + 20

        g_id = _next_id()
        group_ids[group_name] = g_id
        color_key = colors.get(members[0].entity_id, "gray")
        fill, stroke = PALETTE.get(color_key, PALETTE["gray"])

        g_cell = ET.SubElement(root, "mxCell")
        g_cell.set("id", g_id)
        g_cell.set("value", group_name)
        g_cell.set("style", _container_style(fill + "40", stroke))
        g_cell.set("vertex", "1")
        g_cell.set("parent", "1")
        g_geo = ET.SubElement(g_cell, "mxGeometry")
        g_geo.set("x", str(min_x))
        g_geo.set("y", str(min_y))
        g_geo.set("width", str(max_x - min_x))
        g_geo.set("height", str(max_y - min_y))
        g_geo.set("as", "geometry")

    # Entity cells
    entity_cell_ids = {}
    for e in plan.entities:
        cell_id = _next_id()
        entity_cell_ids[e.entity_id] = cell_id

        x, y, w, h = layout.get(e.entity_id, (100, 100, BOX_W, BOX_H))
        color_key = colors.get(e.entity_id, "blue")
        style = _get_type_style(e.entity_type, color_key)

        label = f"<b>{e.label}</b>"
        if e.description:
            label += f'<br/><font style="font-size:9px;">{e.description}</font>'

        cell = ET.SubElement(root, "mxCell")
        cell.set("id", cell_id)
        cell.set("value", label)
        cell.set("style", style)
        cell.set("vertex", "1")
        cell.set("parent", "1")
        g = ET.SubElement(cell, "mxGeometry")
        g.set("x", str(x))
        g.set("y", str(y))
        g.set("width", str(w))
        g.set("height", str(h))
        g.set("as", "geometry")

    # Edges
    for rel in plan.relationships:
        if rel.source_id not in entity_cell_ids or rel.target_id not in entity_cell_ids:
            continue

        edge_id = _next_id()
        edge_label = rel.label
        if rel.protocol:
            edge_label += f" [{rel.protocol}]" if edge_label else rel.protocol

        color_key = colors.get(rel.source_id, "blue")
        _, stroke = PALETTE.get(color_key, PALETTE["blue"])

        cell = ET.SubElement(root, "mxCell")
        cell.set("id", edge_id)
        cell.set("value", edge_label)
        cell.set("style", _edge_style(stroke))
        cell.set("edge", "1")
        cell.set("parent", "1")
        cell.set("source", entity_cell_ids[rel.source_id])
        cell.set("target", entity_cell_ids[rel.target_id])
        eg = ET.SubElement(cell, "mxGeometry")
        eg.set("relative", "1")
        eg.set("as", "geometry")

    raw_xml = ET.tostring(root_el, encoding="unicode")
    dom = minidom.parseString(raw_xml)
    return dom.toprettyxml(indent="  ").replace('<?xml version="1.0" ?>\n', "")


# ══════════════════════════════════════════════════════
#  PUBLIC API
# ══════════════════════════════════════════════════════
async def generate_diagrams(
    plans: list[DiagramPlan],
    output_dir: Optional[str] = None,
) -> list[GeneratedDiagram]:
    """
    Generate .drawio XML files for each diagram plan.
    Priority: AI-generated (OpenRouter) → local template.
    Returns list of GeneratedDiagram with file paths.
    """
    out = Path(output_dir) if output_dir else OUTPUT_DIR
    figures_dir = out / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)

    results = []

    for plan in plans:
        logger.info(f"Generating diagram: {plan.diagram_id} — {plan.title}")

        try:
            xml = None

            # Try AI-powered generation first
            if OPENROUTER_API_KEY:
                logger.info(f"  Using AI (OpenRouter) for .drawio generation...")
                xml = await _build_diagram_xml_with_ai(plan)

            # Fallback to local template
            if not xml:
                logger.info(f"  Using local template for .drawio generation...")
                xml = _build_diagram_xml_local(plan)

            # Save .drawio file
            drawio_name = f"{plan.diagram_id}.drawio"
            drawio_path = figures_dir / drawio_name
            drawio_path.write_text(xml, encoding="utf-8")

            # Figure label for LaTeX
            fig_label = f"fig:{plan.diagram_id.replace('fig_', '')}"

            results.append(GeneratedDiagram(
                diagram_id=plan.diagram_id,
                title=plan.title,
                drawio_filename=drawio_name,
                image_filename=f"{plan.diagram_id}.png",
                figure_label=fig_label,
                caption=plan.caption or plan.title,
                target_section=plan.target_section,
            ))

            logger.info(f"  ✓ Saved: {drawio_path}")

        except Exception as e:
            logger.error(f"  ✗ Failed to generate {plan.diagram_id}: {e}")

    return results
