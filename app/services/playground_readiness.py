"""Staged readiness evaluator for playground sessions."""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlaygroundChatMessage, PlaygroundReadinessCheck, PlaygroundSession, PlaygroundSource
from app.schemas.readiness import ReadinessCheckResponse, ReadinessOverview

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


async def evaluate_readiness(session: AsyncSession, session_id: str) -> ReadinessOverview:
    sess = await session.get(PlaygroundSession, session_id)
    if sess is None:
        raise ValueError(f"Playground session not found: {session_id}")

    source_count = (
        await session.execute(select(func.count(PlaygroundSource.id)).where(PlaygroundSource.session_id == session_id))
    ).scalar() or 0
    msg_count = (
        await session.execute(select(func.count(PlaygroundChatMessage.id)).where(PlaygroundChatMessage.session_id == session_id))
    ).scalar() or 0

    checks_map: dict[str, tuple[bool, str]] = {
        "problem_statement": (bool((sess.idea_raw or "").strip()) or bool((sess.idea_refined or "").strip()), "Idea statement present"),
        "papers_reviewed": (source_count >= 8, f"{source_count}/8 papers added"),
        "novelty_claim": (bool((sess.idea_refined or "").strip()), "Refined statement available"),
        "limitations_documented": (msg_count >= 4, "Discuss limitations in chat history"),
        "evaluation_plan": (msg_count >= 6, "Evaluation discussion detected via activity"),
        "methodology_defined": (bool((sess.idea_refined or "").strip()) or msg_count >= 4, "Method details inferred from session activity"),
        "datasets_identified": (msg_count >= 6, "Dataset discussion inferred from session activity"),
        "related_work_table": (source_count >= 5, f"{source_count} sources available"),
    }

    await session.execute(delete(PlaygroundReadinessCheck).where(PlaygroundReadinessCheck.session_id == session_id))

    out_checks: list[ReadinessCheckResponse] = []
    for key, label in DEFAULT_CHECKS:
        passed, notes = checks_map.get(key, (False, "Not evaluated"))
        row = PlaygroundReadinessCheck(
            session_id=session_id,
            check_key=key,
            label=label,
            passed=bool(passed),
            auto_evaluated=True,
            notes=notes,
        )
        session.add(row)
        await session.flush()
        out_checks.append(ReadinessCheckResponse.model_validate(row))

    await session.commit()

    checks_total = len(out_checks)
    checks_completed = sum(1 for c in out_checks if c.passed)
    score = round((checks_completed / checks_total) * 100, 1) if checks_total else 0.0
    blocking = [c.label for c in out_checks if not c.passed]

    return ReadinessOverview(
        session_id=session_id,
        score=score,
        checks=out_checks,
        checks_completed=checks_completed,
        checks_total=checks_total,
        blocking_issues=blocking,
    )


async def get_readiness(session: AsyncSession, session_id: str) -> ReadinessOverview:
    rows = (
        await session.execute(
            select(PlaygroundReadinessCheck)
            .where(PlaygroundReadinessCheck.session_id == session_id)
            .order_by(PlaygroundReadinessCheck.check_key.asc())
        )
    ).scalars().all()

    if not rows:
        return await evaluate_readiness(session, session_id)

    checks = [ReadinessCheckResponse.model_validate(row) for row in rows]
    checks_total = len(checks)
    checks_completed = sum(1 for c in checks if c.passed)
    score = round((checks_completed / checks_total) * 100, 1) if checks_total else 0.0
    blocking = [c.label for c in checks if not c.passed]

    return ReadinessOverview(
        session_id=session_id,
        score=score,
        checks=checks,
        checks_completed=checks_completed,
        checks_total=checks_total,
        blocking_issues=blocking,
    )
