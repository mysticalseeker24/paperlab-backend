"""
Literature Agent — powers all 6 discovery-phase tools.

Tools:
- semantic-search: Meaning-based paper retrieval
- paper-ingestor: PDF import, parsing, structured extraction
- citation-graph: Citation network analysis
- knowledge-graph: Concept-method-result relationship mapping
- insight-extractor: Auto-extract problems, methods, results
- dataset-mapper: Track benchmarks, datasets, baselines
"""

from __future__ import annotations

import uuid
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent, RunContext, ToolSpec, _track_usage
from app.core.llm import generate_json
from app.models.source import PlaygroundSource
from app.models.insight import PlaygroundInsight
from app.providers.aggregator import search_papers, get_provider
from app.services.embedding import embed_and_store_chunks
from app.services.pdf_parser import parse_pdf
from app.config import get_settings

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "You are an expert research librarian and literature analyst. "
    "You map research landscapes with precision, identifying key relationships, "
    "methodological lineages, and knowledge structures. Be specific and evidence-based."
)


class LiteratureAgent(BaseAgent):
    """Agent for discovery-phase tools."""

    def _register_tools(self) -> None:
        self.register_tool(ToolSpec(
            id="semantic-search",
            name="Semantic Search",
            description="Meaning-based retrieval across 200M+ papers",
            handler=self._semantic_search,
        ))
        self.register_tool(ToolSpec(
            id="paper-ingestor",
            name="Paper Ingestor",
            description="PDF import, parsing, and structured extraction",
            handler=self._paper_ingestor,
        ))
        self.register_tool(ToolSpec(
            id="citation-graph",
            name="Citation Graph",
            description="Analyze citation network and influence chains",
            handler=self._citation_graph,
        ))
        self.register_tool(ToolSpec(
            id="knowledge-graph",
            name="Knowledge Graph",
            description="Map concept-method-result relationships",
            handler=self._knowledge_graph,
        ))
        self.register_tool(ToolSpec(
            id="insight-extractor",
            name="Insight Extractor",
            description="Auto-extract problems, methods, and results",
            handler=self._insight_extractor,
        ))
        self.register_tool(ToolSpec(
            id="dataset-mapper",
            name="Dataset Mapper",
            description="Track benchmarks, datasets, and baselines",
            handler=self._dataset_mapper,
        ))

    async def _semantic_search(self, ctx: RunContext) -> dict:
        """
        Federated search across multiple providers.
        Returns normalized, deduplicated results.
        """
        providers = ctx.params.get("providers")
        limit = ctx.params.get("limit", 20)
        year_from = ctx.params.get("year_from")
        year_to = ctx.params.get("year_to")
        sort_by = ctx.params.get("sort_by", "relevance")

        papers, providers_used = await search_papers(
            ctx.query,
            providers=providers,
            limit=limit,
            year_from=year_from,
            year_to=year_to,
            sort_by=sort_by,
        )

        results = [
            {
                "external_id": p.external_id,
                "provider": p.provider,
                "doi": p.doi,
                "title": p.title,
                "authors": p.authors_display or (
                    p.authors[0] + " et al." if len(p.authors) > 1
                    else p.authors[0] if p.authors else "Unknown"
                ),
                "venue": p.venue,
                "year": p.year,
                "abstract": p.abstract,
                "citations_count": p.citations_count,
                "relevance_score": p.relevance_score,
                "tags": p.tags,
                "open_access_url": p.open_access_url,
            }
            for p in papers
        ]

        return {
            "results": results,
            "total": len(results),
            "query": ctx.query,
            "providers_used": providers_used,
        }

    async def _paper_ingestor(self, ctx: RunContext) -> dict:
        """
        Ingest papers: either from uploaded PDF file_path or from existing session sources.
        - If file_path in params: parse PDF, create source, embed
        - If source_ids provided: embed existing sources  
        - Otherwise: embed all session sources using their abstracts
        """
        file_path = ctx.params.get("file_path")

        if file_path:
            path = Path(file_path)
            if not path.exists():
                raise FileNotFoundError(f"File not found: {path}")

            parsed = parse_pdf(path)
            source = PlaygroundSource(
                session_id=ctx.session_id,
                external_id=f"upload:{path.name}",
                provider="upload",
                title=parsed.title or path.stem,
                authors=parsed.authors,
                abstract=parsed.abstract,
                is_uploaded=True,
                file_path=str(path),
                metadata_=parsed.metadata,
            )
            ctx.db.add(source)
            await ctx.db.flush()

            text = parsed.full_text or parsed.abstract or parsed.title
            chunks = await embed_and_store_chunks(ctx.db, source.id, text)

            return {
                "source_id": str(source.id),
                "title": source.title,
                "authors": source.authors,
                "abstract": source.abstract[:500] if source.abstract else "",
                "page_count": parsed.page_count,
                "sections": list(parsed.sections.keys()),
                "chunks_created": len(chunks),
                "total_tokens": sum(c.token_count for c in chunks),
            }

        # No file_path: embed existing session sources
        if ctx.source_ids:
            stmt = select(PlaygroundSource).where(
                PlaygroundSource.id.in_(ctx.source_ids),
                PlaygroundSource.session_id == ctx.session_id,
            )
        else:
            stmt = select(PlaygroundSource).where(
                PlaygroundSource.session_id == ctx.session_id,
            )

        result = await ctx.db.execute(stmt)
        sources = result.scalars().all()

        if not sources:
            return {
                "message": "No sources found to ingest. Add papers in the Discover phase first.",
                "sources_processed": 0,
                "total_chunks": 0,
            }

        ingested = []
        total_chunks = 0
        for source in sources:
            text = source.abstract or source.title or ""
            if not text.strip():
                continue
            try:
                chunks = await embed_and_store_chunks(ctx.db, source.id, text)
                total_chunks += len(chunks)
                ingested.append({
                    "source_id": str(source.id),
                    "title": source.title,
                    "chunks_created": len(chunks),
                })
            except Exception as e:
                logger.warning("Failed to embed source %s: %s", source.id, e)
                ingested.append({
                    "source_id": str(source.id),
                    "title": source.title,
                    "chunks_created": 0,
                    "error": str(e),
                })

        return {
            "message": f"Ingested {len(ingested)} sources with {total_chunks} total chunks",
            "sources_processed": len(ingested),
            "total_chunks": total_chunks,
            "sources": ingested,
        }

    async def _citation_graph(self, ctx: RunContext) -> dict:
        """
        Analyze citation network for a paper or set of papers.
        Uses references and citations from providers.
        """
        source_ids = ctx.source_ids
        if not source_ids:
            # Fall back to searching
            papers, _ = await search_papers(ctx.query, limit=5)
            if not papers:
                return {"error": "No papers found to analyze citation graph"}
            paper_data = papers[0]
            provider = get_provider(paper_data.provider)
            if not provider:
                return {"error": f"Provider {paper_data.provider} not available"}
            refs = await provider.get_references(paper_data.external_id, limit=20)
            cites = await provider.get_citations(paper_data.external_id, limit=20)
            return {
                "center_paper": {
                    "title": paper_data.title,
                    "authors": paper_data.authors_display,
                    "citations_count": paper_data.citations_count,
                },
                "references": [
                    {"title": r.title, "doi": r.doi, "year": r.year}
                    for r in refs
                ],
                "cited_by": [
                    {"title": c.title, "doi": c.doi, "year": c.year}
                    for c in cites
                ],
                "network_size": len(refs) + len(cites),
            }

        # Use sources from DB
        results = []
        for sid in source_ids[:5]:
            source_q = await ctx.db.execute(
                select(PlaygroundSource).where(PlaygroundSource.id == sid)
            )
            source = source_q.scalar_one_or_none()
            if not source:
                continue

            provider = get_provider(source.provider)
            if not provider:
                continue

            refs = await provider.get_references(source.external_id, limit=15)
            cites = await provider.get_citations(source.external_id, limit=15)
            results.append({
                "source_id": str(source.id),
                "title": source.title,
                "references_count": len(refs),
                "cited_by_count": len(cites),
                "references": [{"title": r.title, "year": r.year} for r in refs[:10]],
                "cited_by": [{"title": c.title, "year": c.year} for c in cites[:10]],
            })

        return {"papers_analyzed": len(results), "graph": results}

    async def _knowledge_graph(self, ctx: RunContext) -> dict:
        """Map concept-method-result relationships using LLM analysis."""
        # Gather source abstracts as context
        source_context = await self._get_source_context(ctx)

        prompt = f"""Analyze the following research papers and extract a knowledge graph of relationships.
Research focus: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Papers:
{source_context}

Return a JSON object with:
{{
  "concepts": [
    {{"id": "c1", "name": "...", "type": "problem|method|result|metric|dataset", "importance": "high|medium|low"}}
  ],
  "relationships": [
    {{"source": "c1", "target": "c2", "type": "uses|produces|evaluates|extends|contradicts|requires", "strength": "strong|moderate|weak"}}
  ],
  "clusters": [
    {{"name": "...", "concepts": ["c1", "c2"], "description": "..."}}
  ],
  "key_findings": ["...", "..."]
}}

Extract 10-20 concepts and their relationships."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _insight_extractor(self, ctx: RunContext) -> dict:
        """Auto-extract problems, methods, results, gaps from sources."""
        source_context = await self._get_source_context(ctx)

        prompt = f"""Extract structured insights from these research papers.
