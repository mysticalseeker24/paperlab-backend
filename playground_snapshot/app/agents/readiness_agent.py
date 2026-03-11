"""
Readiness Agent — auto-evaluates the pre-writing checklist.

Checks:
1. Problem statement is specific and falsifiable
2. At least 8 high-relevance papers reviewed
3. Clear novelty claim against closest prior work
4. Known limitations and threats documented
5. Candidate evaluation plan and baseline list prepared
6. Core methodology clearly defined
7. Dataset and benchmarks identified
8. Related work comparison table ready
"""

from __future__ import annotations

import uuid
import logging

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm import generate_json
from app.models.session import PlaygroundSession
from app.models.source import PlaygroundSource
from app.models.insight import PlaygroundInsight
from app.models.chat import PlaygroundChatMessage
from app.models.readiness import PlaygroundReadinessCheck

logger = logging.getLogger(__name__)

# Default checklist items
DEFAULT_CHECKS = [
    ("problem_statement", "Problem statement is specific and falsifiable"),
    ("papers_reviewed", "At least 8 high-relevance papers reviewed"),
    ("novelty_claim", "Clear novelty claim against closest prior work"),
    ("limitations_documented", "Known limitations and threats documented"),
    ("evaluation_plan", "Candidate evaluation plan and baseline list prepared"),
    ("methodology_defined", "Core methodology clearly defined"),
    ("datasets_identified", "Dataset and benchmarks identified"),
    ("related_work_table", "Related work comparison table ready"),
]


async def initialize_checklist(
    db: AsyncSession,
    session_id: uuid.UUID,
) -> list[PlaygroundReadinessCheck]:
    """Create default checklist items for a session if they don't exist."""
    existing = await db.execute(
        select(PlaygroundReadinessCheck).where(
            PlaygroundReadinessCheck.session_id == session_id
        )
    )
    if existing.scalars().first() is not None:
        result = await db.execute(
            select(PlaygroundReadinessCheck).where(
                PlaygroundReadinessCheck.session_id == session_id
            ).order_by(PlaygroundReadinessCheck.check_key)
        )
        return list(result.scalars().all())

    checks = []
    for key, label in DEFAULT_CHECKS:
        check = PlaygroundReadinessCheck(
            session_id=session_id,
            check_key=key,
            label=label,
            passed=False,
            auto_evaluated=False,
        )
        db.add(check)
        checks.append(check)

    await db.flush()
    return checks


async def auto_evaluate(
    db: AsyncSession,
    session_id: uuid.UUID,
) -> dict:
    """
    Auto-evaluate all checklist items based on session state.

    Some checks are data-driven (e.g., paper count), others use LLM.
    """
    # Load session data
    session_q = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    session = session_q.scalar_one_or_none()
    if not session:
        raise ValueError(f"Session {session_id} not found")

    # Ensure checklist exists
    checks = await initialize_checklist(db, session_id)

    # Count sources
    source_count_q = await db.execute(
        select(func.count(PlaygroundSource.id)).where(
            PlaygroundSource.session_id == session_id
        )
    )
    source_count = source_count_q.scalar() or 0

    # Count insights by type
    insights_q = await db.execute(
        select(PlaygroundInsight).where(
            PlaygroundInsight.session_id == session_id
        )
    )
    insights = insights_q.scalars().all()
    insight_types = {}
    for ins in insights:
        insight_types.setdefault(ins.insight_type, []).append(ins.content)

    # Count chat messages
    msg_count_q = await db.execute(
        select(func.count(PlaygroundChatMessage.id)).where(
            PlaygroundChatMessage.session_id == session_id
        )
    )
    msg_count = msg_count_q.scalar() or 0

    # Evaluate each check
    updates = {}

    # 1. Problem statement
    has_idea = bool(session.idea_raw and len(session.idea_raw) > 20)
    has_refined = bool(session.idea_refined and len(session.idea_refined) > 50)
    updates["problem_statement"] = {
        "passed": has_idea or has_refined,
        "notes": "Refined idea present" if has_refined else (
            "Raw idea present but not refined" if has_idea else "No idea statement found"
        ),
    }

    # 2. Papers reviewed
    updates["papers_reviewed"] = {
        "passed": source_count >= 8,
        "notes": f"{source_count}/8 papers added",
    }

    # 3. Novelty claim — check if novelty-estimator ran or if there are gap insights
    has_gaps = len(insight_types.get("gap", [])) > 0
    updates["novelty_claim"] = {
        "passed": has_gaps or has_refined,
        "notes": f"{len(insight_types.get('gap', []))} gaps identified" if has_gaps else "Run Novelty Estimator or Gap Finder",
    }

    # 4. Limitations documented
    has_limitations = len(insight_types.get("limitation", [])) > 0
    updates["limitations_documented"] = {
        "passed": has_limitations,
        "notes": f"{len(insight_types.get('limitation', []))} limitations found" if has_limitations else "Run Insight Extractor",
    }

    # 5. Evaluation plan — check via LLM if enough context
    has_methods = len(insight_types.get("method", [])) > 0
    has_datasets = len(insight_types.get("dataset", [])) > 0
    updates["evaluation_plan"] = {
        "passed": has_methods and msg_count > 3,
        "notes": "Methods and discussion available" if has_methods else "Discuss methods in Chat phase",
    }

    # 6. Methodology defined
    updates["methodology_defined"] = {
        "passed": has_methods or has_refined,
        "notes": f"{len(insight_types.get('method', []))} methods extracted" if has_methods else "Extract methods via Insight Extractor",
    }

    # 7. Datasets identified
    updates["datasets_identified"] = {
        "passed": has_datasets,
        "notes": f"{len(insight_types.get('dataset', []))} datasets found" if has_datasets else "Run Dataset Mapper",
    }

    # 8. Related work table
    updates["related_work_table"] = {
        "passed": source_count >= 5 and len(insights) >= 3,
        "notes": f"{source_count} sources, {len(insights)} insights" if source_count >= 5 else "Add more papers and extract insights",
    }

    # Apply updates to DB
    for check in checks:
        if check.check_key in updates:
            update = updates[check.check_key]
            check.passed = update["passed"]
            check.notes = update["notes"]
            check.auto_evaluated = True

    await db.flush()

    # Compute score
    total = len(checks)
    passed = sum(1 for c in checks if c.passed)
    score = round(passed / total * 100, 1) if total > 0 else 0.0

    blocking = [c.label for c in checks if not c.passed]

    return {
        "score": score,
        "passed": passed,
        "total": total,
        "blocking_issues": blocking,
        "details": {
            c.check_key: {"passed": c.passed, "notes": c.notes}
            for c in checks
        },
    }


async def get_readiness_overview(
    db: AsyncSession,
    session_id: uuid.UUID,
) -> dict:
    """Get current readiness state without re-evaluating."""
    checks = await initialize_checklist(db, session_id)
    total = len(checks)
    passed = sum(1 for c in checks if c.passed)
    score = round(passed / total * 100, 1) if total > 0 else 0.0

    return {
        "session_id": str(session_id),
        "score": score,
        "checks": [
            {
                "id": str(c.id),
                "check_key": c.check_key,
                "label": c.label,
                "passed": c.passed,
                "auto_evaluated": c.auto_evaluated,
                "notes": c.notes,
            }
            for c in checks
        ],
        "checks_completed": passed,
        "checks_total": total,
        "blocking_issues": [c.label for c in checks if not c.passed],
    }
