# PaperLab Backend Coding Conventions

This document defines backend-only coding standards for `paperlab-backend`.

## Core Principles

- Prioritize readability and explicit behavior.
- Keep API contracts stable and documented.
- Prefer deterministic fallbacks over brittle AI-only logic.
- Never swallow exceptions silently.
- Keep the backend standalone and UI-agnostic.

## Dependency and Version Policy

- Use the latest stable, compatible versions of backend tech stack dependencies.
- Prefer compatibility-safe upgrades over pinning old versions indefinitely.
- Pin versions in `requirements.txt` for reproducibility after validation.
- When upgrading major versions, verify FastAPI/Pydantic/OpenAI client compatibility and run the full test suite.
- Remove deprecated libraries promptly and migrate to maintained alternatives.

## Clean Code Guardrails

- Keep functions focused and small; split functions that mix multiple responsibilities.
- Prefer clear names over abbreviations and hidden behavior.
- Avoid deep nesting when guard clauses can simplify control flow.
- Remove dead code, commented-out blocks, and unused helpers in the same PR.
- When similar logic appears in multiple places, extract a shared utility.

## Production Readiness Rules

- Any behavior-changing backend PR must include a rollback path in the PR description.
- Use backward-compatible API changes by default; avoid breaking response contracts.
- Keep development-only shortcuts and debugging code out of production routes.
- Gate risky features behind explicit configuration or feature flags where feasible.

## Security Baseline

- Follow OWASP API Security principles for input validation, authorization boundaries, and error handling.
- Never trust uploaded file names or metadata; validate file size/type before processing.
- Apply strict limits to upload size, page count, and expensive processing options.
- Keep CORS configuration explicit for production deployments; do not use wildcard origins in production.
- Never expose stack traces or provider internals in client-facing error payloads.

## Error Handling and Reliability

- Use consistent error categories: validation, provider, storage, internal.
- Set explicit timeouts and bounded retries for external provider calls.
- Ensure retries are safe and do not create duplicated side effects.
- Preserve idempotent behavior for status/read endpoints.

## Observability and Operations

- Use structured logs with stable keys for stage, job ID, and error class.
- Emit lifecycle logs for job start, stage transitions, completion, and failure.
- Include correlation/job IDs in logs and API responses where applicable.
- Add basic operational metrics for throughput, latency, and failure rates.

## CI Quality Gates

- CI must pass linting, type checks, and tests before merge.
- Dependency vulnerability scans must pass or be explicitly triaged.
- No direct merge on failing CI checks.

## Python Standards

- Python 3.10+.
- Style: Black defaults (88 chars).
- Linting: Ruff.
- Type hints required on all function signatures.
- Public functions and classes must include docstrings.

## Naming

- Variables/functions/modules: `snake_case`
- Classes: `PascalCase`
- Constants: `UPPER_SNAKE_CASE`
- Private helpers: `_leading_underscore`

## Imports

Group imports in this order with blank lines:

1. Standard library
2. Third-party
3. Local `app.*`

## API Design

- Keep endpoints under `/api/*` except utility roots like `/`, `/docs`, `/openapi.json`.
- Use semantic HTTP verbs.
- Return JSON for all non-file responses.
- Use explicit status codes (`400`, `404`, `422`, `500`) for failures.
- Keep response fields stable once consumed by clients.

## Async and I/O

- Use `async def` for I/O-bound flows (network, external APIs, websocket updates).
- Use sync functions for CPU-heavy parsing/rendering unless profiled otherwise.
- Do not block the event loop with long synchronous operations in async routes.

## Pipeline and Agent Rules

- Preserve stage boundaries: ingestion, mapping, diagram generation, visual rendering, LaTeX writing, assembly.
- Every stage should fail with contextual, actionable errors.
- Fallback order must be explicit and logged.
- Local heuristic fallback must remain functional without API keys.

## Models and Validation

- Use Pydantic models for all cross-stage contracts.
- Add `Field` descriptions for request/response-facing fields.
- Use validators for coercion/normalization where needed.

## Filesystem and Artifacts

- Write generated artifacts only under configured output directories.
- Never hardcode machine-specific absolute paths.
- Use `pathlib.Path` for path operations.
- Ensure file writes are UTF-8 for text artifacts.

## Logging and Observability

- Log stage transitions and key counters.
- Log provider fallback transitions at `INFO` or `WARNING` level.
- Include job IDs in pipeline logs where possible.
- Do not log secrets, API keys, or full sensitive payloads.

## Security and Config

- Read configuration from environment variables.
- Keep `.env` out of source control.
- Treat uploaded files as untrusted input.
- Validate file presence and basic constraints before processing.

## Testing

- Use pytest for backend tests.
- Name tests as `test_<module>.py`.
- Focus tests on pipeline orchestration, endpoint behavior, and fallback resilience.
- Avoid tests that rely on local machine paths or external credentials.

## Git and PR Hygiene

- Use conventional commit messages (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`).
- Keep PRs focused and small.
- Update README/API docs when changing endpoint behavior.
- Do not commit generated output artifacts.
