from dataclasses import dataclass
from typing import Any, Callable

try:
    from LUCY.security.permissions import PermissionLevel
except ImportError:
    from security.permissions import PermissionLevel

ToolImplementation = Callable[..., dict[str, Any]]

@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    implementation: ToolImplementation
    permission: PermissionLevel = PermissionLevel.AUTO

    def definition(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def definitions(self) -> list[dict[str, Any]]:
        return [tool.definition() for tool in self._tools.values()]


def create_default_registry() -> ToolRegistry:
    try:
        from LUCY.tools.filesystem import (
            DELETE_ALL_FILES_TOOL,
            DELETE_FILE_TOOL,
            OPEN_FILE_TOOL,
            READ_FILE_TOOL,
            WRITE_FILE_TOOL,
        )
        from LUCY.tools.execution import RUN_PYTHON_TOOL
        from LUCY.tools.detection import CREATE_RULE_TOOL
        from LUCY.tools.query import QUERY_TELEMETRY_TOOL
    except ImportError:
        from tools.filesystem import (
            DELETE_ALL_FILES_TOOL,
            DELETE_FILE_TOOL,
            OPEN_FILE_TOOL,
            READ_FILE_TOOL,
            WRITE_FILE_TOOL,
        )
        from tools.execution import RUN_PYTHON_TOOL
        from tools.detection import CREATE_RULE_TOOL
        from tools.query import QUERY_TELEMETRY_TOOL

    registry = ToolRegistry()
    for tool in (
        READ_FILE_TOOL,
        WRITE_FILE_TOOL,
        OPEN_FILE_TOOL,
        DELETE_FILE_TOOL,
        DELETE_ALL_FILES_TOOL,
        RUN_PYTHON_TOOL,
        CREATE_RULE_TOOL,
        QUERY_TELEMETRY_TOOL,
    ):
        registry.register(tool)
    return registry