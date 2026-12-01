# Empório da Música Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A terminal customer-service agent for Empório da Música that answers from the store CSVs and policy manual via three tools.

**Architecture:** Stdlib loaders build an in-memory `Store`; pure functions apply pricing rules; three tools expose search, verified order lookup and policy sections to Claude through a manual tool loop; a small CLI persists conversations as JSON and exports Markdown transcripts.

**Tech Stack:** Python ≥3.12, `uv`, `anthropic` SDK, `openai` SDK (for any OpenAI-compatible endpoint), `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-01-emporio-agent-design.md`

## Global Constraints

- KISS: no frameworks, no pandas, no vector store. Short comments only where the "why" isn't obvious.
- Code, comments, README in English. Everything the agent says to customers is in Brazilian Portuguese.
- Claude backend: model `claude-opus-5-5`, overridable with env `EMPORIO_MODEL`. `output_config={"effort": "low"}`. Refusal fallback: `client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`.
- OpenAI-compatible backend: env `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (no provider hard-coded).
- Provider selection: `LLM_PROVIDER` (`anthropic`|`openai`) if set; else `anthropic` if `ANTHROPIC_API_KEY` is set; else `openai` if `LLM_API_KEY` is set; else a clear error naming both variables. Provider is fixed per conversation.
- Store contact used everywhere: phone/WhatsApp `(67) 3341-4444`, email `contato@emporiodamusica.com.br`, address `Rua 14 de Maio, 3200 — Centro, Campo Grande - MS, 79202-333`.
- Purchasable = `status == "active"` and `stock > 0`.
- Only promotions with `is_active == 1` count; if several, the highest `discount_percent` wins.
- PIX = 5% off list price, only when the product has no active promotion.
- Installments (policy 3.1): 1x always; 2–3x need installment ≥ R$50; 4–6x ≥ R$80; 7–12x ≥ R$100. Max 12.
- Order data is returned only when `email_or_phone` matches the order's customer (email case-insensitive; phone compared by digits only).
- Commit after every task, message ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Order lookup with a wrong contact or nonexistent order must return the same generic "not found" message (no leaking whether an order exists) — test in Task 3.
2. Accent/case variants in queries ("violao", "TAKAMINE gd20") must still find products — test in Task 3.
3. A non-purchasable product (coming_soon/discontinued/out of stock) must be visible but flagged `purchasable: false` — test in Task 3.
4. Unknown tool name or bad arguments from the model must come back as an error tool_result, not crash the chat — test in Task 4.
5. Resuming a saved conversation must send the stored history back unchanged and keep working — fake-client test in Task 5, real check in Task 6.

---

### Task 1: Project scaffold + data loading and pricing rules

**Files:**
- Create: `pyproject.toml`, `emporio/__init__.py`, `emporio/data.py`, `tests/test_data.py`
- Commit also: `data/*.csv`, `data/políticas_da_loja.pdf`

**Interfaces:**
- Produces (in `emporio/data.py`):
  - `DATA_DIR: Path` (repo `data/`)
  - `@dataclass Product: id:int, name:str, category:str, price:float, description:str, stock:int, status:str, specs:dict`
  - `@dataclass Store: products:dict[int,Product], categories:list[str], customers:dict[int,dict], orders:dict[int,dict], order_items:dict[int,list[tuple[int,int]]], promotions:dict[int,int]` — `order_items[order_id] = [(product_id, qty)]`; `promotions[product_id] = best active percent`
  - `load_store(data_dir: Path = DATA_DIR) -> Store`
  - `normalize(text: str) -> str` — lowercase, accents stripped (`unicodedata` NFKD)
  - `is_purchasable(p: Product) -> bool`
  - `promo_price(p: Product, store: Store) -> float | None` (rounded to 2)
  - `pix_price(p: Product, store: Store) -> float | None` (None when a promo is active)
  - `max_installments(amount: float) -> int`

- [ ] **Step 1: Scaffold** — `uv init --package --name emporio` style `pyproject.toml` (requires-python ≥3.12, dependencies `anthropic` and `openai`, dev group `pytest`, script `emporio = "emporio.cli:main"`). Run `uv sync`. Expected: `.venv` created, no errors.

- [ ] **Step 2: Write failing tests** in `tests/test_data.py`:

```python
store = load_store()

def test_counts():
    assert len(store.products) == 65 and len(store.orders) == 20
    assert "Violões" in store.categories and len(store.categories) == 9

def test_product_fields():
    p = store.products[81]
    assert (p.name, p.category, p.price, p.stock) == ("Yamaha C40 Nylon Natural", "Violões", 599.9, 12)
    assert p.specs["strings"] == "nylon"

def test_only_active_promotions():
    assert store.promotions == {127: 10, 121: 20, 90: 18, 94: 8}

def test_purchasable():
    assert is_purchasable(store.products[81])
    assert not is_purchasable(store.products[96])   # active, stock 0
    assert not is_purchasable(store.products[130])  # coming_soon, stock 2
    assert not is_purchasable(store.products[136])  # discontinued, stock 13

def test_prices():
    assert promo_price(store.products[127], store) == 323.1
    assert pix_price(store.products[127], store) is None
    assert promo_price(store.products[81], store) is None
    assert pix_price(store.products[81], store) == pytest.approx(569.9, abs=0.01)

@pytest.mark.parametrize("amount,expected", [(40, 1), (100, 2), (323.1, 4), (599.9, 6), (5519.08, 12)])
def test_max_installments(amount, expected):
    assert max_installments(amount) == expected

def test_normalize():
    assert normalize("Violões ÁÉ") == "violoes ae"

def test_order_items():
    assert store.order_items[15] == [(82, 1), (106, 1)]
```

- [ ] **Step 3: Run** `uv run pytest tests/test_data.py -v` — Expected: FAIL (ImportError).
- [ ] **Step 4: Implement `emporio/data.py`** — `csv.DictReader` with `encoding="utf-8"`, file names `desafio_tecnico_ai_eng - <table>.csv`; `specs` via `json.loads`; category id → name.
- [ ] **Step 5: Run** `uv run pytest -v` — Expected: all PASS.
- [ ] **Step 6: Commit** — `git add pyproject.toml uv.lock emporio tests data && git commit -m "feat: load store data and pricing rules"`

---

### Task 2: Policy sections

**Files:**
- Create: `data/policies.md`, `emporio/policies.py`, `tests/test_policies.py`

**Interfaces:**
- Produces: `TOPICS: dict[str, int]` = `{"store_info": 1, "hours": 2, "payment": 3, "returns": 4, "shipping": 5, "promotions": 6, "warranty": 8, "privacy": 9}`; `get_policy(topic: str) -> str` (raises `KeyError` for unknown topic).

- [ ] **Step 1: Write `data/policies.md`** — verbatim Portuguese text of the PDF, one `## N. Title` heading per numbered section (1–10), subsections as `###`, tables as Markdown tables. Keep the original inconsistencies (both phone numbers, accented email) — they are documented, not silently fixed.
- [ ] **Step 2: Write failing tests** in `tests/test_policies.py`:

```python
def test_hours():
    assert "09:00 às 13:00" in get_policy("hours")

def test_returns_has_only_its_section():
    text = get_policy("returns")
    assert "7 (sete) dias corridos" in text and "Frete grátis" not in text

def test_all_topics_resolve():
    for t in TOPICS:
        assert get_policy(t).startswith("## ")

def test_unknown_topic():
    with pytest.raises(KeyError):
        get_policy("nope")
```

- [ ] **Step 3: Run** `uv run pytest tests/test_policies.py -v` — Expected: FAIL.
- [ ] **Step 4: Implement `emporio/policies.py`** — split the file on `re.split(r"(?m)^(?=## \d+\.)", text)`, index by section number.
- [ ] **Step 5: Run** `uv run pytest -v` — Expected: all PASS.
- [ ] **Step 6: Commit** — `git commit -m "feat: policy manual as sections"`

---

### Task 3: Tools

**Files:**
- Create: `emporio/tools.py`, `tests/test_tools.py`

**Interfaces:**
- Consumes: Task 1 `Store`, `load_store`, `normalize`, `is_purchasable`, `promo_price`, `pix_price`, `max_installments`; Task 2 `TOPICS`, `get_policy`.
- Produces:
  - `search_products(store, query: str | None = None, category: str | None = None, min_price: float | None = None, max_price: float | None = None, on_sale: bool = False, limit: int = 10) -> list[dict]` — each dict: `id, name, category, description, specs, list_price, discount_percent, promo_price, pix_price, max_installments, stock, status, purchasable`. Price filters apply to the price the customer pays (promo if any, else list). Query matches when every normalized token appears in normalized `name + description + category`. Sorted by effective price ascending. `max_installments` computed on the effective price.
  - `get_order_status(store, email_or_phone: str, order_id: int | None = None) -> dict` — success: `{"customer_first_name": ..., "orders": [ {order_id, order_date, status, total_brl, payment_method, tracking_code, estimated_delivery, notes, items: [{name, quantity}]} ]}`; failure: `{"error": NOT_FOUND}` with one constant message.
  - `TOOLS: list[dict]` — Anthropic tool schemas for `search_products`, `get_order_status`, `get_policy`; `category` is an `enum` of `store.categories`, `topic` an `enum` of `TOPICS`. Built by `tool_schemas(store) -> list[dict]`.
  - `run_tool(store, name: str, args: dict) -> str` — dispatches, returns `json.dumps(result, ensure_ascii=False)`; unknown tool or `TypeError`/`KeyError`/`ValueError` → `json.dumps({"error": ...})`.

- [ ] **Step 1: Write failing tests** in `tests/test_tools.py`:

```python
def test_budget_search_violoes():
    r = search_products(store, category="Violões", max_price=1000)
    assert [p["id"] for p in r][:1] == [83]          # cheapest first
    assert all(p["list_price"] <= 1000 for p in r)

def test_accent_and_case_insensitive():
    assert search_products(store, query="TAKAMINE gd20")[0]["list_price"] == 2199
    assert search_products(store, query="violao")  # matches category "Violões"

def test_unavailable_products_flagged():
    p = search_products(store, query="Giannini GF-3D")[0]
    assert p["purchasable"] is False and p["stock"] == 0

def test_promo_fields():
    p = search_products(store, query="Kalani KAL-700T")[0]
    assert (p["discount_percent"], p["promo_price"], p["pix_price"], p["max_installments"]) == (10, 323.1, None, 4)

def test_on_sale_filter():
    assert {p["id"] for p in search_products(store, on_sale=True)} == {127, 121, 90, 94}

def test_order_by_email_and_id():
    r = get_order_status(store, "ANACAROL.ferreira@coldmail.com", 8)
    assert r["orders"][0]["status"] == "shipped" and r["orders"][0]["tracking_code"] == "BRJL5544332BR"
    assert r["customer_first_name"] == "Ana"

def test_orders_by_phone_only():
    r = get_order_status(store, "67984321098")
    assert sorted(o["order_id"] for o in r["orders"]) == [1, 19]

def test_wrong_contact_and_missing_order_look_the_same():
    a = get_order_status(store, "lucas.mendes@jmail.com", 8)   # real order, wrong customer
    b = get_order_status(store, "lucas.mendes@jmail.com", 999)
    assert a == b == {"error": NOT_FOUND}

def test_run_tool_errors_are_json():
    assert "error" in json.loads(run_tool(store, "nope", {}))
    assert "error" in json.loads(run_tool(store, "get_policy", {"topic": "nope"}))

def test_run_tool_policy():
    assert "PIX" in json.loads(run_tool(store, "get_policy", {"topic": "payment"}))
```

- [ ] **Step 2: Run** `uv run pytest tests/test_tools.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement `emporio/tools.py`.** Tool descriptions (English, 1–2 lines each) must say when to use each: products for price/stock/availability/catalog; orders for status/tracking/returns of a specific purchase (requires the customer's email or phone); policy for rules (hours, payment, returns, shipping, promotions, warranty, privacy, store info). `get_policy` result is the section text (string).
- [ ] **Step 4: Run** `uv run pytest -v` — Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: agent tools for products, orders and policies"`

---

### Task 4: Agent loop and system prompt

**Files:**
- Create: `emporio/agent.py`, `tests/test_agent.py`

**Interfaces:**
- Consumes: Task 1 `Store`; Task 3 `tool_schemas`, `run_tool`.
- Produces:
  - `MODEL = os.environ.get("EMPORIO_MODEL", "claude-opus-5-5")`
  - `build_system_prompt(now: datetime) -> str`
  - `class ClaudeAgent(store: Store, client=None, now: datetime | None = None)` — `client` defaults to `anthropic.Anthropic()`.
  - `ClaudeAgent.reply(messages: list[dict], user_text: str) -> str` — appends the user turn, runs the loop, appends every assistant/tool_result turn to `messages` (in place), returns the final assistant text. Assistant content is stored as `[b.model_dump(mode="json", exclude_none=True) for b in response.content]` so `messages` is always JSON-serializable.
  - `MAX_STEPS = 8`; `REFUSAL_TEXT` / `FALLBACK_TEXT` Portuguese constants (shared with Task 5).
  - `select_provider(env: Mapping[str, str] = os.environ) -> str` — returns `"anthropic"` or `"openai"` per Global Constraints; raises `RuntimeError` naming `ANTHROPIC_API_KEY` and `LLM_API_KEY` when neither is set.
  - `make_agent(store: Store, provider: str)` — returns `ClaudeAgent` or (Task 5) `OpenAIAgent`; imports `openai_agent` lazily.

- [ ] **Step 1: Write failing tests** in `tests/test_agent.py` with a fake client (`client.beta.messages.create` returns queued fake responses; fake blocks expose `.type`, `.text`/`.id`/`.name`/`.input` and `model_dump(**kw)` returning a dict):

```python
def test_tool_loop_runs_tool_and_returns_text():
    client = FakeClient([tool_use_response("get_policy", {"topic": "hours"}), text_response("Abrimos às 9h!")])
    messages = []
    assert ClaudeAgent(store, client).reply(messages, "Que horas abre?") == "Abrimos às 9h!"
    tool_result = messages[2]["content"][0]
    assert tool_result["type"] == "tool_result" and "09:00" in tool_result["content"]
    assert json.dumps(messages)  # serializable

def test_bad_tool_call_does_not_crash():
    client = FakeClient([tool_use_response("nope", {}), text_response("ok")])
    assert ClaudeAgent(store, client).reply([], "oi") == "ok"

def test_refusal_returns_friendly_text():
    client = FakeClient([text_response("", stop_reason="refusal")])
    assert ClaudeAgent(store, client).reply([], "x") == REFUSAL_TEXT

def test_step_limit():
    client = FakeClient([tool_use_response("get_policy", {"topic": "hours"})] * 20)
    assert ClaudeAgent(store, client).reply([], "x") == FALLBACK_TEXT

def test_request_shape():
    client = FakeClient([text_response("oi")])
    ClaudeAgent(store, client).reply([], "oi")
    kw = client.calls[0]
    assert kw["model"] == MODEL and kw["output_config"] == {"effort": "low"}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]

def test_system_prompt_has_date_and_rules():
    p = build_system_prompt(datetime(2026, 12, 1, 10, 30))
    assert "01/12/2026" in p and "terça-feira" in p and "(67) 3341-4444" in p

@pytest.mark.parametrize("env,expected", [
    ({"ANTHROPIC_API_KEY": "x"}, "anthropic"),
    ({"LLM_API_KEY": "x"}, "openai"),
    ({"ANTHROPIC_API_KEY": "x", "LLM_API_KEY": "y"}, "anthropic"),
    ({"ANTHROPIC_API_KEY": "x", "LLM_PROVIDER": "openai"}, "openai"),
])
def test_select_provider(env, expected):
    assert select_provider(env) == expected

def test_select_provider_without_keys():
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        select_provider({})
```

- [ ] **Step 2: Run** `uv run pytest tests/test_agent.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement `emporio/agent.py`.** Manual loop: call `client.beta.messages.create(model, max_tokens=16000, system, tools, messages, output_config, betas, fallbacks)`; on `refusal` return `REFUSAL_TEXT`; on `tool_use` run every tool_use block and send **all** results in one user message; otherwise return joined text blocks. Pass the weekday name in Portuguese from a 7-item list (no locale dependency). System prompt (Portuguese or English, ≤ ~40 lines) covers: persona "assistente virtual da Empório da Música", tone from policy 7.1 (informal mas profissional, amigo que entende de música); current date/time and store hours so it can say when humans are back; always call a tool before stating price, stock, delivery or policy rules; show promo price with original price and %; PIX doesn't stack with promos; purchasable rules and suggest alternatives; orders need email or phone, never reveal other customers' data; the store sells only instruments — redirect accessories, politely decline unrelated topics; complaints → empathize and give contact; use the Global Constraints contact data; use `estimated_delivery` as receipt date for the 7-day window and say it's an estimate; don't invent anything not returned by tools.
- [ ] **Step 4: Run** `uv run pytest -v` — Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: Claude agent loop with tools and system prompt"`

---

### Task 5: OpenAI-compatible backend

**Files:**
- Create: `emporio/openai_agent.py`, `tests/test_openai_agent.py`

**Interfaces:**
- Consumes: Task 3 `tool_schemas`, `run_tool`; Task 4 `build_system_prompt`, `MAX_STEPS`, `FALLBACK_TEXT`.
- Produces: `class OpenAIAgent(store: Store, client=None, now: datetime | None = None)` — `client` defaults to `openai.OpenAI(base_url=env LLM_BASE_URL, api_key=env LLM_API_KEY)`, model from `LLM_MODEL`; `OpenAIAgent.reply(messages: list[dict], user_text: str) -> str` with the same contract as `ClaudeAgent.reply`. Stored history is OpenAI chat format **without** the system message (prepended on each call): assistant turns stored as `message.model_dump(mode="json", exclude_none=True)`, tool results as `{"role": "tool", "tool_call_id": ..., "content": ...}`. Tools converted from `tool_schemas` as `{"type": "function", "function": {"name", "description", "parameters": input_schema}}`. Tool-call `arguments` arrive as a JSON string; invalid JSON → error tool result.

- [ ] **Step 1: Write failing tests** in `tests/test_openai_agent.py` with a fake `client.chat.completions.create`:

```python
def test_tool_loop():
    client = FakeOpenAI([tool_call_response("get_policy", '{"topic": "hours"}'), text_response("Abrimos às 9h!")])
    messages = []
    assert OpenAIAgent(store, client).reply(messages, "Que horas abre?") == "Abrimos às 9h!"
    assert messages[2]["role"] == "tool" and "09:00" in messages[2]["content"]
    assert client.calls[0]["messages"][0]["role"] == "system"
    assert all(m["role"] != "system" for m in messages)
    assert json.dumps(messages)

def test_invalid_arguments_json():
    client = FakeOpenAI([tool_call_response("get_policy", "{not json"), text_response("ok")])
    assert OpenAIAgent(store, client).reply([], "x") == "ok"

def test_tools_converted():
    client = FakeOpenAI([text_response("oi")])
    OpenAIAgent(store, client).reply([], "oi")
    names = {t["function"]["name"] for t in client.calls[0]["tools"]}
    assert names == {"search_products", "get_order_status", "get_policy"}
```

- [ ] **Step 2: Run** `uv run pytest tests/test_openai_agent.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement `emporio/openai_agent.py`** (same loop shape as `ClaudeAgent`; `finish_reason == "tool_calls"` or non-empty `tool_calls` → run tools).
- [ ] **Step 4: Run** `uv run pytest -v` — Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: OpenAI-compatible backend as free fallback"`

---

### Task 6: CLI with persistence and transcript export

**Files:**
- Create: `emporio/cli.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: Task 4 `select_provider`, `make_agent`; Task 1 `load_store`.
- Produces:
  - `CONVERSATIONS_DIR = Path("conversations")`
  - `save(conv_id: str, provider: str, messages: list) -> Path`, `load(conv_id: str) -> tuple[str, list]` (JSON file `conversations/<id>.json` holding `{"id", "provider", "messages"}`)
  - `to_markdown(messages: list) -> str` — `**Cliente:** ...` / `**Assistente:** ...` lines; tool calls shown as `> 🔧 tool_name(args-json)`; tool results and thinking blocks omitted. Handles both Claude (content blocks) and OpenAI (`tool_calls`, `role: tool`) histories.
  - `main(argv: list[str] | None = None) -> None` — `emporio` starts a new chat (id = timestamp `YYYYmmdd-HHMMSS`), `--resume ID` (uses the provider stored in the file), `--export ID` (prints Markdown and exits). Prints provider and model at start. Prompt `Você: `; `sair`/EOF/Ctrl-C exits; saves after each turn; prints the id at start. Missing credentials (`select_provider` error, auth error or client init error) → one-line message, exit 1.

- [ ] **Step 1: Write failing tests** in `tests/test_cli.py`:

```python
def test_save_load_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "CONVERSATIONS_DIR", tmp_path)
    msgs = [{"role": "user", "content": "oi"}]
    cli.save("abc", "openai", msgs)
    assert cli.load("abc") == ("openai", msgs)

def test_markdown_shows_tool_calls_not_results():
    msgs = [
        {"role": "user", "content": "Que horas abre?"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "get_policy", "input": {"topic": "hours"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "SECRET"}]},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "Às 9h!"}]},
    ]
    md = cli.to_markdown(msgs)
    assert "**Cliente:** Que horas abre?" in md and 'get_policy({"topic": "hours"})' in md
    assert "**Assistente:** Às 9h!" in md and "SECRET" not in md

def test_markdown_openai_format():
    msgs = [
        {"role": "user", "content": "Que horas abre?"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "get_policy", "arguments": '{"topic": "hours"}'}}]},
        {"role": "tool", "tool_call_id": "1", "content": "SECRET"},
        {"role": "assistant", "content": "Às 9h!"},
    ]
    md = cli.to_markdown(msgs)
    assert 'get_policy({"topic": "hours"})' in md and "**Assistente:** Às 9h!" in md and "SECRET" not in md

def test_resumed_history_is_sent_unchanged(tmp_path, monkeypatch):
    # save a conversation, resume it via ClaudeAgent.reply with a FakeClient, assert the
    # first API call's messages start with the stored history exactly
```

- [ ] **Step 2: Run** `uv run pytest tests/test_cli.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement `emporio/cli.py`** with `argparse`.
- [ ] **Step 4: Run** `uv run pytest -v` — Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: terminal chat with saved conversations"`

---

### Task 7: Real runs and example conversations

First real API use. Iterate prompts on the free OpenAI-compatible endpoint (user picks which and provides `LLM_*` vars); record the final examples on Claude (`ANTHROPIC_API_KEY`, ~US$4 budget — keep reruns few).

**Files:**
- Create: `examples/01-violoes-ate-1000.md`, `examples/02-preco-takamine.md`, `examples/03-devolucao-pedido.md`, `examples/04-fora-do-escopo.md`, optionally `examples/05-promocao-parcelamento.md`

- [ ] **Step 1: Smoke test, on each provider** — `uv run emporio`, ask "Qual o endereço da loja?", exit, then `uv run emporio --resume <id>` and ask a follow-up. Expected: correct address with `(67) 3341-4444`; resume works without API errors (validates stored `model_dump` blocks are accepted back). If the API rejects stored blocks, fix serialization in `agent.py` and its test before continuing.
- [ ] **Step 2: Record scenarios**, exporting each with `uv run emporio --export <id> > examples/<file>.md`:
  1. "Quais opções de violões disponíveis custando até R$1000?" — lists only purchasable ones, mentions the out-of-stock Giannini GF-3D only as unavailable if at all.
  2. "Quanto custa o Takamine GD20?" then "e no PIX?" — R$2.199,00 and PIX R$2.089,05; installments.
  3. Return case (non-trivial): customer gives order 8 + email `anacarol.ferreira@coldmail.com` and wants to return it → agent checks order and returns policy, explains the 7-day rule counted from the estimated delivery (2026-02-28), i.e. outside the window today, and offers the defect/warranty route.
  4. Out of scope: asks for guitar strings and then a cake recipe → redirects accessories, declines the recipe.
  5. (optional) Kalani ukulele on sale: shows original price, 10%, R$323,10, says PIX discount doesn't stack, 4x interest-free.
- [ ] **Step 3: Review transcripts** against the expectations above; if an answer is wrong, adjust the prompt/tool description, rerun `uv run pytest`, re-record.
- [ ] **Step 4: Commit** — `git add examples emporio && git commit -m "docs: example conversations"`

---

### Task 8: README

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write README** (concise, English). Sections: what it is (2 lines); Setup & run (`uv sync`, Claude via `ANTHROPIC_API_KEY` or free via `LLM_BASE_URL`/`LLM_MODEL`/`LLM_API_KEY` with one tested example config, `LLM_PROVIDER`, `uv run emporio`, `--resume`, `--export`, `EMPORIO_MODEL`, `uv run pytest`); Architecture (the 3 tools table + one-paragraph flow); Technical decisions (function calling vs SQL vs RAG, Claude + any OpenAI-compatible endpoint and why no mid-conversation switching, model/effort/refusal fallback, manual loop, policies as Markdown sections, stdlib csv, JSON persistence, pricing in code); Data issues found and how they're handled (the spec's trap table); Assumptions; Known limitations & next steps (no real complaint ticketing, no human handoff, keyword search instead of semantic, no eval suite beyond examples, single-user CLI, no streaming); AI assistant usage (Claude Code: security/legitimacy check of files and company, brainstorming → spec → plan in `docs/superpowers/`, TDD execution, reviewing every change; what was decided by the author).
- [ ] **Step 2: Verify** every command in the README runs as written from a clean shell (`uv run pytest` passes; `uv run emporio --export <an example id>` works or is documented as needing a saved conversation).
- [ ] **Step 3: Commit** — `git commit -m "docs: README"`

Submission PDF for Google Forms (repo link + short summary, file named `<full name> - Senior AI Engineer`) is produced at the end with the user; not part of the repo.
