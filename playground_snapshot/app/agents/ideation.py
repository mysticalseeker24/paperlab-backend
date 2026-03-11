"""
Ideation Agent — powers all 8 ideation tools.

Tools:
- topic-explorer: Discover emerging/declining research themes
- trend-analyzer: Publication momentum, citation velocity
- gap-finder: Identify underexplored problem spaces
- contradiction-detector: Surface conflicting findings
- novelty-estimator: Score idea uniqueness
- impact-predictor: Forecast citation potential
- funding-scanner: Match with active grants/RFPs
- open-problem-miner: Extract unsolved challenges from future-work
"""

from __future__ import annotations

import logging

from app.agents.base import BaseAgent, RunContext, ToolSpec, _track_usage
from app.core.llm import generate_json
from app.providers.aggregator import search_papers

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "You are an expert research strategist assisting a PhD-level researcher. "
    "You analyze academic research landscapes with precision, citing real trends, "
    "methods, and findings. Always be specific — give concrete paper names, methods, "
    "and research groups when possible. Be honest about uncertainty."
)


class IdeationAgent(BaseAgent):
    """Agent for ideation-phase tools."""

    def _register_tools(self) -> None:
        self.register_tool(ToolSpec(
            id="topic-explorer",
            name="Topic Explorer",
            description="Discover emerging & declining research themes across 200M+ papers",
            handler=self._topic_explorer,
        ))
        self.register_tool(ToolSpec(
            id="trend-analyzer",
            name="Trend Analyzer",
            description="Publication momentum, citation velocity, and temporal patterns",
            handler=self._trend_analyzer,
        ))
        self.register_tool(ToolSpec(
            id="gap-finder",
            name="Gap Finder",
            description="Identify underexplored problem spaces and research voids",
            handler=self._gap_finder,
        ))
        self.register_tool(ToolSpec(
            id="contradiction-detector",
            name="Contradiction Detector",
            description="Surface conflicting findings and disputed claims",
            handler=self._contradiction_detector,
        ))
        self.register_tool(ToolSpec(
            id="novelty-estimator",
            name="Novelty Estimator",
            description="Score idea uniqueness against existing research landscape",
            handler=self._novelty_estimator,
        ))
        self.register_tool(ToolSpec(
            id="impact-predictor",
            name="Impact Predictor",
            description="Forecast citation potential and field significance",
            handler=self._impact_predictor,
        ))
        self.register_tool(ToolSpec(
            id="funding-scanner",
            name="Funding Scanner",
            description="Match direction with active grants, RFPs, and fellowships",
            handler=self._funding_scanner,
        ))
        self.register_tool(ToolSpec(
            id="open-problem-miner",
            name="Open Problem Miner",
            description="Extract unsolved challenges from future-work sections at scale",
            handler=self._open_problem_miner,
        ))

    async def _search_context(self, query: str, limit: int = 10) -> str:
        """Search papers and format as context for LLM."""
        papers, _ = await search_papers(query, limit=limit)
        if not papers:
            return "No papers found for this query."
        lines = []
        for i, p in enumerate(papers, 1):
            authors = p.authors_display or (p.authors[0] + " et al." if p.authors else "Unknown")
            lines.append(
                f"{i}. \"{p.title}\" — {authors} ({p.year or 'n/a'}), "
                f"{p.venue or 'n/a'}, cited {p.citations_count}x"
            )
            if p.abstract:
                lines.append(f"   Abstract: {p.abstract[:200]}...")
        return "\n".join(lines)

    async def _topic_explorer(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Analyze the research landscape for: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Based on these recent papers:
{context}

Return a JSON object with:
{{
  "emerging_topics": [
    {{"topic": "...", "momentum": "+XX%", "paper_count": "~N", "heat": 1-5, "key_papers": ["title1", "title2"], "summary": "..."}}
  ],
  "declining_topics": [
    {{"topic": "...", "trend": "-XX%", "reason": "..."}}
  ],
  "cross_domain_opportunities": [
    {{"from_domain": "...", "to_domain": "...", "opportunity": "..."}}
  ],
  "summary": "Brief overview of the research landscape"
}}

Return 5-8 emerging topics, 2-3 declining topics, and 2-3 cross-domain opportunities."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _trend_analyzer(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Analyze publication trends for: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Based on these papers:
{context}

Return a JSON object with:
{{
  "publication_trend": {{
    "direction": "rising|stable|declining",
    "growth_rate": "±XX% per year",
    "peak_year": 20XX,
    "summary": "..."
  }},
  "citation_velocity": {{
    "avg_citations_per_paper": N,
    "top_cited_recent": [{{"title": "...", "citations": N, "year": 20XX}}],
    "velocity": "accelerating|stable|decelerating"
  }},
  "temporal_patterns": [
    {{"pattern": "...", "evidence": "...", "implication": "..."}}
  ],
  "key_venues": [
    {{"venue": "...", "relevance": "high|medium", "focus": "..."}}
  ]
}}"""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _gap_finder(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Identify research gaps in: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Based on these papers:
{context}

Return a JSON object with:
{{
  "gaps": [
    {{
      "title": "...",
      "description": "...",
      "severity": "critical|significant|moderate",
      "evidence": "Based on analysis of X papers showing...",
      "potential_approach": "...",
      "difficulty": "high|medium|low",
      "impact_if_solved": "..."
    }}
  ],
  "underexplored_intersections": [
    {{"area_a": "...", "area_b": "...", "opportunity": "..."}}
  ],
  "methodological_gaps": [
    {{"current_approach": "...", "limitation": "...", "suggested_improvement": "..."}}
  ]
}}

Identify 4-6 specific, actionable research gaps."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _contradiction_detector(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Find contradictions and disputed claims in: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Based on these papers:
{context}

Return a JSON object with:
{{
  "contradictions": [
    {{
      "claim_a": {{"statement": "...", "source": "...", "year": 20XX}},
      "claim_b": {{"statement": "...", "source": "...", "year": 20XX}},
      "nature": "Direct contradiction of results|Conflicting methodology claims|Inconsistent benchmarks",
      "resolution_status": "unresolved|partially_resolved|resolved",
      "suggested_investigation": "..."
    }}
  ],
  "disputed_methods": [
    {{"method": "...", "criticism": "...", "defender": "...", "status": "..."}}
  ],
  "summary": "Overview of the key debates in this area"
}}

Find 3-5 specific contradictions where possible."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _novelty_estimator(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Score the novelty of this research idea: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Existing related work:
{context}

Return a JSON object with:
{{
  "novelty_score": 0-100,
  "novelty_grade": "Highly Novel|Novel|Moderately Novel|Incremental|Low Novelty",
  "closest_existing_work": [
    {{"title": "...", "authors": "...", "year": 20XX, "overlap": "...", "differentiation": "..."}}
  ],
  "novel_aspects": [
    {{"aspect": "...", "uniqueness": "high|medium|low", "explanation": "..."}}
  ],
  "overlap_areas": [
    {{"area": "...", "existing_work": "...", "how_to_differentiate": "..."}}
  ],
  "recommendation": "Specific advice on how to strengthen novelty",
  "confidence": 0.0-1.0
}}"""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _impact_predictor(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Predict the impact of this research direction: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Landscape context:
{context}

Return a JSON object with:
{{
  "impact_score": 0-100,
  "impact_level": "Transformative|High|Moderate|Incremental|Low",
  "citation_potential": {{
    "estimated_3yr_citations": N,
    "reasoning": "..."
  }},
  "field_significance": {{
    "primary_field_impact": "...",
    "cross_field_impact": "...",
    "industry_relevance": "high|medium|low"
  }},
  "factors": [
    {{"factor": "...", "direction": "positive|negative", "weight": "high|medium|low", "explanation": "..."}}
  ],
  "comparable_works": [
    {{"title": "...", "impact_achieved": "...", "similarity_to_idea": "..."}}
  ],
  "recommendation": "..."
}}"""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _funding_scanner(self, ctx: RunContext) -> dict:
        prompt = f"""Identify funding opportunities for this research direction: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Based on your knowledge of major funding bodies and their recent priorities, return a JSON object with:
{{
  "funding_opportunities": [
    {{
      "agency": "NSF|NIH|DARPA|EU Horizon|EPSRC|etc.",
      "program": "...",
      "relevance": "high|medium",
      "typical_award": "$X-$Y",
      "alignment": "How this research aligns",
      "deadline_hint": "Usually in Q1/Q2/etc. or rolling"
    }}
  ],
  "active_themes": [
    {{"theme": "...", "agencies_interested": ["..."], "trend": "growing|stable"}}
  ],
  "strategic_advice": "How to position the research for funding",
  "keywords_for_grants": ["keyword1", "keyword2"]
}}

Include 4-6 specific funding opportunities."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result

    async def _open_problem_miner(self, ctx: RunContext) -> dict:
        context = await self._search_context(ctx.query, limit=15)
        prompt = f"""Extract open problems and unsolved challenges from the research area: "{ctx.query}"
{f"Domain: {ctx.domain}" if ctx.domain else ""}

Based on these papers (focusing on future work and limitations):
{context}

Return a JSON object with:
{{
  "open_problems": [
    {{
      "problem": "...",
      "mentioned_in": ["paper title 1", "paper title 2"],
      "difficulty": "hard|medium|easy",
      "importance": "critical|important|nice-to-have",
      "potential_approaches": ["approach 1", "approach 2"],
      "estimated_effort": "1-2 years|6 months|3+ years"
    }}
  ],
  "unsolved_challenges": [
    {{"challenge": "...", "why_hard": "...", "recent_progress": "..."}}
  ],
  "future_directions": [
    {{"direction": "...", "prerequisite": "...", "opportunity": "..."}}
  ]
}}

Extract 5-8 specific open problems."""

        result, usage = await generate_json(prompt, system_instruction=SYSTEM_INSTRUCTION)
        _track_usage(ctx, usage)
        return result
