from dataclasses import dataclass


@dataclass(frozen=True)
class ApprovalDecision:
    requires_approval: bool
    action_type: str
    reason: str


class ApprovalPolicy:
    """Enforces approval requirements independently of LLM/planner decisions."""

    _HIGH_RISK_TOOLS: dict[str, tuple[str, str]] = {
        "email.send_approved_draft": (
            "send_email",
            "Sending an email requires explicit user approval.",
        ),
        "task.delete": (
            "delete_commitment",
            "Deleting a commitment requires explicit user approval.",
        ),
        "calendar.delete_event": (
            "delete_calendar_event",
            "Deleting a calendar event requires explicit user approval.",
        ),
    }

    def evaluate(self, tool_name: str) -> ApprovalDecision:
        if tool_name in self._HIGH_RISK_TOOLS:
            action_type, reason = self._HIGH_RISK_TOOLS[tool_name]
            return ApprovalDecision(
                requires_approval=True,
                action_type=action_type,
                reason=reason,
            )
        return ApprovalDecision(
            requires_approval=False,
            action_type="none",
            reason="Low-risk or draft-only action",
        )
