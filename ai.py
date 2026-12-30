import json
import logging
import os
from pathlib import Path
from typing import Any, Callable
try:
    from LUCY.tools.detection import get_available_fields
except ImportError:
    from tools.detection import get_available_fields
from dotenv import load_dotenv
from litellm import completion

try:
    from LUCY.config import DEFAULT_MODEL, MAX_AGENT_STEPS
    from LUCY.security.permissions import PermissionLevel, check_permission
    from LUCY.tools.registry import Tool, ToolRegistry, create_default_registry
except ImportError:
    from config import DEFAULT_MODEL, MAX_AGENT_STEPS
    from security.permissions import PermissionLevel, check_permission
    from tools.registry import Tool, ToolRegistry, create_default_registry


logger = logging.getLogger(__name__)


class LucyAgent:
    def __init__(
        self,
        model: str | None = None,
        registry: ToolRegistry | None = None,
        model_callable: Callable[..., Any] | None = None,
        confirmation: Callable[[str], bool] | None = None,
        max_steps: int = MAX_AGENT_STEPS,
        tool_event_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        lucy_dir = Path(__file__).resolve().parent
        load_dotenv(lucy_dir / ".env")
        load_dotenv(lucy_dir.parent / ".env")
        self.model = model or os.getenv("LUCY_MODEL", DEFAULT_MODEL)
        self.max_steps = max_steps
        self.model_callable = model_callable or completion
        self.confirmation = confirmation
        self.tool_event_callback = tool_event_callback
        self.tool_events: list[dict[str, Any]] = []
        self.registry = registry or create_default_registry()
        self.conversation: list[dict[str, Any]] = [
            {"role": "system", "content": self._load_system_prompt()},
            {"role": "system", "content": self._load_wazuh_prompt()}
        ]

    def _load_system_prompt(self) -> str:
        path = Path(__file__).resolve().parent / "system_prompt.txt"
        if not path.exists():
            raise FileNotFoundError(f"system_prompt.txt is missing at: {path}")
        return path.read_text(encoding="utf-8")
    def _load_wazuh_prompt(self) -> str:
        fields = get_available_fields()
        return (
        "\n\nAVAILABLE WAZUH FIELDS:\n"
        + "\n".join(fields)
        )

    def clear_tool_events(self) -> None:
        self.tool_events = []

    def _emit_tool_event(self, event: dict[str, Any]) -> None:
        self.tool_events.append(event)
        if self.tool_event_callback is not None:
            self.tool_event_callback(event)

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        if hasattr(value, "model_dump"):
            return value.model_dump(exclude_none=True)
        if hasattr(value, "dict"):
            return value.dict(exclude_none=True)
        return dict(value)

    def _normalize_tool_calls(self, message: Any) -> list[dict[str, Any]]:
        message_dict = self._as_dict(message)
        result: list[dict[str, Any]] = []
        for raw_call in message_dict.get("tool_calls") or []:
            call = self._as_dict(raw_call)
            function = call.get("function") or {}
            if not isinstance(function, dict):
                function = self._as_dict(function)
            result.append({
                "id": str(call.get("id") or ""),
                "type": "function",
                "function": {
                    "name": function.get("name") or "",
                    "arguments": function.get("arguments") or "{}",
                },
            })
        return result

    @staticmethod
    def _parse_arguments(raw_arguments: Any) -> dict[str, Any] | None:
        if isinstance(raw_arguments, dict):
            return raw_arguments
        if not isinstance(raw_arguments, str):
            return None
        try:
            parsed = json.loads(raw_arguments)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None

    def process(self, user_input: str) -> str:
        self.clear_tool_events()
        self.conversation.append({"role": "user", "content": user_input})

        for step in range(1, self.max_steps + 1):
            try:
                response = self.model_callable(
                    model=self.model,
                    messages=self.conversation,
                    tools=self.registry.definitions(),
                    tool_choice="auto",
                )
            except Exception as exc:
                logger.exception("LiteLLM model request failed")
                error = f"Model request failed: {exc}"
                self.conversation.append({"role": "assistant", "content": error})
                return error

            try:
                response_dict = self._as_dict(response)
                choice = response_dict["choices"][0]
                choice_dict = self._as_dict(choice)
                message = choice_dict["message"]
            except (AttributeError, IndexError, KeyError, TypeError) as exc:
                error = f"Unexpected model response format: {exc}"
                logger.error(error)
                self.conversation.append({"role": "assistant", "content": error})
                return error

            message_dict = self._as_dict(message)
            tool_calls = self._normalize_tool_calls(message)

            if tool_calls:
                self.conversation.append({
                    "role": "assistant",
                    "content": message_dict.get("content"),
                    "tool_calls": tool_calls,
                })
                for tool_call in tool_calls:
                    tool_call_id = tool_call["id"]
                    function = tool_call["function"]
                    tool_name = function["name"]
                    tool = self.registry.get(tool_name)

                    arguments = self._parse_arguments(function["arguments"])
                    self._emit_tool_event({
                        "type": "tool_requested",
                        "tool": tool_name,
                        "arguments": arguments,
                    })

                    if tool is None:
                        result = {
                            "success": False,
                            "data": None,
                            "error": f"Unknown tool '{tool_name}'.",
                        }
                    else:
                        if arguments is None:
                            result = {
                                "success": False,
                                "data": None,
                                "error": "Malformed tool arguments: expected valid JSON object.",
                            }
                        else:
                            decision = PermissionLevel.AUTO
                            if tool.permission is not PermissionLevel.AUTO:
                                decision = check_permission(
                                    tool_name,
                                    tool.permission,
                                    self.confirmation,
                                )
                            if tool.permission is PermissionLevel.AUTO:
                                result = self._execute_tool(tool_name, tool, arguments)
                            elif decision.allowed:
                                result = self._execute_tool(tool_name, tool, arguments)
                            else:
                                result = {
                                    "success": False,
                                    "data": None,
                                    "error": decision.reason,
                                }

                    self._emit_tool_event({
                        "type": "tool_result",
                        "tool": tool_name,
                        "arguments": arguments,
                        "result": result,
                    })

                    self.conversation.append({
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "name": tool_name,
                        "content": json.dumps(result, ensure_ascii=False),
                    })
                continue

            content = message_dict.get("content")
            final_response = str(content).strip() if content is not None else ""
            self.conversation.append({"role": "assistant", "content": final_response})
            return final_response or "The model returned an empty response."

        return f"Stopped safely after reaching the maximum of {self.max_steps} agent steps."

    def _execute_tool(
        self,
        tool_name: str,
        tool: Tool,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            result = tool.implementation(**arguments)
            if not isinstance(result, dict):
                return {
                    "success": False,
                    "data": None,
                    "error": f"Tool '{tool_name}' returned an invalid result.",
                }
            return result
        except TypeError as exc:
            return {
                "success": False,
                "data": None,
                "error": f"Malformed arguments for '{tool_name}': {exc}",
            }
        except Exception as exc:
            logger.exception("Tool '%s' failed", tool_name)
            return {
                "success": False,
                "data": None,
                "error": f"Tool '{tool_name}' failed: {exc}",
            }


AI = LucyAgent
