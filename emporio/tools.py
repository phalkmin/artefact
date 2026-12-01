"""The three tools the agent can call, their schemas and a JSON dispatcher."""

import json
import re

from emporio.data import Store, is_purchasable, max_installments, normalize, pix_price, promo_price
from emporio.policies import TOPICS, get_policy

NOT_FOUND = "Pedido não encontrado ou contato não confere com o cadastro."


def search_products(
    store: Store,
    query: str | None = None,
    category: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    on_sale: bool = False,
    limit: int = 20,
) -> dict:
    tokens = normalize(query).split() if query else []
    results = []
    for p in store.products.values():
        promo = promo_price(p, store)
        price = promo or p.price
        text = normalize(f"{p.name} {p.description} {p.category}")
        if any(t not in text for t in tokens):
            continue
        if category and normalize(category) != normalize(p.category):
            continue
        if (min_price is not None and price < min_price) or (max_price is not None and price > max_price):
            continue
        if on_sale and promo is None:
            continue
        results.append({
            "id": p.id,
            "name": p.name,
            "category": p.category,
            "description": p.description,
            "specs": p.specs,
            "list_price": p.price,
            "discount_percent": store.promotions.get(p.id, 0),
            "promo_price": promo,
            "pix_price": pix_price(p, store),
            "max_installments": max_installments(price),
            "stock": p.stock,
            "status": p.status,
            "purchasable": is_purchasable(p),
        })
    # purchasable first, so unavailable items never push sellable ones past the limit
    results.sort(key=lambda r: (not r["purchasable"], r["promo_price"] or r["list_price"]))
    return {"total_found": len(results), "products": results[:limit]}


def _contact_matches(customer: dict, contact: str) -> bool:
    contact = contact.strip().lower()
    if "@" in contact:
        return contact == customer["email"].lower()
    digits = re.sub(r"\D", "", contact)
    if len(digits) == 13 and digits.startswith("55"):  # +55 country code
        digits = digits[2:]
    # exact match only: the contact is the customer's (weak) proof of identity
    return digits == re.sub(r"\D", "", customer["phone"])


def get_order_status(store: Store, email_or_phone: str, order_id: int | None = None) -> dict:
    matches = [c for c in store.customers.values() if _contact_matches(c, email_or_phone)]
    if len(matches) != 1:  # two customers share an email in the data; don't guess
        return {"error": NOT_FOUND}
    customer = matches[0]
    orders = [o for o in store.orders.values() if o["customer_id"] == customer["customer_id"]]
    if order_id is not None:
        orders = [o for o in orders if int(o["order_id"]) == int(order_id)]
    if not orders:
        return {"error": NOT_FOUND}
    return {
        "customer_first_name": customer["name"].split()[0],
        "orders": [
            {
                "order_id": int(o["order_id"]),
                "order_date": o["order_date"],
                "status": o["status"],
                "total_brl": float(o["total_brl"]),
                "payment_method": o["payment_method"],
                "tracking_code": o["tracking_code"] or None,
                "estimated_delivery": o["estimated_delivery"] or None,
                "notes": o["notes"] or None,
                "items": [
                    {"name": store.products[pid].name, "quantity": qty}
                    for pid, qty in store.order_items.get(int(o["order_id"]), [])
                ],
            }
            for o in orders
        ],
    }


def tool_schemas(store: Store) -> list[dict]:
    return [
        {
            "name": "search_products",
            "description": "Search the instrument catalog. Use for any question about products, prices, "
            "promotions, payment conditions of a product, stock or availability. "
            "Prices are in BRL; price filters apply to the price the customer pays. Returns up to 20 "
            "products, purchasable ones first; total_found tells if there are more (then narrow the search).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Words to match in name/description, e.g. 'takamine gd20' or 'nylon'."},
                    "category": {"type": "string", "enum": store.categories},
                    "min_price": {"type": "number"},
                    "max_price": {"type": "number"},
                    "on_sale": {"type": "boolean", "description": "Only products with an active promotion."},
                },
            },
        },
        {
            "name": "get_order_status",
            "description": "Look up a customer's orders (status, tracking, dates, items). Requires the full email or "
            "phone (with area code) registered by the customer; ask for it first. order_id is optional.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "email_or_phone": {"type": "string"},
                    "order_id": {"type": "integer"},
                },
                "required": ["email_or_phone"],
            },
        },
        {
            "name": "get_policy",
            "description": "Read a section of the store policy manual: store info/address, opening hours, "
            "payment methods and installments, returns and exchanges, shipping, promotion rules, "
            "warranty, privacy.",
            "input_schema": {
                "type": "object",
                "properties": {"topic": {"type": "string", "enum": list(TOPICS)}},
                "required": ["topic"],
            },
        },
    ]


def run_tool(store: Store, name: str, args: dict) -> str:
    tools = {
        "search_products": lambda **kw: search_products(store, **kw),
        "get_order_status": lambda **kw: get_order_status(store, **kw),
        "get_policy": get_policy,
    }
    try:
        result = tools[name](**args)
    except Exception as e:  # bad arguments from the model must not break the chat
        result = {"error": f"Invalid tool call {name}({args}): {e!r}"}
    return json.dumps(result, ensure_ascii=False)
