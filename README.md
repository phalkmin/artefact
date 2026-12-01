# Empório da Música: customer service agent

A text agent that answers customers of Empório da Música, a fictional music store in Campo Grande/MS. It runs in the terminal, talks in Brazilian Portuguese, and answers from the store's CSVs and policy manual through three tools.

## Running it

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env   # fill in one of the two options
set -a; source .env; set +a
uv run emporio
```

Two ways to connect a model:

| Option | Variables | Cost |
|---|---|---|
| Claude (default when the key is set) | `ANTHROPIC_API_KEY` | paid |
| Any OpenAI-compatible endpoint | `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | free tiers exist |

Tested free option, Google Gemini (key from aistudio.google.com):

```bash
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-flash-lite-latest
LLM_API_KEY=...
```

Groq, Cloudflare Workers AI and Ollama (`http://localhost:11434/v1`) work the same way. If both keys are set, Claude wins; `LLM_PROVIDER=openai` forces the other one. `EMPORIO_MODEL` changes the Claude model.

Other commands:

```bash
uv run emporio --resume 20261201-153000   # continue a saved conversation
uv run emporio --export 20261201-153000   # print it as Markdown
uv run pytest                             # 52 tests, no API calls
```

Conversations are saved in `conversations/` after every message.

## How it works

```
cliente ─▶ cli.py ─▶ agent (Claude or OpenAI-compatible) ─▶ tools.py ─▶ data.py / policies.py
                         ▲                                      │
                         └────────── tool results (JSON) ◀──────┘
```

The model decides which tool to call; Python does the lookups and all the price math.

| Tool | Used for |
|---|---|
| `search_products(query, category, min_price, max_price, on_sale)` | prices, promotions, stock, availability, PIX price, interest-free installments |
| `get_order_status(email_or_phone, order_id?)` | order status, tracking, items; only returned if the contact matches the order's customer |
| `get_policy(topic)` | one section of the policy manual: store info, hours, payment, returns, shipping, promotions, warranty, privacy |

The system prompt holds the persona and tone from section 7 of the manual, the current date and time, and the rules: always call a tool before stating a price, stock level, deadline or rule; sell only instruments; ask for an email or phone before looking up orders.

## Technical decisions

**Function calling with three fixed tools.** The brief asks the agent to know when to check data and when to check policy. Separate tools make that decision visible in every conversation (the exported transcripts show each call). I considered two alternatives:

- Text-to-SQL is more flexible, but the model could read the customers table freely and would have to apply pricing rules itself.
- RAG over everything handles "violões até R$1000" badly, since that needs numeric filters and stock checks, not text similarity.

**Pricing rules in code.** Promotion price, the 5% PIX discount (which doesn't stack with promotions) and the installment tiers are computed in `data.py` and tested. A model doing arithmetic on prices is a source of wrong answers the manual explicitly warns about ("propaganda enganosa").

**Policy manual as Markdown sections.** The PDF is 8 pages. I transcribed it once to `data/policies.md` (kept verbatim, including its inconsistencies) and the tool returns one numbered section. A vector store would add a dependency and a retrieval step that can miss, for a document that fits in one screen per topic.

**Two model backends.** Claude Opus 5.5 is the default, called through the Anthropic SDK with low effort (chat doesn't need deep reasoning) and server-side refusal fallback. Any OpenAI-compatible endpoint is the fallback, so the project runs on free models too. The provider is fixed per conversation: the two history formats differ, and Claude's thinking blocks have to be sent back unchanged, so switching mid-conversation would need a converter that isn't worth it here.

**Manual tool loop, no framework.** About 30 lines per backend. LangChain or an agent SDK would hide the part the reviewer is evaluating.

**Small and stdlib.** 65 products and 20 orders fit in memory; `csv` from the standard library is enough. Conversation history is a JSON file per session.

## Data problems found

| Problem | How the agent handles it |
|---|---|
| Two WhatsApp numbers: (67) 3341-4444 (company data) and (67) 3321-4500 (section 7) | Uses 3341-4444, the one in the company data table and on the cover |
| Email written as `contato@empóriodamusica.com.br` in the company table | Uses the ASCII address from the cover |
| Payment table says "parcela mínima R$100" for credit; section 3.1 has tiers (R$50 up to 3x, R$80 up to 6x, R$100 up to 12x) | Follows 3.1, the more specific rule. "Sem valor mínimo (exceto abaixo de R$50)" is read as a R$50 minimum |
| Product 130 is `coming_soon` but has stock 2, and orders 3 and 14 already contain it (order 3 delivered) | Not sold; orders reported as recorded |
| Product 136 is `discontinued` with 13 in stock; product 96 is `active` with 0 | Only `active` with stock > 0 is offered |
| Order totals don't match item prices (order 3: 3450 vs 3498; order 20: 1400 vs 1488) | Shows the recorded total, never recalculates |
| Promotions have no dates; products 93, 96 and 99 have more than one | Only `is_active = 1` counts; the highest discount wins if several are active |
| Customers 11 and 43 share the email `bruno.martins@jmail.com` | That email matches nobody; the customer is asked for the phone instead |
| Orders "pending" and "confirmed" since March 2026 | Reports the status and points the customer to the team |
| No actual delivery date | For `delivered` orders, `estimated_delivery` is used as the receipt date for the 7-day return window, and the agent says it's an estimate. `shipped` orders are treated as still in transit |

## Assumptions

- "Today" is the machine's clock; the store hours in the prompt let the agent say when humans are back.
- A customer proves who they are with the full email or phone in their record.
- The agent informs; it doesn't place orders, cancel them or start returns.

## Limitations and next steps

- Identity check is weak: anyone who knows a customer's email or phone sees their orders. A real deployment would send a one-time code to that contact.
- Complaints can't be registered (there is no ticket system); the agent points to WhatsApp/email. Same for handing over to a human.
- Product search is keyword based. It handles accents and case, not synonyms or typos ("violao elétrico" works, "vilão" doesn't).
- No automated evaluation of answer quality beyond the recorded examples. Next step: a set of questions with expected tool calls and facts, run on every prompt change.
- Single user, terminal only, no streaming. A WhatsApp integration would need a web service, per-phone sessions and rate limits.

## Example conversations

See [`examples/`](examples/). Each file is an exported real conversation; lines starting with 🔧 are the tool calls the agent made.

## Use of AI assistants

I used Claude Code (Claude Opus 5.5) as a pair programmer throughout:

1. **Before starting:** it checked the provided files for malicious content and checked that Artefact and the sender's domain were legitimate.
2. **Design:** a brainstorming session where it proposed approaches and I chose function calling, the KISS constraint, and the Claude plus free-model setup. The resulting design doc and plan are in [`docs/superpowers/`](docs/superpowers/).
3. **Build:** it implemented the plan task by task with tests written first, committing after each task. I reviewed each step.
4. **Review:** an automated security review flagged that order lookup accepted partial phone numbers; that's fixed in commit `8e857d4`.

The decisions in this README are mine; Claude wrote most of the code and the first draft of this text.
