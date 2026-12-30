import subprocess
import shlex
import sys
from pathlib import Path
from typing import Any

from LUCY.config import TOOL_EXECUTION_TIMEOUT
from LUCY.security.permissions import PermissionLevel
from LUCY.tools.filesystem import creations_directory
from LUCY.tools.registry import Tool


def _terminal_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _open_terminal(shell_command: str) -> None:
    if sys.platform == "darwin":
        script = (
            'tell application "Terminal"\n'
            'activate\n'
            f'do script "{_terminal_escape(shell_command)}"\n'
            'end tell'
        )
        subprocess.run(["osascript", "-e", script], check=True)
        return

    if sys.platform.startswith("linux"):
        subprocess.run(
            ["x-terminal-emulator", "-e", "bash", "-lc", shell_command],
            check=False,
        )
        return

    if sys.platform.startswith("win"):
        subprocess.Popen(
            ["cmd.exe", "/d", "/k", shell_command],
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
        return

    raise RuntimeError(f"Unsupported platform for Terminal launching: {sys.platform}")


def run_python(filename: str, timeout: int = 30) -> dict[str, Any]:
    path = (creations_directory() / Path(filename).name).resolve()
    if not path.is_file():
        return {"success": False, "data": None, "error": f"File '{filename}' does not exist."}
    if path.suffix.lower() != ".py":
        return {"success": False, "data": None, "error": f"File '{filename}' is not a Python file."}

    shell_command = (
        f"cd {shlex.quote(str(creations_directory()))} && "
        f"{shlex.quote(sys.executable)} -u {shlex.quote(str(path))}"
    )

    try:
        _open_terminal(shell_command)
        return {
            "success": True,
            "data": {
                "filename": path.name,
                "launched_in_terminal": True,
                "command": shell_command,
            },
            "error": None,
        }
    except Exception as exc:
        return {
            "success": False,
            "data": None,
            "error": f"Could not open Terminal: {exc}",
        }


RUN_PYTHON_TOOL = Tool(
    name="run_python",
    description="Run a Python file from L.U.C.Y's AI_creations directory.",
    parameters={
        "type": "object",
        "properties": {
            "filename": {"type": "string"},
            "timeout": {"type": "integer", "minimum": 1, "maximum": 300},
        },
        "required": ["filename"],
        "additionalProperties": False,
    },
    implementation=lambda filename, timeout=TOOL_EXECUTION_TIMEOUT: run_python(
        filename, timeout
    ),
    permission=PermissionLevel.CONFIRM,
)