"""
Visual Generator Agent
======================
Stage 3b: Generates high-fidelity schematic images for research papers.

Priority:
    1. OpenRouter → AI-generated SVG (configured model) → rendered to PNG
    2. Pillow placeholder (local fallback)

The SVG renderer is a custom Pillow-based parser that supports
the constrained set of SVG elements our AI is instructed to use.
"""

import logging
import re as _re_module
from pathlib import Path
from typing import Optional

from app.models.schemas import DiagramPlan, GeneratedDiagram
from app.config import OPENROUTER_API_KEY, OUTPUT_DIR

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════
#  SVG → PNG RENDERER (enhanced Pillow, no native deps)
# ══════════════════════════════════════════════════════
def _render_svg_with_pillow(svg_code: str, output_path: Path, plan: DiagramPlan) -> bool:
    """
    Parse an SVG and render it to PNG using Pillow.
    Handles: rect, text, tspan, line, circle, ellipse, polygon, polyline, g.
    Enhanced renderer with better text handling, opacity, and shadow support.
    """
    import xml.etree.ElementTree as ET
    import re
    from PIL import Image, ImageDraw, ImageFont

    try:
        # ── Clean up common AI SVG issues ──
        def _dedup_attrs(svg_str):
            """Remove duplicate attributes from SVG tags."""
            def _fix_tag(m):
                tag_content = m.group(0)
                seen = set()
                parts = []
                for attr_m in re.finditer(r'(\w[\w\-]*)=("[^"]*"|\'[^\']*\')', tag_content):
                    name = attr_m.group(1)
                    if name.lower() not in seen:
                        seen.add(name.lower())
                        parts.append(attr_m.group(0))
                tag_start = re.match(r'<\s*[\w:\-]+', tag_content)
                tag_end = "/>" if tag_content.rstrip().endswith("/>") else ">"
                if tag_start:
                    return tag_start.group(0) + " " + " ".join(parts) + tag_end
                return tag_content
            return re.sub(r'<\s*[\w:\-]+[^>]*/?>', _fix_tag, svg_str)

        # Remove unsupported elements that might cause parse issues
        svg_code = re.sub(r'<defs>.*?</defs>', '', svg_code, flags=re.DOTALL)
        svg_code = re.sub(r'<style>.*?</style>', '', svg_code, flags=re.DOTALL)
        svg_code = re.sub(r'<clipPath.*?</clipPath>', '', svg_code, flags=re.DOTALL)

        svg_code_clean = _dedup_attrs(svg_code)

        # Parse SVG
        root = ET.fromstring(svg_code_clean)

        # ── Canvas dimensions ──
        def _attr(el, name, default=0):
            val = el.get(name, str(default))
            val = re.sub(r"[a-zA-Z%]+$", "", val.strip())
            try:
                return float(val)
            except (ValueError, TypeError):
                return float(default)

        svg_w = _attr(root, "width", 1200)
        svg_h = _attr(root, "height", 800)

        # Handle viewBox
        viewbox = root.get("viewBox", "")
        if viewbox:
            vb_parts = viewbox.strip().split()
            if len(vb_parts) == 4:
                try:
                    vb_w = float(vb_parts[2])
                    vb_h = float(vb_parts[3])
                    if vb_w > 100 and vb_h > 100:
                        svg_w = vb_w
                        svg_h = vb_h
                except ValueError:
                    pass

        if svg_w < 100:
            svg_w = 1200
        if svg_h < 100:
            svg_h = 800

        # Scale to high-res output (1600px wide)
        target_width = 1600
        scale = target_width / svg_w
        out_w = int(svg_w * scale)
        out_h = int(svg_h * scale)

        img = Image.new("RGBA", (out_w, out_h), (255, 255, 255, 255))
        draw = ImageDraw.Draw(img)

        # ── Font loading ──
        fonts = {}
        def _get_font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
            key = (int(size * scale), bold)
            if key not in fonts:
                try:
                    fname = "arialbd.ttf" if bold else "arial.ttf"
                    fonts[key] = ImageFont.truetype(fname, max(8, int(size * scale)))
                except Exception:
                    try:
                        fonts[key] = ImageFont.truetype("arial.ttf", max(8, int(size * scale)))
                    except Exception:
                        fonts[key] = ImageFont.load_default()
            return fonts[key]

        # ── Color parsing ──
        _NAMED_COLORS = {
            "white": "#FFFFFF", "black": "#000000", "red": "#E74C3C",
            "blue": "#3498DB", "green": "#2ECC71", "gray": "#95A5A6",
            "grey": "#95A5A6", "orange": "#F39C12", "purple": "#9B59B6",
            "yellow": "#F1C40F", "cyan": "#1ABC9C", "magenta": "#E91E63",
            "navy": "#1A237E", "teal": "#009688", "maroon": "#800000",
            "lime": "#CDDC39", "olive": "#808000", "aqua": "#00BCD4",
            "silver": "#BDBDBD", "darkgray": "#616161", "darkgrey": "#616161",
            "lightgray": "#E0E0E0", "lightgrey": "#E0E0E0",
            "transparent": None, "none": None,
        }

        def _parse_color(color_str, default="#333333"):
            if not color_str:
                return default
            color_str = color_str.strip()
            if color_str.lower() in ("none", "transparent"):
                return None
            if color_str.startswith("#"):
                return color_str
            if color_str.startswith("rgb("):
                nums = re.findall(r'\d+', color_str)
                if len(nums) >= 3:
                    r, g, b = int(nums[0]), int(nums[1]), int(nums[2])
                    return f"#{r:02x}{g:02x}{b:02x}"
            return _NAMED_COLORS.get(color_str.lower(), default)

        def _parse_opacity(el):
            """Get opacity as float 0-1 from element attributes."""
            op = el.get("opacity", "1")
            try:
                return max(0.0, min(1.0, float(op)))
            except (ValueError, TypeError):
                return 1.0

        def _extract_style(el):
            """Extract fill, stroke, font-size, font-weight from style attribute and direct attrs."""
            style_str = el.get("style", "")
            fill = el.get("fill")
            stroke = el.get("stroke")
            font_size = None
            font_weight = el.get("font-weight", "")

            for part in style_str.split(";"):
                part = part.strip()
                if ":" not in part:
                    continue
                key, val = part.split(":", 1)
                key = key.strip().lower()
                val = val.strip()
                if key == "fill":
                    fill = val
                elif key == "stroke":
                    stroke = val
                elif key == "font-size":
                    try:
                        font_size = float(re.sub(r"[a-zA-Z%]+", "", val))
                    except (ValueError, TypeError):
                        pass
                elif key == "font-weight":
                    font_weight = val
                elif key == "opacity":
                    pass  # handled separately

            return fill, stroke, font_size, font_weight

        # ── Recursive element processor ──
        def _process_element(el, dx=0, dy=0):
            tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
            fill, stroke, font_size, font_weight = _extract_style(el)
            opacity = _parse_opacity(el)

            if tag == "rect":
                x = (_attr(el, "x") + dx) * scale
                y = (_attr(el, "y") + dy) * scale
                w = _attr(el, "width") * scale
                h = _attr(el, "height") * scale
                rx = _attr(el, "rx", 0) * scale
                f = _parse_color(fill, "#E8E8E8")
                s = _parse_color(stroke, "#333333")
                sw = max(1, int(_attr(el, "stroke-width", 1) * scale))

                # Handle opacity for shadow rects
                if opacity < 0.5 and f:
                    # Create semi-transparent overlay for shadows
                    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
                    sdraw = ImageDraw.Draw(shadow)
                    # Convert hex to RGBA with opacity
                    try:
                        hex_c = f.lstrip("#")
                        r_c, g_c, b_c = int(hex_c[:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16)
                        alpha = int(255 * opacity)
                        sdraw.rounded_rectangle(
                            [x, y, x + w, y + h],
                            radius=rx or 0,
                            fill=(r_c, g_c, b_c, alpha)
                        )
                        img.paste(Image.alpha_composite(
                            Image.new("RGBA", img.size, (0, 0, 0, 0)),
                            shadow
                        ), (0, 0), shadow)
                    except Exception:
                        pass
                else:
                    if f:
                        draw.rounded_rectangle(
                            [x, y, x + w, y + h],
                            radius=rx or 0,
                            fill=f,
                            outline=s,
                            width=sw
                        )
                    elif s:
                        draw.rounded_rectangle(
                            [x, y, x + w, y + h],
                            radius=rx or 0,
                            outline=s,
                            width=sw
                        )

            elif tag == "text":
                x = (_attr(el, "x") + dx) * scale
                y = (_attr(el, "y") + dy) * scale
                text_content = (el.text or "").strip()

                # Gather text from tspan children
                tspan_texts = []
                for tspan in el:
                    tspan_tag = tspan.tag.split("}")[-1] if "}" in tspan.tag else tspan.tag
                    if tspan_tag == "tspan":
                        t = (tspan.text or "").strip()
                        if t:
                            tspan_texts.append(t)
                        if tspan.tail:
                            t2 = tspan.tail.strip()
                            if t2:
                                tspan_texts.append(t2)

                if tspan_texts:
                    text_content = " ".join(tspan_texts) if not text_content else text_content + " " + " ".join(tspan_texts)

                text_content = text_content.strip()
                if text_content:
                    color = _parse_color(fill, "#333333") or "#333333"
                    fs = font_size or 12
                    is_bold = font_weight.lower() in ("bold", "700", "800", "900") if font_weight else fs > 16
                    f = _get_font(fs, is_bold)

                    anchor = el.get("text-anchor", "start")
                    if anchor == "middle":
                        bbox = draw.textbbox((0, 0), text_content, font=f)
                        tw = bbox[2] - bbox[0]
                        x -= tw / 2
                    elif anchor == "end":
                        bbox = draw.textbbox((0, 0), text_content, font=f)
                        tw = bbox[2] - bbox[0]
                        x -= tw

                    # Adjust y for baseline alignment
                    draw.text((x, y - fs * scale * 0.7), text_content, fill=color, font=f)

            elif tag == "line":
                x1 = (_attr(el, "x1") + dx) * scale
                y1 = (_attr(el, "y1") + dy) * scale
                x2 = (_attr(el, "x2") + dx) * scale
                y2 = (_attr(el, "y2") + dy) * scale
                s = _parse_color(stroke, "#333333") or "#333333"
                sw = max(1, int(_attr(el, "stroke-width", 2) * scale))
                draw.line([(x1, y1), (x2, y2)], fill=s, width=sw)

            elif tag == "circle":
                cx = (_attr(el, "cx") + dx) * scale
                cy = (_attr(el, "cy") + dy) * scale
                r = _attr(el, "r") * scale
                f = _parse_color(fill)
                s = _parse_color(stroke, "#333333")
                sw = max(1, int(_attr(el, "stroke-width", 1) * scale))
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=f, outline=s, width=sw)

            elif tag == "ellipse":
                cx = (_attr(el, "cx") + dx) * scale
                cy = (_attr(el, "cy") + dy) * scale
                rx_v = _attr(el, "rx") * scale
                ry_v = _attr(el, "ry") * scale
                f = _parse_color(fill)
                s = _parse_color(stroke, "#333333")
                sw = max(1, int(_attr(el, "stroke-width", 1) * scale))
                draw.ellipse([cx - rx_v, cy - ry_v, cx + rx_v, cy + ry_v], fill=f, outline=s, width=sw)

            elif tag in ("polygon", "polyline"):
                pts_str = el.get("points", "")
                points = []
                # Handle both "x,y x,y" and "x y x y" formats
                pairs = re.findall(r'([\d.\-]+)[,\s]+([\d.\-]+)', pts_str)
                for px, py in pairs:
                    try:
                        points.append(((float(px) + dx) * scale, (float(py) + dy) * scale))
                    except ValueError:
                        pass
                if len(points) >= 2:
                    f = _parse_color(fill)
                    s = _parse_color(stroke, "#333333")
                    if tag == "polygon" and len(points) >= 3:
                        draw.polygon(points, fill=f or s, outline=s)
                    else:
                        # polyline — draw as connected lines
                        sw = max(1, int(_attr(el, "stroke-width", 2) * scale))
                        draw.line(points, fill=s or "#333333", width=sw)

            # Recurse into children (g, svg, etc.)
            for child in el:
                _process_element(child, dx, dy)

        # Process all elements
        _process_element(root)

        # Convert RGBA → RGB for JPEG-compatible PNG
        final = Image.new("RGB", img.size, (255, 255, 255))
        final.paste(img, mask=img.split()[3] if img.mode == "RGBA" else None)
        final.save(str(output_path), "PNG", dpi=(300, 300))
        return True

    except Exception as e:
        logger.warning(f"  Pillow SVG renderer error: {e}")
        import traceback
        logger.debug(traceback.format_exc())
        return False


