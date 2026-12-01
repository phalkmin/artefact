# Empório da Música – Customer Service Agent (Design)

## Intent

Technical case for Artefact (Senior AI Engineer). Prototype a Python text agent that answers
customers of a fictional music store using the provided CSVs and policy PDF. Evaluators care about
reasoning, clarity and initiative more than polish. The email asks for the simplest solution.

Deliverables: public Git repo (real commit history), README (run instructions, decisions,
limitations, AI-assistant usage), 3–5 example conversations, plus a short PDF with the repo link
submitted via Google Forms. Deadline: 2026-12-03 23:59.

## Goals / non-goals / anti-goals

- **Goals:** correct answers grounded in data/policies; the agent clearly decides *data vs policy*;
  store persona (informal but professional, Portuguese); polite handling of out-of-scope requests;
  data inconsistencies spotted and documented.
- **Non-goals:** web UI, vector DB, multi-agent setups, real order placement.
- **Anti-goals:** over-engineering, verbose comments/README, inventing prices or stock, leaking
  customer data.

## Constraints

- Python only. KISS: few files, stdlib where possible, short comments.
- Code and docs in English; the agent talks to customers in Portuguese.
- Reviewer must be able to run it with one API key and `uv`.

## Approaches considered

1. **Function calling with fixed, typed tools (chosen).** Small tool set backed by deterministic
   Python. Shows the data/policy decision, keeps business math out of the LLM, easy to test.
2. Text-to-SQL agent. Flexible, but can read the customers table freely and gets pricing rules wrong.
3. RAG over everything. Weak for numeric filters ("até R$1000") and stock; the policy is 8 pages, so
   a vector store is overkill.

Also rejected: Anthropic Managed Agents / agent frameworks (LangChain etc.). They add hosting or
abstraction layers the reviewer has to learn; a ~25-line tool loop is clearer.

## Design

**Model / providers:** two interchangeable backends sharing tools, prompt and `reply()` interface.

- **Claude (default):** `claude-opus-5-5` via the official `anthropic` SDK, manual tool loop,
  `effort: low` (chat workload), server-side refusal fallback. Used when `ANTHROPIC_API_KEY` is set.
- **Any OpenAI-compatible endpoint (free fallback):** `openai` SDK with `LLM_BASE_URL`, `LLM_MODEL`,
  `LLM_API_KEY` (Groq, Gemini, Cloudflare Workers AI, Ollama…; which one is decided later).
  Used when only `LLM_API_KEY` is set. `LLM_PROVIDER=anthropic|openai` forces one.
- Provider is fixed per conversation (saved in the conversation file); no mid-conversation
  switching, because the two history formats differ and Claude's thinking blocks must be replayed
  unchanged.
- Budget: ~US$4 of Claude credit. Iterate on the free endpoint; record final examples on Claude.

**Layout**

```
emporio/
  data.py      load + clean CSVs (stdlib csv), business rules (promo price, PIX, installments)
  policies.py  load data/policies.md, split by section
  tools.py     tool schemas + dispatch
  agent.py     system prompt, Claude tool loop, provider selection
  openai_agent.py  same loop for OpenAI-compatible endpoints
  cli.py       terminal chat, saves/resumes conversations (JSON)
data/          original CSVs + PDF, plus policies.md (one-time text extraction of the PDF)
tests/         pytest for data/tools (no API calls)
examples/      3–5 real conversation transcripts (.md)
```

**Tools (3)**

| Tool | Purpose |
|---|---|
| `search_products(query?, category?, min_price?, max_price?, on_sale?)` | Catalog lookup. Each result: name, category, list price, active promo (% + final price), PIX price, max interest-free installments, stock, status, whether it can be bought now. |
| `get_order_status(order_id, email_or_phone)` | Returns status, dates, tracking, items, notes **only** if the contact matches the order's customer (LGPD). |
| `get_policy(topic)` | `topic` enum: store info, hours, payment, returns, shipping, promotions, warranty, privacy. Returns that policy section text. |

Pricing math is in Python, not the prompt: promotion vs 5% PIX discount don't stack;
installments follow section 3.1 tiers.

**System prompt:** persona and tone (section 7.1), current date/time, scope rules (instruments
only, redirect accessories, decline unrelated topics), "never state price/stock/deadline without a
tool call", how to treat customer data, and the data-quality rules below.

**Conversation persistence:** each session saved as JSON in `conversations/`; `--resume <id>`
continues it. Full assistant content is stored as returned by the API.

**Testing:** pytest on cleaning rules, price math, order verification and policy lookup. Examples
come from real CLI runs.

## Data traps and how the agent handles them (also documented in README)

| Trap | Handling |
|---|---|
| Two WhatsApp numbers (3341-4444 vs 3321-4500) and an accented email domain | Use the company data table (1.2) phone and the ASCII email from the cover; note it. |
| Installment rules conflict (table says R$100 min, 3.1 has tiers) | Use 3.1 (more specific); interpret "up to 3x" as R$50 minimum. |
| Product `coming_soon` with stock; `discontinued` with stock; active with 0 stock | Purchasable only if `active` and stock > 0; otherwise explain and suggest alternatives. |
| Orders 3 and 14 contain a `coming_soon` product | Report the order as recorded; flag in README. |
| Order totals ≠ sum of item prices (orders 3, 20) | Show the recorded total; never recompute. |
| Promotions have no dates; some products have several | Only `is_active=1` counts; if more than one active, use the highest. |
| Orders "pending" since March 2026 | Report status and suggest contacting the team. |
| No real delivery date | Use `estimated_delivery` as the receipt date for the 7-day return window, saying it's an estimate. |

## Left to the builder

Exact prompt wording, tool descriptions, CLI cosmetics, which example scenarios (cover: catalog
search under budget, price check, return policy applied to a real order, out-of-scope request).

## Calls made without explicit user input

- Claude Opus 5.5, low effort, refusal fallback on (user approved Claude + OpenAI-compatible fallback).
- Policy PDF converted once to `data/policies.md` (reviewed) instead of parsing PDFs at runtime.
- Challenge PDF (`desafio_tecnico_ai_eng_artefact.pdf`) kept out of the repo via `.gitignore`.
- stdlib `csv` instead of pandas (64 products, 20 orders).
- `get_order_status`: `order_id` is optional; with only a verified email/phone it lists that
  customer's orders (customers rarely know the order number).
- Complaints: no ticket system exists, so the agent acknowledges with empathy and points to the
  human team's WhatsApp/email; listed as a limitation.
- Missing API key fails fast with a clear message.
