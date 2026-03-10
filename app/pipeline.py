"""
Pipeline Orchestrator
=====================
The master controller that runs all agents in the correct order,
manages state, and provides progress updates.

Workflow:
  1. Ingestion Agent → PaperAnalysis
  2. Logic Mapper Agent → MappingResult (diagram plans)
  3. Diagram Generator Agent → .drawio files
  4. Visual Generator Agent → .png images
  5. LaTeX Writer Agent → main.tex + references.bib
  6. Assembler Agent → project.zip
"""

import asyncio
import logging
import uuid
import time
from pathlib import Path
from typing import Optional, Callable

from app.models.schemas import (
    PipelineRequest,
    PipelineResult,
    PipelineStatus,
    ProgressUpdate,
    LatexTemplate,
)
from app.agents.ingestion import ingest_paper
from app.agents.logic_mapper import map_diagrams
from app.agents.diagram_gen import generate_diagrams
from app.agents.visual_gen import generate_visuals
from app.agents.latex_writer import write_latex
from app.agents.assembler import assemble_zip
from app.utils.overleaf import build_overleaf_snip_data
from app.utils.pdf_enhancer import enhance_pdf
from app.config import OUTPUT_DIR

logger = logging.getLogger(__name__)


class PipelineOrchestrator:
    """
    Orchestrates the full Paper-to-Project pipeline.
    Supports async execution with progress callbacks.
    """

    def __init__(self):
        self.jobs: dict[str, PipelineResult] = {}
        self._progress_callback: Optional[Callable] = None

    def set_progress_callback(self, callback: Callable):
        """Set a callback for progress updates (e.g., WebSocket sender)."""
        self._progress_callback = callback

    async def _notify(self, job_id: str, status: PipelineStatus,
                      pct: int, stage: str, message: str = "",
                      artifact: str = ""):
        """Send a progress update."""
        update = ProgressUpdate(
            job_id=job_id,
            status=status,
            progress_pct=pct,
            current_stage=stage,
            message=message,
            artifact=artifact,
        )

        # Update job state
        if job_id in self.jobs:
            self.jobs[job_id].status = status
            self.jobs[job_id].progress_pct = pct
            self.jobs[job_id].current_stage = stage

        # Notify via callback
        if self._progress_callback:
            try:
                await self._progress_callback(update)
            except Exception:
                pass

        logger.info(f"[{job_id[:8]}] {pct}% | {stage} | {message}")

    async def run(self, request: PipelineRequest, job_id: Optional[str] = None) -> PipelineResult:
        """
        Execute the full pipeline.

        Args:
            request: PipelineRequest with paper content and options

        Returns:
            PipelineResult with all generated artifacts
        """
        if not job_id:
            job_id = str(uuid.uuid4())
        result = PipelineResult(status=PipelineStatus.QUEUED)
        self.jobs[job_id] = result

        start_time = time.time()
        output_dir = str(OUTPUT_DIR / job_id[:8])
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        try:
            # ════════════════════════════════════════════
            #  STAGE 1: INGESTION
            # ════════════════════════════════════════════
            await self._notify(job_id, PipelineStatus.INGESTING, 5,
                               "Ingestion", "Reading and analyzing the paper...")

            analysis = await ingest_paper(
                pdf_path=request.pdf_path,
                paper_text=request.paper_text,
            )
            result.paper_analysis = analysis

            n_sections = len(analysis.sections)
            await self._notify(job_id, PipelineStatus.INGESTING, 15,
                               "Ingestion",
                               f"Extracted {n_sections} sections, "
                               f"title: \"{analysis.metadata.title[:50]}...\"")

            # ════════════════════════════════════════════
            #  STAGE 2: LOGIC MAPPING
            # ════════════════════════════════════════════
            await self._notify(job_id, PipelineStatus.MAPPING, 20,
                               "Logic Mapping", "Identifying diagram opportunities...")

            mapping = await map_diagrams(analysis)
            result.mapping_result = mapping

            n_diagrams = len(mapping.diagrams)
            await self._notify(job_id, PipelineStatus.MAPPING, 30,
                               "Logic Mapping",
                               f"Identified {n_diagrams} diagrams to generate")

            # ════════════════════════════════════════════
            #  STAGE 3: DIAGRAM GENERATION
            # ════════════════════════════════════════════
            if request.generate_drawio and mapping.diagrams:
                await self._notify(job_id, PipelineStatus.GENERATING_DIAGRAMS, 35,
                                   "Diagram Generation",
                                   f"Generating {n_diagrams} Draw.io diagrams...")

                diagrams = await generate_diagrams(mapping.diagrams, output_dir)
                result.diagrams = diagrams

                await self._notify(job_id, PipelineStatus.GENERATING_DIAGRAMS, 45,
                                   "Diagram Generation",
                                   f"Generated {len(diagrams)} .drawio files")
            else:
                diagrams = []

            # ════════════════════════════════════════════
            #  STAGE 4: VISUAL GENERATION
            # ════════════════════════════════════════════
            if request.generate_visuals and mapping.diagrams:
                await self._notify(job_id, PipelineStatus.GENERATING_VISUALS, 50,
                                   "Visual Generation",
                                   "Generating diagram images...")

                visuals = await generate_visuals(mapping.diagrams, output_dir)

                await self._notify(job_id, PipelineStatus.GENERATING_VISUALS, 60,
                                   "Visual Generation",
                                   f"Generated {len(visuals)} images")

            # ════════════════════════════════════════════
            #  STAGE 5: LATEX WRITING
            # ════════════════════════════════════════════
            await self._notify(job_id, PipelineStatus.WRITING_LATEX, 60,
                               "LaTeX Writing", "Writing professional LaTeX document...")

            latex = await write_latex(
                analysis=analysis,
                diagrams=diagrams,
                template=request.template,
                output_dir=output_dir,
            )
            result.latex = latex

            await self._notify(job_id, PipelineStatus.WRITING_LATEX, 70,
                               "LaTeX Writing",
                               f"main.tex: {len(latex.main_tex):,} chars, "
                               f"references.bib: {len(latex.references_bib):,} chars")

            # ════════════════════════════════════════════
            #  STAGE 5b: PDF ENHANCEMENT
            # ════════════════════════════════════════════
            enhanced_pdf_path = ""
            if request.pdf_path and Path(request.pdf_path).exists():
                await self._notify(job_id, PipelineStatus.ENHANCING_PDF, 75,
                                   "PDF Enhancement",
                                   "Inserting diagrams into the original PDF...")

                figures_dir = str(Path(output_dir) / "figures")
                enhanced_pdf_path = str(Path(output_dir) / "enhanced_paper.pdf")

                enhanced_pdf_path = enhance_pdf(
                    original_pdf_path=request.pdf_path,
                    diagrams=diagrams,
                    sections=analysis.sections,
                    figures_dir=figures_dir,
                    output_path=enhanced_pdf_path,
                )

                if enhanced_pdf_path:
                    await self._notify(job_id, PipelineStatus.ENHANCING_PDF, 80,
                                       "PDF Enhancement",
                                       "Enhanced PDF created with diagrams inserted")
                else:
                    await self._notify(job_id, PipelineStatus.ENHANCING_PDF, 80,
                                       "PDF Enhancement",
                                       "Could not create enhanced PDF — skipping")

            # ════════════════════════════════════════════
            #  STAGE 6: ZIP ASSEMBLY
            # ════════════════════════════════════════════
            await self._notify(job_id, PipelineStatus.ASSEMBLING, 85,
                               "Assembly", "Packaging project ZIP...")

            zip_path = await assemble_zip(
                analysis=analysis,
                latex=latex,
                diagrams=diagrams,
                output_dir=output_dir,
                original_pdf_path=request.pdf_path,
                enhanced_pdf_path=enhanced_pdf_path or None,
            )
            result.zip_path = zip_path
            result.enhanced_pdf_path = enhanced_pdf_path or ""

            await self._notify(job_id, PipelineStatus.ASSEMBLING, 95,
                               "Assembly",
                               f"ZIP created: {Path(zip_path).name}")

            # ════════════════════════════════════════════
            #  GENERATE OVERLEAF DATA
            # ════════════════════════════════════════════
            overleaf_data = build_overleaf_snip_data(
                latex_dir=output_dir,
                project_name=analysis.metadata.title or "Paper-Project",
            )
            result.overleaf_url = "__snip__"  # marker — frontend uses overleaf_files
            result.overleaf_files = overleaf_data.get("files", [])

            # ════════════════════════════════════════════
            #  COMPLETE
            # ════════════════════════════════════════════
            elapsed = time.time() - start_time
            result.status = PipelineStatus.COMPLETE
            result.progress_pct = 100
            result.current_stage = "Complete"

            await self._notify(job_id, PipelineStatus.COMPLETE, 100,
                               "Complete",
                               f"Pipeline finished in {elapsed:.1f}s — "
                               f"{n_sections} sections, {len(diagrams)} diagrams")

        except Exception as e:
            logger.error(f"Pipeline failed: {e}", exc_info=True)
            result.status = PipelineStatus.FAILED
            result.errors.append(str(e))
            await self._notify(job_id, PipelineStatus.FAILED, result.progress_pct,
                               "Failed", f"Error: {e}")

        return result

    def get_job(self, job_id: str) -> Optional[PipelineResult]:
        return self.jobs.get(job_id)


# Singleton orchestrator
orchestrator = PipelineOrchestrator()
