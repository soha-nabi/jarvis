import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.agents.approval_policy import ApprovalPolicy
from app.agents.time_parser import parse_due_at
from app.agents.tool_registry import ToolContext, ToolRegistry, resolve_relative_window
from app.core.exceptions import AppError, BadRequestError, ExternalServiceError
from app.core.security import AuthenticatedUser
from app.core.webhook_security import ReplayStore
from app.integrations.gemini_client import GeminiClient
from app.observability.logger import correlation_id_ctx, get_logger
from app.repositories.agent import AgentRepository
from app.schemas.agent import (
    AgentApprovalActionRequest,
    AgentExecutionRecord,
    AgentExecutionTrace,
    AgentIntentType,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentSessionRecord,
    ExecutionPlan,
    ExecutionStatus,
    ToolCallPlan,
    ToolExecutionResult,
)
from app.schemas.email import ApprovalRequestRecord
from app.services.memory_service import MemoryContextProvider

logger = get_logger("app.agents.orchestrator")
MAX_PLAN_STEPS = 6
STEP_TIMEOUT_SECONDS = 15.0
IDEMPOTENCY_TTL_SECONDS = 300


class IntentClassifier:
    """Deterministic fallback intent classifier when Gemini is unavailable."""

    def classify(self, message: str) -> list[AgentIntentType]:
        lower = message.lower()
        intents: list[AgentIntentType] = []
        if any(
            k in lower for k in ("agenda", "daily summary", "what's on my plate", "today's plan")
        ):
            intents.append("daily_agenda")
        if any(k in lower for k in ("task", "todo", "to-do", "remind", "commitment", "deadline")):
            intents.append("task")
        if any(k in lower for k in ("schedule", "calendar", "meeting", "reschedule", "book")):
            intents.append("calendar")
        if any(k in lower for k in ("email", "gmail", "inbox", "draft", "reply")):
            intents.append("email")
        if any(k in lower for k in ("search", "hackathon", "internship", "opportunity", "find")):
            intents.append("web")
        if any(k in lower for k in ("remember", "memory", "prefer", "my goal")):
            intents.append("memory")
        if not intents:
            return ["general"]
        return intents


