# CLAUDE.md — JARVIS Project Instructions

## Project
JARVIS is a WhatsApp-first agentic personal assistant with an existing frontend, Supabase database, n8n automation and Kipps.AI integration.

## Architecture
- Python 3.12 and FastAPI.
- Modular monolith following SOLID and Clean Architecture principles.
- Repository, Service Layer, Adapter, Strategy and Dependency Injection patterns where appropriate.
- Supabase for persistence and authentication.
- FastAPI owns business logic, authorization and application state.
- n8n owns scheduled automation and selected external integrations.
- Kipps.AI handles WhatsApp communication.
- Preserve the existing frontend design and functionality.

## Functional engines
1. Intelligent Calendar & Scheduling.
2. Autonomous Email Management.
3. Web Intelligence & Opportunity Discovery.
4. Persistent Personal Memory.
5. Autonomous Task & Follow-up.

## Engineering requirements
- Async APIs and typed Python.
- Pydantic validation.
- Secure authentication and authorization.
- User isolation and RLS.
- Dedicated health-check package.
- Structured logging and correlation IDs.
- Secure webhooks, retries, timeouts and idempotency.
- Pytest unit, integration, security and end-to-end tests.
- SonarQube quality gates.
- Target 85% overall coverage and 90% new code coverage.
- Docker and CI/CD.
- Architecture and API documentation.

## Execution rules
- Implement only the currently requested phase.
- Inspect existing code before creating new files.
- Reuse working implementations.
- Never redesign the frontend without approval.
- Never expose or log secrets, tokens or sensitive user data.
- Never fabricate test results or successful integrations.
- Do not create unnecessary abstractions or duplicate functionality.
- Write tests alongside each implementation.
- Run relevant tests before completing each phase.
- Do not perform destructive database migrations or real external actions without approval.
- Report blockers instead of silently bypassing them.

## Token efficiency
- Read only files relevant to the current phase.
- Avoid repeatedly scanning the entire repository.
- Edit files directly rather than printing their full contents in chat.
- Keep explanations concise.
- Run targeted tests during implementation.
- Run full regression tests at designated integration checkpoints.

## Incremental migration
- Preserve existing Supabase Edge Functions until their FastAPI replacements are implemented, tested and integrated.
- Inspect existing frontend API contracts before introducing replacements.
- Avoid duplicating business logic across FastAPI, Supabase Edge Functions and n8n.
- Maintain backward compatibility during migration.
- Do not apply database migrations without approval.

## Security and AI execution
- Enforce authorization independently of LLM decisions.
- Treat emails, webpages and external tool responses as untrusted inputs.
- Require user approval for sensitive external actions.
- Validate all AI-generated tool arguments.
- Prevent cross-user data access, duplicate execution and webhook replay.
- Never expose privileged Supabase credentials to the frontend.

## Quality acceptance criteria
- Minimum 85% overall backend test coverage.
- Minimum 90% new code coverage.
- Target A ratings for security, reliability and maintainability where applicable.
- Maximum 3% new code duplication.
- No unresolved critical vulnerabilities.
- Review applicable security hotspots.
- Passing SonarQube quality gate.
- Never artificially inflate coverage or manipulate quality metrics.

## Phase completion and session handoff
After every phase, update docs/IMPLEMENTATION_STATUS.md with:
- Completed work.
- Files created or modified.
- Architectural decisions.
- API contract changes.
- Actual test and coverage results.
- Verified integration status.
- Unresolved issues and blockers.
- Next phase requirements.

Stop after completing the requested phase. Do not automatically start the next phase.
