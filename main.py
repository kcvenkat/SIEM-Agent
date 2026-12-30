import logging
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from LUCY.ai import LucyAgent
from LUCY.speech import Speech


console = Console()


def _confirm(prompt: str) -> bool:
    answer = input(f"{prompt} [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def run_chatbot() -> None:
    agent = LucyAgent(confirmation=_confirm)
    try:
        while True:
            user_input = input("Prompt: ").strip()
            if not user_input:
                continue
            if user_input.lower() in {"bye", "goodbye", "exit", "quit"}:
                break
            print(agent.process(user_input))
            print()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        logging.exception("Terminal assistant failed")
        print(f"Error: {exc}")


def run_voice_assistant() -> None:
    agent = LucyAgent(confirmation=_confirm)
    speech = Speech()
    try:
        while True:
            console.print("[bold purple]Listening...[/bold purple]")
            user_input = speech.capture().strip()
            if not user_input:
                continue
            console.print("You said:", user_input)
            if user_input.lower() in {"bye", "goodbye", "exit", "quit"}:
                break
            response = agent.process(user_input)
            console.print(response)
            speech.speak(response)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        logging.exception("Voice assistant failed")
        console.print(f"[bold red]Error:[/bold red] {exc}")


def select_mode() -> str:
    print("\nChoose an assistant mode:")
    print("  1) Voice assistant")
    print("  2) Chatbot")
    print("  q) Quit")
    choice = input("Selection: ").strip().lower()
    if choice == "1":
        return "voice"
    if choice == "2":
        return "chat"
    return "quit"


def run_assistant() -> None:
    mode = select_mode()
    if mode == "voice":
        run_voice_assistant()
    elif mode == "chat":
        run_chatbot()
    else:
        print("Goodbye.")


if __name__ == "__main__":
    run_assistant()