class ExecutionPlanner:
    """Plans tool calls using Gemini structured output with deterministic fallback."""

    def __init__(
        self,
        gemini_client: GeminiClient,
        tool_registry: ToolRegistry,
        classifier: IntentClassifier | None = None,
    ) -> None:
        self._gemini = gemini_client
        self._registry = tool_registry
        self._classifier = classifier or IntentClassifier()

    async def build_plan(
        self,
        *,
        message: str,
        timezone: str,
        session_history: list[dict[str, str]],
        memories: list[dict[str, str]],
    ) -> ExecutionPlan:
        if self._gemini.is_configured:
            try:
                raw = await self._gemini.plan_agent_actions(
                    message=message,
                    timezone=timezone,
                    current_time_iso=datetime.now(UTC).isoformat(),
                    session_history=session_history,
                    memories=memories,
                    tool_catalog=self._registry.list_catalog(),
                )
                return self._parse_gemini_plan(raw)
            except (ExternalServiceError, ValueError, TypeError):
                logger.warning("agent_planner_gemini_fallback")

        return self._fallback_plan(message, timezone)

    def _parse_gemini_plan(self, raw: dict[str, Any]) -> ExecutionPlan:
        if not isinstance(raw, dict):
            raise ValueError("Malformed Gemini plan")
        needs_clarification = bool(raw.get("needs_clarification", False))
        clarifying_q = raw.get("clarifying_question")
        raw_intents = raw.get("intents") or ["general"]
        valid_intents = {
            "task",
            "calendar",
            "email",
            "web",
            "memory",
            "daily_agenda",
            "multi_intent",
            "clarification",
            "general",
        }
        intents = cast(
            list[AgentIntentType],
            [i for i in raw_intents if isinstance(i, str) and i in valid_intents] or ["general"],
        )

        steps: list[ToolCallPlan] = []
        raw_steps = raw.get("steps") or []
        if not isinstance(raw_steps, list):
            raise ValueError("Malformed steps in Gemini plan")
        for idx, step in enumerate(raw_steps[:MAX_PLAN_STEPS]):
            if not isinstance(step, dict) or not step.get("tool_name"):
                continue
            steps.append(
                ToolCallPlan(
                    step_index=idx,
                    tool_name=str(step["tool_name"]),
                    arguments=dict(step.get("arguments") or {}),
                    rationale=str(step.get("rationale") or ""),
                )
            )
        return ExecutionPlan(
            intents=intents,
            needs_clarification=needs_clarification,
            clarifying_question=str(clarifying_q) if clarifying_q else None,
            steps=steps,
        )

    def _fallback_plan(self, message: str, timezone: str) -> ExecutionPlan:
        intents = self._classifier.classify(message)
        steps: list[ToolCallPlan] = []
        lower = message.lower()

        if "daily_agenda" in intents:
            steps.append(
                ToolCallPlan(
                    step_index=len(steps),
                    tool_name="agenda.daily_summary",
                    arguments={},
                    rationale="Generate daily agenda",
                )
            )
        if "task" in intents:
            due_at = parse_due_at(message, timezone)
            task_arguments: dict[str, Any] = {
                "title": message[:120],
                "priority": "high" if "urgent" in lower or "high" in lower else "normal",
                "source": "jarvis",
            }
            if due_at is not None:
                task_arguments["due_at"] = due_at.isoformat()
            steps.append(
                ToolCallPlan(
                    step_index=len(steps),
                    tool_name="task.create",
                    arguments=task_arguments,
                    rationale="Create commitment from user request",
                )
            )
        if "calendar" in intents:
            start_dt, end_dt = resolve_relative_window(message, timezone)
            steps.append(
                ToolCallPlan(
                    step_index=len(steps),
                    tool_name="calendar.create_event",
                    arguments={
                        "title": message[:120],
                        "start_at": start_dt.isoformat(),
                        "end_at": end_dt.isoformat(),
                        "timezone": timezone,
                    },
                    rationale="Schedule calendar block",
                )
            )
        if "email" in intents and not steps:
            return ExecutionPlan(
                intents=["clarification"],
                needs_clarification=True,
                clarifying_question="Who is the recipient and what should the email say?",
                steps=[],
            )
        if "web" in intents:
            steps.append(
                ToolCallPlan(
                    step_index=len(steps),
                    tool_name="web.discover_opportunities",
                    arguments={"query": message[:200], "opportunity_type": "general"},
                    rationale="Discover web opportunities",
                )
            )
        if "memory" in intents:
            steps.append(
                ToolCallPlan(
                    step_index=len(steps),
                    tool_name="memory.create",
                    arguments={
                        "title": "User note",
                        "content": message[:500],
                        "memory_category": "preference" if "prefer" in lower else "fact",
                    },
                    rationale="Store personal memory",
                )
            )

        if not steps:
            # Nothing matched, but the message may still name a day ("ask if tomorrow
            # we have dlg"): answer with that day's agenda instead of asking again.
            resolved = parse_due_at(message, timezone)
            if resolved is not None:
                intents = ["daily_agenda"]
                steps.append(
                    ToolCallPlan(
                        step_index=0,
                        tool_name="agenda.daily_summary",
                        arguments={"date": resolved.date().isoformat()},
                        rationale="Answer a question about a named day from the agenda",
                    )
                )

        return ExecutionPlan(intents=intents, needs_clarification=False, steps=steps)


