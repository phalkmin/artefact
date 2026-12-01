"""Same agent loop for any OpenAI-compatible endpoint (Groq, Gemini, Cloudflare, Ollama...)."""

import json
import os
from datetime import datetime

from emporio.agent import FALLBACK_TEXT, MAX_STEPS, bounded_history, build_system_prompt
from emporio.data import Store
from emporio.tools import run_tool, tool_schemas


class OpenAIAgent:
    def __init__(self, store: Store, client=None, now: datetime | None = None):
        if client is None:
            import openai

            client = openai.OpenAI(base_url=os.environ.get("LLM_BASE_URL"), api_key=os.environ["LLM_API_KEY"])
        self.store, self.client = store, client
        self.model = os.environ.get("LLM_MODEL", "")
        self.system = build_system_prompt(now or datetime.now())
        self.tools = [
            {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
            for t in tool_schemas(store)
        ]

    def reply(self, messages: list[dict], user_text: str) -> str:
        messages.append({"role": "user", "content": user_text})
        for _ in range(MAX_STEPS):
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": self.system}, *bounded_history(messages)],
                tools=self.tools,
            )
            msg = response.choices[0].message
            calls = msg.tool_calls or []
            # message built by hand (some providers reject unknown message fields), but tool calls keep
            # provider extras: Gemini requires its thought_signature back on the next request
            turn = {"role": "assistant", "content": msg.content}
            if calls:
                turn["tool_calls"] = [c.model_dump(mode="json", exclude_none=True) for c in calls]
            messages.append(turn)
            if not calls:
                return msg.content or ""
            for c in calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                    result = run_tool(self.store, c.function.name, args)
                except json.JSONDecodeError as e:
                    result = json.dumps({"error": f"Invalid JSON arguments: {e}"})
                messages.append({"role": "tool", "tool_call_id": c.id, "content": result})
        return FALLBACK_TEXT
