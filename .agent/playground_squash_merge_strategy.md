# Playground Squash Merge Strategy

Date: 2026-03-11
Source branch: `integration/playground-restructure`
Target branch: `main`

## Goal
Merge staged Playground integration cleanly into `main` while preserving traceability and minimizing noisy history.

## Pre-Merge Gates
1. Ensure branch is up to date:
- `git fetch origin`
- `git checkout integration/playground-restructure`
- `git rebase origin/main`

2. Re-run required checks:
- `alembic upgrade head`
- `python -m unittest tests.test_playground_tools_validation tests.test_playground_tools_api tests.test_playground_tools_db_integration -v`
- Manual smoke calls on `/api/playground/*` key endpoints

3. Confirm snapshot decommissioning:
- No runtime imports should reference `playground_snapshot`.

## Squash Merge Steps
1. Open PR from `integration/playground-restructure` to `main`.
2. Use **Squash and merge** with a structured message, for example:
- Title: `feat: integrate staged playground backend vertical slice`
- Body sections:
  - Added playground schemas/services/router
  - Added staged migrations (`20260311_03`, `20260311_04`)
  - Added provider discovery + tool run tracking
  - Added validation/api/db integration tests
  - Removed `playground_snapshot/**` after staged migration completion

## Post-Merge Steps
1. Pull updated `main` locally.
2. Re-run smoke checks on merged `main`.
3. Optionally tag merge milestone:
- `git tag playground-integration-2026-03-11`
- `git push origin playground-integration-2026-03-11`

## Rollback Plan
- If issue appears immediately post-merge, revert the squash commit on `main`.
- Investigate in integration branch and re-open a follow-up PR with scoped fix.