class ActionExecutor:
    """Executes validated tool plans with bounded retries, timeouts, and ApprovalPolicy."""

    def __init__(
        self,
        registry: ToolRegistry,
        approval_policy: ApprovalPolicy,
        agent_repo: AgentRepository,
        replay_store: ReplayStore,
    ) -> None:
        self._registry = registry
        self._policy = approval_policy
        self._repo = agent_repo
        self._replay = replay_store

    async def execute_plan(
        self,
        plan: ExecutionPlan,
        ctx: ToolContext,
        *,
        execution_id: UUID,
    ) -> tuple[list[ToolExecutionResult], list[ApprovalRequestRecord]]:
        outcomes: list[ToolExecutionResult] = []
        pending_approvals: list[ApprovalRequestRecord] = []

        for step in plan.steps[:MAX_PLAN_STEPS]:
            try:
                tool = self._registry.get(step.tool_name)
            except BadRequestError as exc:
                outcomes.append(
                    ToolExecutionResult(
                        step_index=step.step_index,
                        tool_name=step.tool_name,
                        status="failed",
                        summary=exc.message,
                        error=exc.message,
                    )
                )
                continue

            try:
                validated_args = tool.args_schema.model_validate(step.arguments)
            except ValidationError as exc:
                outcomes.append(
                    ToolExecutionResult(
                        step_index=step.step_index,
                        tool_name=step.tool_name,
                        status="failed",
                        summary="Invalid tool arguments rejected.",
                        error=str(exc.errors()[0].get("msg", "validation error")),
                    )
                )
                continue

            # Independent approval enforcement
            decision = self._policy.evaluate(tool.name)
            if decision.requires_approval:
                approval = await self._repo.create_approval_for_user(
                    {
                        "action_type": decision.action_type,
                        "title": f"Approve {tool.name}",
                        "summary": decision.reason,
                        "payload": {
                            "tool_name": tool.name,
                            "arguments": validated_args.model_dump(mode="json"),
                            "execution_id": str(execution_id),
                        },
                        "status": "pending",
                    },
                    ctx.user,
                    ctx.user_jwt,
                )
                pending_approvals.append(approval)
                outcomes.append(
                    ToolExecutionResult(
                        step_index=step.step_index,
                        tool_name=tool.name,
                        status="pending_approval",
                        summary=f"Action '{tool.name}' queued for explicit user approval.",
                        approval_id=approval.id,
                    )
                )
                continue

            # Idempotency for side-effecting steps
            if tool.side_effecting:
                step_key = (
                    f"agent_step:{ctx.user.user_id}:{execution_id}:{step.step_index}:{tool.name}"
                )
                if self._replay.seen_or_record(step_key, IDEMPOTENCY_TTL_SECONDS):
                    outcomes.append(
                        ToolExecutionResult(
                            step_index=step.step_index,
                            tool_name=tool.name,
                            status="skipped",
                            summary="Duplicate step execution prevented.",
                        )
                    )
                    continue

            # Execute with bounded timeout + 1 retry on transient ExternalServiceError
            outcome_result = await self._run_with_retry(
                tool.handler, validated_args, ctx, tool.name, step.step_index
            )
            outcomes.append(outcome_result)

            if outcome_result.approval_id is not None:
                try:
                    approval_rec = await self._repo.get_approval_for_user(
                        outcome_result.approval_id, ctx.user, ctx.user_jwt
                    )
                    pending_approvals.append(approval_rec)
                except Exception:
                    logger.warning(
                        "agent_approval_fetch_failed",
                        extra={"approval_id": str(outcome_result.approval_id)},
                    )

        return outcomes, pending_approvals

    async def _run_with_retry(
        self,
        handler: Any,
        validated_args: Any,
        ctx: ToolContext,
        tool_name: str,
        step_index: int,
    ) -> ToolExecutionResult:
        last_err: str | None = None
        for attempt in range(2):
            try:
                res = await asyncio.wait_for(
                    handler(validated_args, ctx),
                    timeout=STEP_TIMEOUT_SECONDS,
                )
                return ToolExecutionResult(
                    step_index=step_index,
                    tool_name=tool_name,
                    status=res.status,
                    summary=res.summary,
                    data=res.data,
                    approval_id=res.approval_id,
                )
            except (TimeoutError, ExternalServiceError) as exc:
                last_err = str(exc) or type(exc).__name__
                if attempt == 0:
                    await asyncio.sleep(0.05)
                    continue
            except AppError as exc:
                return ToolExecutionResult(
                    step_index=step_index,
                    tool_name=tool_name,
                    status="failed",
                    summary=f"{tool_name} failed: {exc.message}",
                    error=exc.message,
                )
        return ToolExecutionResult(
            step_index=step_index,
            tool_name=tool_name,
            status="failed",
            summary=f"{tool_name} failed after retry: {last_err}",
            error=last_err,
        )


