"""Terminal chat. Conversations are saved to conversations/<id>.json after every turn."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from emporio.agent import make_agent, select_provider
from emporio.data import load_store

CONVERSATIONS_DIR = Path("conversations")


def save(conv_id: str, provider: str, messages: list) -> Path:
    CONVERSATIONS_DIR.mkdir(exist_ok=True)
    path = CONVERSATIONS_DIR / f"{conv_id}.json"
    path.write_text(json.dumps({"id": conv_id, "provider": provider, "messages": messages}, ensure_ascii=False, indent=1))
    return path


def load(conv_id: str) -> tuple[str, list]:
    data = json.loads((CONVERSATIONS_DIR / f"{conv_id}.json").read_text())
    return data["provider"], data["messages"]


def to_markdown(messages: list) -> str:
    lines = []
    for m in messages:
        content = m.get("content")
        if m["role"] == "user" and isinstance(content, str):
            lines.append(f"**Cliente:** {content}\n")
        elif m["role"] == "assistant":
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content or ""}]
            for call in m.get("tool_calls", []):  # OpenAI format
                lines.append(f"> 🔧 {call['function']['name']}({call['function']['arguments']})\n")
            for b in blocks:  # Claude format
                if b["type"] == "tool_use":
                    lines.append(f"> 🔧 {b['name']}({json.dumps(b['input'], ensure_ascii=False)})\n")
                elif b["type"] == "text" and b["text"]:
                    lines.append(f"**Assistente:** {b['text']}\n")
    return "\n".join(lines)


def turn(agent, messages: list, text: str) -> str:
    n = len(messages)
    try:
        return agent.reply(messages, text)
    except Exception as e:  # network/auth errors: drop the half-finished turn, keep the chat alive
        del messages[n:]
        return f"[erro: {e}]"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Empório da Música customer service agent")
    parser.add_argument("--resume", metavar="ID", help="continue a saved conversation")
    parser.add_argument("--export", metavar="ID", help="print a saved conversation as Markdown")
    args = parser.parse_args(argv)

    if args.export:
        print(to_markdown(load(args.export)[1]))
        return

    try:
        if args.resume:
            conv_id = args.resume
            provider, messages = load(conv_id)
        else:
            conv_id, provider, messages = datetime.now().strftime("%Y%m%d-%H%M%S"), select_provider(), []
        agent = make_agent(load_store(), provider)
    except (RuntimeError, KeyError, FileNotFoundError) as e:
        sys.exit(f"Error: {e}")

    print(f"Empório da Música — conversa {conv_id} ({provider}). Digite 'sair' para encerrar.\n")
    while True:
        try:
            text = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"sair", "exit", "quit"}:
            break
        if not text:
            continue
        answer = turn(agent, messages, text)
        save(conv_id, provider, messages)
        print(f"\nAssistente: {answer}\n")
    print(f"\nConversa salva: {conv_id}")


if __name__ == "__main__":
    main()
