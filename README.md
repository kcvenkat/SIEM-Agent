# L.U.C.Y

L.U.C.Y (**L**iterally **U**nderstands **C**ommands and **Y**aps) is a modular,
voice-ready AI assistant for macOS. L.U.C.Y V2 can answer questions, read and
write files, open files, delete files with confirmation, execute Python
scripts, and expose its activity through a local web interface.

## Features

- Terminal chatbot and macOS voice-assistant modes
- LiteLLM-powered model access
- Tool registry with separate read, write, open, delete, and execute tools
- Confirmation prompts for destructive or privileged actions
- Live tool-event and permission feedback in the web UI
- Local HTTP API for chat and confirmation flows

## Requirements

- macOS
- Python 3.10 or newer
- A microphone and speaker for voice mode
- A LiteLLM-supported model provider and API key

Install the Python dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

On macOS, PyAudio may require PortAudio:

```bash
brew install portaudio
```

## Configuration

Create a `.env` file in the repository root:

```dotenv
LUCY_MODEL=gemini/gemini-3.8-flash
GEMINI_API_KEY=your_api_key
```

`LUCY_MODEL` is optional and defaults to `gemini/gemini-3.8-flash` from
[`config.py`](config.py). LiteLLM provider-specific environment variable names
apply; set the key required by the provider selected in `LUCY_MODEL`.

Keep `.env` private. It is excluded by `.gitignore`.

To enable the read-only Wazuh telemetry query tool, configure:

```dotenv
WAZUH_INDEXER_URL=https://wazuh-indexer.example.test:9200
WAZUH_INDEXER_INDEX=wazuh-alerts-*
WAZUH_INDEXER_USERNAME=lucy_reader
WAZUH_INDEXER_PASSWORD=your_password
WAZUH_INDEXER_CA_BUNDLE=/path/to/wazuh-ca.pem
WAZUH_INDEXER_VERIFY_TLS=true
WAZUH_INDEXER_MAX_QUERY_SIZE=100
WAZUH_INDEXER_TIMEOUT_SECONDS=30
```

`query_telemetry` accepts native OpenSearch Query DSL in the `query` parameter,
plus optional `size`, `source`, and `sort` fields. The configured Indexer URL
and event index pattern cannot be overridden by model tool arguments.

## Run L.U.C.Y

From the parent directory of this repository, start the terminal or voice
interface:

```bash
python3 -m LUCY.main
```

Choose **Voice assistant** or **Chatbot** from the menu. You can also run the
modules directly from the repository root:

```bash
python3 main.py
python3 web_server.py
```

The web interface is available at `http://127.0.0.1:8765`.

## Web Interface

The web interface exposes:

- `POST /api/chat` - send a chat message
- `GET /api/events` - retrieve tool activity
- `GET /api/confirmation` - check for a pending confirmation
- `POST /api/confirmation` - approve or deny a pending action

Chat requests use JSON:

```json
{"message": "Create a file named notes.txt"}
```

## Tools and Permissions

The default tool registry includes:

| Tool | Permission |
| --- | --- |
| `read_file` | Automatic |
| `write_file` | Automatic |
| `open_file` | Automatic |
| `delete_file` | Confirmation required |
| `delete_all_files` | Confirmation required |
| `run_python` | Confirmation required |

The assistant limits a run to eight model/tool steps by default. File tools
operate within the configured project creation directory unless explicitly
opening or deleting an existing path.

## Project Layout

```text
ai.py                 LiteLLM agent and tool-call loop
config.py             Model and execution defaults
main.py               Terminal and voice entry point
speech.py             SpeechRecognition and macOS speech integration
web_server.py         Local web server and API
security/             Permission levels and confirmation handling
tools/                Tool registry and filesystem/process tools
web/                  Browser interface
tests/                Unit tests
requirements.txt      Python dependencies
```

## Development

Run Python syntax validation:

```bash
python3 -m compileall -q ai.py main.py speech.py web_server.py config.py security tools tests
```

## Security

- Never commit API keys or `.env` files.
- Run L.U.C.Y as a normal non-root user.
- Review confirmation prompts before approving deletion or Python execution.
- Keep generated files and tool access restricted to trusted directories.
- Treat model-generated tool arguments as untrusted input.
