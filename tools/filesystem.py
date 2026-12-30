import os
import subprocess
from pathlib import Path
from typing import Any

try:
    from LUCY.security.permissions import PermissionLevel
    from LUCY.tools.registry import Tool
except ImportError:
    from security.permissions import PermissionLevel
    from tools.registry import Tool


def creations_directory() -> Path:
    directory = Path(__file__).resolve().parent.parent / "AI_creations"
    directory.mkdir(parents=True, exist_ok=True)
    return directory.resolve()


def _safe_path(filename: str) -> Path:
    if not filename or not isinstance(filename, str):
        raise ValueError("filename must be a non-empty string")
    path = (creations_directory() / Path(filename).name).resolve()
    if path.parent != creations_directory():
        raise ValueError("filename must not contain a directory path")
    return path


def _result(success: bool, data: Any = None, error: str | None = None) -> dict[str, Any]:
    return {"success": success, "data": data, "error": error}


def read_file(filename: str) -> dict[str, Any]:
    try:
        path = _safe_path(filename)
        content = path.read_text(encoding="utf-8")
        return _result(True, {"filename": path.name, "content": content})
    except FileNotFoundError:
        return _result(False, error=f"File '{filename}' does not exist.")
    except Exception as exc:
        return _result(False, error=f"Could not read '{filename}': {exc}")


def write_file(filename: str, content: str) -> dict[str, Any]:
    try:
        path = _safe_path(filename)
        path.write_text(content, encoding="utf-8")
        return _result(True, {"filename": path.name, "bytes": len(content.encode("utf-8"))})
    except Exception as exc:
        return _result(False, error=f"Could not write '{filename}': {exc}")


def open_file(filename: str) -> dict[str, Any]:
    try:
        path = _safe_path(filename)
        if not path.is_file():
            return _result(False, error=f"File '{filename}' does not exist.")
        subprocess.run(["open", str(path)], check=True)
        return _result(True, {"filename": path.name, "opened": True})
    except Exception as exc:
        return _result(False, error=f"Could not open '{filename}': {exc}")


def delete_file(filename: str) -> dict[str, Any]:
    try:
        path = _safe_path(filename)
        path.unlink()
        return _result(True, {"filename": path.name, "deleted": True})
    except FileNotFoundError:
        return _result(False, error=f"File '{filename}' does not exist.")
    except Exception as exc:
        return _result(False, error=f"Could not delete '{filename}': {exc}")


def delete_all_files() -> dict[str, Any]:
    directory = creations_directory()
    deleted: list[str] = []
    failed: list[dict[str, str]] = []

    for path in sorted(directory.iterdir(), key=lambda item: item.name):
        if not path.is_file():
            continue
        try:
            path.unlink()
            deleted.append(path.name)
        except Exception as exc:
            failed.append({"filename": path.name, "error": str(exc)})

    if failed:
        return _result(
            False,
            {
                "deleted": deleted,
                "failed": failed,
                "remaining_count": sum(1 for item in directory.iterdir() if item.is_file()),
            },
            f"Deleted {len(deleted)} file(s), but {len(failed)} file(s) failed.",
        )
    return _result(
        True,
        {"deleted": deleted, "deleted_count": len(deleted)},
    )


READ_FILE_TOOL = Tool(
    name="read_file",
    description="Read a UTF-8 text file from L.U.C.Y's AI_creations directory.",
    parameters={
        "type": "object",
        "properties": {"filename": {"type": "string"}},
        "required": ["filename"],
        "additionalProperties": False,
    },
    implementation=read_file,
)

WRITE_FILE_TOOL = Tool(
    name="write_file",
    description="Create or replace a UTF-8 text file in L.U.C.Y's AI_creations directory.",
    parameters={
        "type": "object",
        "properties": {
            "filename": {"type": "string"},
            "content": {"type": "string"},
        },
        "required": ["filename", "content"],
        "additionalProperties": False,
    },
    implementation=write_file,
)

OPEN_FILE_TOOL = Tool(
    name="open_file",
    description="Open a file from L.U.C.Y's AI_creations directory.",
    parameters={
        "type": "object",
        "properties": {"filename": {"type": "string"}},
        "required": ["filename"],
        "additionalProperties": False,
    },
    implementation=open_file,
)

DELETE_FILE_TOOL = Tool(
    name="delete_file",
    description="Delete a file from L.U.C.Y's AI_creations directory.",
    parameters={
        "type": "object",
        "properties": {"filename": {"type": "string"}},
        "required": ["filename"],
        "additionalProperties": False,
    },
    implementation=delete_file,
    permission=PermissionLevel.CONFIRM,
)

DELETE_ALL_FILES_TOOL = Tool(
    name="delete_all_files",
    description="Delete all files from L.U.C.Y's AI_creations directory. This never deletes directories.",
    parameters={
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
    implementation=delete_all_files,
    permission=PermissionLevel.CONFIRM,
)