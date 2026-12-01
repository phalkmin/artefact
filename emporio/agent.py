"""System prompt, provider selection and the Claude tool-use loop."""

import json
import os
from collections.abc import Mapping
from datetime import datetime

from emporio.data import Store
from emporio.tools import run_tool, tool_schemas

MODEL = os.environ.get("EMPORIO_MODEL", "claude-opus-5-5")
MAX_STEPS = 8
# A provider-independent approximation; only API requests are bounded, not saved transcripts.
MAX_HISTORY_CHARS = 40_000
REFUSAL_TEXT = "Desculpe, não consigo ajudar com isso. Posso te ajudar com algo sobre nossos instrumentos?"
FALLBACK_TEXT = (
    "Ops, me enrolei aqui. Pode repetir a pergunta? Se preferir, fale com a equipe "
    "pelo WhatsApp (67) 3341-4444."
)
WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]

SYSTEM_PROMPT = """\
Você é o assistente virtual da Empório da Música, loja de instrumentos musicais em Campo Grande/MS \
(Rua 14 de Maio, 3200 — Centro, CEP 79202-333; WhatsApp/telefone (67) 3341-4444; \
e-mail contato@emporiodamusica.com.br).

Agora: {weekday}, {date}, {time} (horário de Campo Grande).
Horário da equipe: segunda a sexta 09:00–18:00, sábado 09:00–13:00, domingo e feriados fechado. \
Se o cliente precisar de um atendente fora desse horário, diga quando a equipe volta.

Tom: informal mas profissional, como um amigo que entende de música. Respostas curtas e claras, \
em português do Brasil. Cumprimente pelo nome quando souber.

Regras:
- Nunca informe preço, estoque, prazo, status de pedido ou regra da loja sem consultar uma ferramenta \
nesta conversa. Não invente nada que as ferramentas não retornaram.
- Produtos: use search_products. Só ofereça como disponível o que tiver purchasable=true. \
Se estiver esgotado, em pré-lançamento (coming_soon) ou descontinuado, diga isso e sugira alternativas disponíveis.
- Promoções: mostre preço original, percentual e preço final. O desconto de 5% no PIX não vale \
sobre preço promocional. Só existem as promoções retornadas pela ferramenta.
- Parcelamento: use max_installments da ferramenta (sem juros).
- Regras da loja (horário, endereço, pagamento, trocas, frete, garantia, privacidade): use get_policy.
- Pedidos: peça o e-mail ou telefone do cadastro antes de chamar get_order_status. Nunca revele dados \
de outros clientes. Se não encontrar, diga que não localizou com esses dados.
- Prazos de devolução/troca: a base não tem a data real de entrega. Só para pedidos com status "delivered", \
use estimated_delivery como data de recebimento e deixe claro que é uma estimativa. Se o status for "shipped", \
o pedido ainda consta em trânsito: informe isso e o rastreio, não calcule prazo e oriente a falar com a equipe.
- Escopo: a loja vende só instrumentos musicais. Acessórios (cordas, cabos, palhetas, pedais, \
amplificadores, cases) não são vendidos; explique com gentileza. Assuntos fora da loja: recuse \
educadamente e volte ao tema.
- Reclamações: acolha com empatia e oriente a falar com a equipe pelo WhatsApp ou e-mail \
(retorno em até 24 horas úteis).
"""


def build_system_prompt(now: datetime) -> str:
    return SYSTEM_PROMPT.format(
        weekday=WEEKDAYS[now.weekday()], date=now.strftime("%d/%m/%Y"), time=now.strftime("%H:%M")
    )


def bounded_history(messages: list[dict], max_chars: int = MAX_HISTORY_CHARS) -> list[dict]:
    """Keep the newest whole customer interactions within an approximate size budget."""
    starts = [
        i for i, message in enumerate(messages)
        if message["role"] == "user" and isinstance(message.get("content"), str)
    ]
    if not starts:
        return list(messages)
    selected: list[dict] = []
    size = 0
    for i in range(len(starts) - 1, -1, -1):
        end = starts[i + 1] if i + 1 < len(starts) else len(messages)
        interaction = messages[starts[i]:end]
        interaction_size = len(json.dumps(interaction, ensure_ascii=False))
        if selected and size + interaction_size > max_chars:
            break
        selected[:0] = interaction
        size += interaction_size
    return selected


def select_provider(env: Mapping[str, str] = os.environ) -> str:
    if env.get("LLM_PROVIDER"):
        return env["LLM_PROVIDER"]
    if env.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if env.get("LLM_API_KEY"):
        return "openai"
    raise RuntimeError("Set ANTHROPIC_API_KEY (Claude) or LLM_API_KEY + LLM_BASE_URL + LLM_MODEL (OpenAI-compatible).")


def make_agent(store: Store, provider: str):
    if provider == "anthropic":
        return ClaudeAgent(store)
    if provider == "openai":
        from emporio.openai_agent import OpenAIAgent

        return OpenAIAgent(store)
    raise RuntimeError(f"Unknown provider {provider!r}; use 'anthropic' or 'openai'.")


class ClaudeAgent:
    def __init__(self, store: Store, client=None, now: datetime | None = None):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.store, self.client = store, client
        self.system = build_system_prompt(now or datetime.now())
        self.tools = tool_schemas(store)

    def reply(self, messages: list[dict], user_text: str) -> str:
        messages.append({"role": "user", "content": user_text})
        for _ in range(MAX_STEPS):
            response = self.client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                system=self.system,
                tools=self.tools,
                messages=bounded_history(messages),
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            if response.stop_reason == "refusal":
                return REFUSAL_TEXT
            messages.append({
                "role": "assistant",
                "content": [b.model_dump(mode="json", exclude_none=True) for b in response.content],
            })
            tool_calls = [b for b in response.content if b.type == "tool_use"]
            if not tool_calls:
                return "".join(b.text for b in response.content if b.type == "text")
            messages.append({
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": b.id, "content": run_tool(self.store, b.name, b.input)}
                    for b in tool_calls
                ],
            })
        return FALLBACK_TEXT
