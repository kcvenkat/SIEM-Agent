from dataclasses import dataclass
from enum import Enum
from typing import Callable


class PermissionLevel(str, Enum):
    AUTO = "auto"
    CONFIRM = "confirm"
    DENY = "deny"


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    reason: str | None = None


def check_permission(
    tool_name: str,
    permission: PermissionLevel,
    confirmation: Callable[[str], bool] | None = None,
) -> PermissionDecision:
    if permission is PermissionLevel.AUTO:
        return PermissionDecision(True)
    if permission is PermissionLevel.DENY:
        return PermissionDecision(False, f"Permission denied for tool '{tool_name}'.")
    if confirmation is None:
        return PermissionDecision(
            False,
            f"Confirmation is required to use tool '{tool_name}', but no confirmation handler is available.",
        )
    try:
        allowed = confirmation(
            f"I need your permission to use '{tool_name}'. May I proceed?"
        )
    except Exception as exc:
        return PermissionDecision(
            False,
            f"Confirmation failed for tool '{tool_name}': {exc}",
        )
    if allowed:
        return PermissionDecision(True)
    return PermissionDecision(False, f"User denied tool '{tool_name}'.")