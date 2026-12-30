import json
import sys
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock
from urllib.parse import urlparse

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai import LucyAgent


WEB_DIR = Path(__file__).resolve().parent / "web"
AGENT_LOCK = Lock()
EVENT_LOCK = Lock()
LIVE_EVENTS = deque(maxlen=500)
CONFIRMATION_LOCK = Lock()
CONFIRMATION_EVENT = Event()
CONFIRMATION_STATE = {"pending": False, "prompt": "", "allowed": False}


def _record_tool_event(event: dict) -> None:
    with EVENT_LOCK:
        LIVE_EVENTS.append(event)


def _confirm_web(prompt: str) -> bool:
    with CONFIRMATION_LOCK:
        CONFIRMATION_STATE["pending"] = True
        CONFIRMATION_STATE["prompt"] = prompt
        CONFIRMATION_STATE["allowed"] = False
    CONFIRMATION_EVENT.clear()
    confirmed = CONFIRMATION_EVENT.wait(timeout=120)
    with CONFIRMATION_LOCK:
        CONFIRMATION_STATE["pending"] = False
        result = CONFIRMATION_STATE["allowed"] if confirmed else False
        CONFIRMATION_STATE["allowed"] = False
        CONFIRMATION_STATE["prompt"] = ""
    return result


AGENT = LucyAgent(
    tool_event_callback=_record_tool_event,
    confirmation=_confirm_web,
)


class LucyWebHandler(BaseHTTPRequestHandler):
    server_version = "LucyWeb/1.0"

    def _headers(self, content_type: str, length: int) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _json(self, status: HTTPStatus, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/confirmation":
            with CONFIRMATION_LOCK:
                state = {
                    "pending": CONFIRMATION_STATE["pending"],
                    "prompt": CONFIRMATION_STATE["prompt"],
                }
            self._json(HTTPStatus.OK, state)
            return
        if path == "/api/events":
            with EVENT_LOCK:
                events = list(LIVE_EVENTS)
            self._json(HTTPStatus.OK, {"events": events})
            return
        if path in {"", "/"}:
            path = "/index.html"

        requested = (WEB_DIR / path.lstrip("/")).resolve()
        if WEB_DIR.resolve() not in requested.parents:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        if not requested.is_file():
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        content_types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
        }
        body = requested.read_bytes()
        self._headers(content_types.get(requested.suffix, "application/octet-stream"), len(body))
        self.wfile.write(body)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/confirmation":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                allowed = payload.get("allowed")
                if not isinstance(allowed, bool):
                    raise ValueError
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
                self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid confirmation"})
                return

            with CONFIRMATION_LOCK:
                if not CONFIRMATION_STATE["pending"]:
                    self._json(HTTPStatus.CONFLICT, {"error": "No confirmation is pending"})
                    return
                CONFIRMATION_STATE["allowed"] = allowed
            CONFIRMATION_EVENT.set()
            self._json(HTTPStatus.OK, {"allowed": allowed})
            return
        if urlparse(self.path).path != "/api/chat":
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON request"})
            return

        message = payload.get("message")
        if not isinstance(message, str) or not message.strip():
            self._json(HTTPStatus.BAD_REQUEST, {"error": "Message is required"})
            return

        try:
            with EVENT_LOCK:
                LIVE_EVENTS.clear()
            with AGENT_LOCK:
                response = AGENT.process(message.strip())
                tool_events = list(AGENT.tool_events)
            self._json(
                HTTPStatus.OK,
                {"response": response, "tool_events": tool_events},
            )
        except Exception as exc:
            self._json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"L.U.C.Y could not complete the request: {exc}"},
            )

    def log_message(self, format: str, *args) -> None:
        return


def run(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), LucyWebHandler)
    print(f"L.U.C.Y web interface: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