Research focus: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Papers:
{source_context}

Return a JSON object with:
{{
  "insights": [
    {{
      "type": "method|finding|gap|limitation|dataset",
      "content": "Specific, self-contained insight statement",
      "source": "Paper title or author reference",
      "confidence": 0-100,
      "evidence": "Specific evidence supporting this insight"
    }}
  ]
}}

Extract 8-15 diverse insights covering methods, findings, gaps, and limitations."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)

        # Persist insights to DB
        insights = result.get("insights", [])
        for item in insights:
            insight = PlaygroundInsight(
                session_id=ctx.session_id,
                insight_type=item.get("type", "finding"),
                content=item.get("content", ""),
                confidence=item.get("confidence", 0) / 100.0,
                evidence=item.get("evidence"),
            )
            ctx.db.add(insight)
        await ctx.db.flush()

        return result

    async def _dataset_mapper(self, ctx: RunContext) -> dict:
        """Track benchmarks, datasets, and baselines."""
        source_context = await self._get_source_context(ctx)

        prompt = f"""Map the datasets, benchmarks, and baselines used in these research papers.
Research focus: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Papers:
{source_context}

Return a JSON object with:
{{
  "datasets": [
    {{
      "name": "...",
      "description": "...",
      "size": "...",
      "domain": "...",
      "used_by": ["paper titles"],
      "url": "if known",
      "common_metrics": ["metric1", "metric2"]
    }}
  ],
  "benchmarks": [
    {{
      "name": "...",
      "task": "...",
      "sota_result": "...",
      "sota_method": "...",
      "used_by": ["paper titles"]
    }}
  ],
  "baselines": [
    {{
      "method": "...",
      "description": "...",
      "typical_performance": "...",
      "used_as_baseline_in": ["paper titles"]
    }}
  ],
  "recommended_for_your_research": ["dataset1", "benchmark1"]
}}

Be specific about actual datasets, metrics, and results."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _get_source_context(self, ctx: RunContext) -> str:
        """Build context string from session sources."""
        stmt = select(PlaygroundSource).where(
            PlaygroundSource.session_id == ctx.session_id
        )
        if ctx.source_ids:
            stmt = stmt.where(PlaygroundSource.id.in_(ctx.source_ids))
        stmt = stmt.limit(20)

        result = await ctx.db.execute(stmt)
        sources = result.scalars().all()

        if not sources:
            # Fall back to paper search
            papers, _ = await search_papers(ctx.query, limit=10)
            lines = []
            for p in papers:
                lines.append(f"- \"{p.title}\" ({p.authors_display}, {p.year})")
                if p.abstract:
                    lines.append(f"  Abstract: {p.abstract[:300]}...")
            return "\n".join(lines) if lines else "No papers available."

        lines = []
        for s in sources:
            authors_str = ", ".join(s.authors[:3]) if s.authors else "Unknown"
            lines.append(f"- \"{s.title}\" ({authors_str}, {s.year or 'n/a'})")
            if s.abstract:
                lines.append(f"  Abstract: {s.abstract[:300]}...")
        return "\n".join(lines)