class AgentOrchestrator:
    """Central JARVIS AI Agent Orchestration & Decision Engine."""

    def __init__(
        self,
        *,
        planner: ExecutionPlanner,
        executor: ActionExecutor,
        memory_provider: MemoryContextProvider,
        agent_repo: AgentRepository,
        replay_store: ReplayStore,
    ) -> None:
        self._planner = planner
        self._executor = executor
        self._memory = memory_provider
        self._repo = agent_repo
        self._replay = replay_store

    async def handle_message(
        self,
        request: AgentMessageRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> AgentMessageResponse:
        started = time.perf_counter()
        if request.idempotency_key:
            req_key = f"agent_msg:{user.user_id}:{request.idempotency_key.strip()}"
            if self._replay.seen_or_record(req_key, IDEMPOTENCY_TTL_SECONDS):
                raise BadRequestError("Duplicate agent message request")

        session = await self._repo.get_or_create_session(
            request.session_id, user, timezone=request.timezone, user_jwt=user_jwt
        )
        execution_id = uuid4()

        # 1. Retrieve relevant personal memories before planning
        mem_ctx = await self._memory.get_relevant_context(user, user_jwt, request.message, limit=5)
        memories_payload = [
            {
                "title": m.memory.title,
                "content": m.memory.content[:300],
                "category": m.memory.memory_category,
            }
            for m in mem_ctx.memories
        ]
        history_payload = [
            {"role": m.role, "content": m.content[:300]} for m in session.messages[-6:]
        ]

        # 2. Classify intent and build execution plan
        plan = await self._planner.build_plan(
            message=request.message,
            timezone=request.timezone,
            session_history=history_payload,
            memories=memories_payload,
        )

        plan = self._fill_resolved_times(plan, request.message, request.timezone)

        # Never ask the same question twice in one conversation: if the planner
        # repeats itself (or stalls with no steps again), act with the
        # deterministic plan instead of stalling.
        pending_question = (
            plan.clarifying_question
            or "Could you share a bit more detail so I can help with that?"
        )
        if plan.needs_clarification or not plan.steps:
            asked_before = any(
                turn.get("content", "").strip() == pending_question.strip()
                for turn in history_payload
            )
            if asked_before:
                logger.info("agent_clarification_repeat_suppressed")
                plan = self._fill_resolved_times(
                    self._planner._fallback_plan(request.message, request.timezone),  # noqa: SLF001
                    request.message,
                    request.timezone,
                )

        # 3. Clarification gate
        if plan.needs_clarification or not plan.steps:
            question = (
                plan.clarifying_question
                or "Could you share a bit more detail so I can help with that?"
            )
            status: ExecutionStatus = (
                "awaiting_clarification" if plan.needs_clarification else "completed"
            )
            outcomes: list[ToolExecutionResult] = []
            pending_approvals: list[ApprovalRequestRecord] = []
            reply = question
        else:
            # 4. Execute validated plan
            ctx = ToolContext(user=user, user_jwt=user_jwt, timezone=request.timezone)
            outcomes, pending_approvals = await self._executor.execute_plan(
                plan, ctx, execution_id=execution_id
            )
            status, reply = self._summarize_outcomes(outcomes)

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        trace = AgentExecutionTrace(
            correlation_id=correlation_id_ctx.get(),
            session_id=session.session_id,
            execution_id=execution_id,
            memory_hits_used=len(mem_ctx.memories),
            steps_planned=len(plan.steps),
            steps_executed=len(outcomes),
            duration_ms=duration_ms,
            step_statuses=[f"{o.tool_name}:{o.status}" for o in outcomes],
        )

        exec_record = AgentExecutionRecord(
            execution_id=execution_id,
            session_id=session.session_id,
            owner_id=user.user_id,
            status=status,
            plan=plan,
            outcomes=outcomes,
            pending_approval_ids=[a.id for a in pending_approvals],
            reply=reply,
            created_at=datetime.now(UTC).isoformat(),
        )
        await self._repo.save_execution(exec_record, user_jwt)
        await self._repo.append_session_turn(
            session.session_id,
            user,
            user_message=request.message,
            assistant_reply=reply,
            execution_id=execution_id,
            outcomes=outcomes,
            user_jwt=user_jwt,
        )
        await self._repo.log_activity_for_user(
            f"JARVIS orchestration ({status})",
            reply,
            user,
            user_jwt,
        )

        logger.info(
            "agent_execution_completed",
            extra={
                "execution_id": str(execution_id),
                "status": status,
                "steps_executed": len(outcomes),
                "duration_ms": duration_ms,
            },
        )

        return AgentMessageResponse(
            session_id=session.session_id,
            execution_id=execution_id,
            status=status,
            reply=reply,
            needs_clarification=plan.needs_clarification,
            clarifying_question=plan.clarifying_question,
            plan=plan,
            outcomes=outcomes,
            pending_approvals=pending_approvals,
            trace=trace,
        )

    @staticmethod
    def _fill_resolved_times(plan: ExecutionPlan, message: str, timezone: str) -> ExecutionPlan:
        """Fill in dates the planner left out but the message clearly stated."""
        due_at = parse_due_at(message, timezone)
        if due_at is None:
            return plan
        changed = False
        steps: list[ToolCallPlan] = []
        for step in plan.steps:
            arguments = dict(step.arguments)
            if step.tool_name == "task.create" and not arguments.get("due_at"):
                arguments["due_at"] = due_at.isoformat()
                changed = True
            if step.tool_name == "calendar.create_event":
                if not arguments.get("start_at"):
                    arguments["start_at"] = due_at.isoformat()
                    changed = True
                if not arguments.get("end_at"):
                    arguments["end_at"] = (due_at + timedelta(hours=1)).isoformat()
                    changed = True
            steps.append(step.model_copy(update={"arguments": arguments}))
        return plan.model_copy(update={"steps": steps}) if changed else plan

    def _summarize_outcomes(
        self, outcomes: list[ToolExecutionResult]
    ) -> tuple[ExecutionStatus, str]:
        if not outcomes:
            return "completed", "No actions were required."
        statuses = {o.status for o in outcomes}
        lines = [o.summary for o in outcomes]
        if "pending_approval" in statuses and "succeeded" not in statuses:
            return "awaiting_approval", " ".join(lines)
        if "failed" in statuses and "succeeded" in statuses:
            return "partial_failure", " ".join(lines)
        if statuses == {"failed"}:
            return "failed", " ".join(lines)
        if "pending_approval" in statuses:
            return "awaiting_approval", " ".join(lines)
        return "completed", " ".join(lines)

    async def list_sessions(
        self, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> list[AgentSessionRecord]:
        return await self._repo.list_sessions_for_user(user, user_jwt)

    async def get_session(
        self, session_id: UUID, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> AgentSessionRecord:
        return await self._repo.get_session_for_user(session_id, user, user_jwt)

    async def rename_session(
        self, session_id: UUID, title: str, user: AuthenticatedUser, user_jwt: str
    ) -> AgentSessionRecord:
        return await self._repo.rename_session_for_user(session_id, title, user, user_jwt)

    async def delete_session(
        self, session_id: UUID, user: AuthenticatedUser, user_jwt: str
    ) -> None:
        await self._repo.delete_session_for_user(session_id, user, user_jwt)

    async def get_execution(
        self, execution_id: UUID, user: AuthenticatedUser, user_jwt: str | None = None
    ) -> AgentExecutionRecord:
        return await self._repo.get_execution_for_user(execution_id, user, user_jwt)

    async def list_pending_approvals(
        self, user: AuthenticatedUser, user_jwt: str
    ) -> list[ApprovalRequestRecord]:
        return await self._repo.list_pending_approvals_for_user(user, user_jwt)

    async def decide_approval(
        self,
        approval_id: UUID,
        data: AgentApprovalActionRequest,
        user: AuthenticatedUser,
        user_jwt: str,
    ) -> ApprovalRequestRecord:
        approval = await self._repo.get_approval_for_user(approval_id, user, user_jwt)
        if approval.status in ("executed", "rejected"):
            raise BadRequestError(f"Approval has already been {approval.status}")
        now = datetime.now(UTC).isoformat()
        new_status = "approved" if data.decision == "approve" else "rejected"
        return await self._repo.update_approval_for_user(
            approval_id,
            {"status": new_status, "decided_at": now},
            user,
            user_jwt,
        )
