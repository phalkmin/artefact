# AGENTS.md

Customer service agent for Empório da Música (fictional music store), built as a technical case. Python, terminal chat, three tools over CSVs and a policy manual.

## Commands

```bash
uv sync
uv run pytest                      # 52 tests, offline (fake API clients in tests/fakes.py)
set -a; source .env; set +a        # keys; see .env.example
uv run emporio                     # chat; --resume ID, --export ID
LLM_PROVIDER=openai uv run emporio # force the OpenAI-compatible backend
```

Never print or commit `.env`.

## Layout

- `emporio/data.py`: loads `data/*.csv`; pricing rules (promotion, 5% PIX that doesn't stack with promotions, installment tiers R$50/80/100).
- `emporio/policies.py`: `data/policies.md` (verbatim transcription of the PDF) split by `## N.` sections; `TOPICS` maps names to section numbers.
- `emporio/tools.py`: `search_products`, `get_order_status`, `get_policy`, their schemas and `run_tool` (any exception becomes a JSON error for the model).
- `emporio/agent.py`: system prompt (Portuguese), provider selection, Claude tool loop.
- `emporio/openai_agent.py`: same loop for any OpenAI-compatible endpoint.
- `emporio/cli.py`: chat loop, JSON persistence in `conversations/`, Markdown export; `turn()` rolls back a failed turn.
- `docs/superpowers/`: design doc and implementation plan.

## Conventions

- Keep it simple: no frameworks, stdlib where possible, short comments only for the non-obvious "why", short README.
- Code, comments and docs in English; everything the agent says to customers in Brazilian Portuguese.
- Write the failing test first, then the code. Small commits, one per change.
- Prices, stock and rules always come from tools; never let the model compute or invent them.

## Gotchas

- Order lookup needs an exact email or full phone (optional +55); a contact matching more than one customer returns not-found. The error message is the same for wrong contact and missing order on purpose.
- `search_products` returns `{total_found, products}`, purchasable items first, limit 20.
- Return window: only for `delivered` orders, counted from `estimated_delivery` (no real delivery date in the data). `shipped` means in transit.
- Gemini rejects the next request unless tool calls are stored with their `extra_content` (thought signature); keep `model_dump` on tool calls in `openai_agent.py`.
- The provider is fixed per conversation; Claude and OpenAI histories are not interchangeable.
- Real API runs cost money on Claude: iterate on the free endpoint, use Claude for final example recordings. When piping chat input, use `printf '%b'` (plain `printf` eats `%`).
- Known data inconsistencies and how they're handled are listed in the README; don't "fix" `data/policies.md`, it mirrors the source PDF.