# ══════════════════════════════════════════════════════
#  OPENROUTER SVG GENERATION (primary method)
# ══════════════════════════════════════════════════════
async def _generate_with_openrouter(plan: DiagramPlan, output_path: Path) -> bool:
    """Use OpenRouter to generate an SVG diagram, then render to PNG."""
    from app.utils.openrouter_client import generate_svg_diagram

    try:
        entities = [
            {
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

        svg_code = await generate_svg_diagram(
            title=plan.title,
            diagram_type=plan.diagram_type.value if hasattr(plan.diagram_type, 'value') else str(plan.diagram_type),
            entities=entities,
            relationships=relationships,
            context=plan.context_text or "",
        )

        if not svg_code or "<svg" not in svg_code.lower():
            logger.warning(f"  OpenRouter returned invalid SVG for {plan.diagram_id}")
            return False

        # Save SVG file
        svg_path = output_path.with_suffix(".svg")
        svg_path.write_text(svg_code, encoding="utf-8")
        logger.info(f"  ✓ SVG saved: {svg_path}")

        # Render SVG → PNG
        rendered = _render_svg_with_pillow(svg_code, output_path, plan)
        if rendered:
            logger.info(f"  ✓ PNG rendered from SVG: {output_path}")
            return True
        else:
            logger.warning(f"  SVG→PNG render issue for {plan.diagram_id}, using fallback")
            return False

    except Exception as e:
        logger.warning(f"  OpenRouter visual generation failed: {e}")
        return False


async def generate_visual_with_api(plan: DiagramPlan, output_path: Path) -> bool:
    """
    Generate a visual using the best available method.
    Priority: OpenRouter SVG → Pillow placeholder.
    """
    # 1. OpenRouter: AI-generated SVG → PNG
    if OPENROUTER_API_KEY:
        success = await _generate_with_openrouter(plan, output_path)
        if success:
            return True

    # 2. Fallback: Pillow placeholder
    return _generate_placeholder(plan, output_path)


def _generate_placeholder(plan: DiagramPlan, output_path: Path) -> bool:
    """
    Generate a structured placeholder PNG using Pillow.
    Professional academic style with clean layout.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont

        w, h = 1200, 800
        img = Image.new("RGB", (w, h), "#FFFFFF")
        draw = ImageDraw.Draw(img)

        try:
            font_title = ImageFont.truetype("arialbd.ttf", 22)
            font_body = ImageFont.truetype("arial.ttf", 14)
            font_small = ImageFont.truetype("arial.ttf", 11)
        except Exception:
            font_title = ImageFont.load_default()
            font_body = ImageFont.load_default()
            font_small = ImageFont.load_default()

        # Subtle title area
        draw.rectangle([0, 0, w, 55], fill="#F5F5F5", outline="#E0E0E0")
        # Center title text
        ttl = plan.title[:70]
        bbox = draw.textbbox((0, 0), ttl, font=font_title)
        tw = bbox[2] - bbox[0]
        draw.text(((w - tw) // 2, 15), ttl, fill="#212121", font=font_title)

        # Diagram type badge
        badge = f"{plan.diagram_type.value}"
        draw.rounded_rectangle([20, 65, 20 + len(badge) * 8 + 20, 88], radius=4, fill="#E3F2FD", outline="#1565C0")
        draw.text((30, 68), badge, fill="#1565C0", font=font_small)

        # Professional color palette
        colors = [
            ("#E3F2FD", "#1565C0"),  # Blue
            ("#E8F5E9", "#2E7D32"),  # Green
            ("#FFF3E0", "#E65100"),   # Orange
            ("#F3E5F5", "#6A1B9A"),   # Purple
            ("#E0F7FA", "#00838F"),   # Teal
            ("#FFFDE7", "#F9A825"),   # Yellow
        ]

        box_w, box_h = 180, 65
        start_x, start_y = 50, 110
        cols = min(4, max(2, len(plan.entities)))
        spacing_x = (w - 100) // cols
        spacing_y = 100

        entity_positions = {}
        for i, entity in enumerate(plan.entities[:12]):
            col = i % cols
            row = i // cols
            x = start_x + col * spacing_x
            y = start_y + row * spacing_y
            fill, outline = colors[i % len(colors)]

            # Shadow
            draw.rounded_rectangle(
                [x + 2, y + 2, x + box_w + 2, y + box_h + 2],
                radius=8, fill="#E0E0E0"
            )
            # Box
            draw.rounded_rectangle(
                [x, y, x + box_w, y + box_h],
                radius=8, fill=fill, outline=outline, width=2
            )
            draw.text((x + 12, y + 12), entity.label[:22], fill="#212121", font=font_body)
            if entity.entity_type != "component":
                draw.text((x + 12, y + 35), f"[{entity.entity_type}]", fill="#757575", font=font_small)

            entity_positions[entity.entity_id] = (x + box_w // 2, y + box_h)

        # Connection arrows
        for rel in plan.relationships:
            if rel.source_id in entity_positions and rel.target_id in entity_positions:
                sx, sy = entity_positions[rel.source_id]
                tx, ty_base = entity_positions[rel.target_id]
                ty = ty_base - box_h  # top of target box
                draw.line([(sx, sy), (tx, ty)], fill="#546E7A", width=2)
                # Arrow head
                draw.polygon([
                    (tx - 5, ty - 6),
                    (tx + 5, ty - 6),
                    (tx, ty),
                ], fill="#546E7A")

        img.save(str(output_path), "PNG", dpi=(300, 300))
        logger.info(f"  ✓ Placeholder visual: {output_path}")
        return True

    except ImportError:
        logger.warning("Pillow not installed — skipping placeholder image generation")
        return False


async def generate_visuals(
    plans: list[DiagramPlan],
    output_dir: Optional[str] = None,
) -> list[str]:
    """
    Generate visual images for each diagram plan.
    Returns list of generated image file paths.
    """
    out = Path(output_dir) if output_dir else OUTPUT_DIR
    figures_dir = out / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)

    generated = []
    for plan in plans:
        img_path = figures_dir / f"{plan.diagram_id}.png"
        success = await generate_visual_with_api(plan, img_path)
        if success:
            generated.append(str(img_path))

    return generated
