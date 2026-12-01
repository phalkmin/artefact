"""Store data loaded from the CSVs, plus the pricing rules from the policy manual."""

import csv
import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

PIX_DISCOUNT = 0.05
# (max installments, minimum installment value) from policy section 3.1
INSTALLMENT_TIERS = [(12, 100.0), (6, 80.0), (3, 50.0)]


@dataclass
class Product:
    id: int
    name: str
    category: str
    price: float
    description: str
    stock: int
    status: str
    specs: dict


@dataclass
class Store:
    products: dict[int, Product]
    categories: list[str]
    customers: dict[int, dict]
    orders: dict[int, dict]
    order_items: dict[int, list[tuple[int, int]]]
    promotions: dict[int, int]  # product_id -> best active discount %


def _read(data_dir: Path, table: str) -> list[dict]:
    with open(data_dir / f"desafio_tecnico_ai_eng - {table}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_store(data_dir: Path = DATA_DIR) -> Store:
    categories = {int(r["category_id"]): r["name"] for r in _read(data_dir, "categories")}
    products = {
        int(r["product_id"]): Product(
            id=int(r["product_id"]),
            name=r["name"],
            category=categories[int(r["category_id"])],
            price=float(r["price_brl"]),
            description=r["description"],
            stock=int(r["stock_quantity"]),
            status=r["status"],
            specs=json.loads(r["specs"]) if r["specs"] else {},
        )
        for r in _read(data_dir, "products")
    }
    order_items: dict[int, list[tuple[int, int]]] = {}
    for r in _read(data_dir, "order_items"):
        order_items.setdefault(int(r["order_id"]), []).append((int(r["product_id"]), int(r["quantity"])))
    promotions: dict[int, int] = {}
    for r in _read(data_dir, "promotions"):
        if r["is_active"] == "1":
            pid = int(r["product_id"])
            promotions[pid] = max(promotions.get(pid, 0), int(r["discount_percent"]))
    return Store(
        products=products,
        categories=list(categories.values()),
        customers={int(r["customer_id"]): r for r in _read(data_dir, "customers")},
        orders={int(r["order_id"]): r for r in _read(data_dir, "orders")},
        order_items=order_items,
        promotions=promotions,
    )


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def is_purchasable(p: Product) -> bool:
    return p.status == "active" and p.stock > 0


def promo_price(p: Product, store: Store) -> float | None:
    discount = store.promotions.get(p.id)
    return round(p.price * (1 - discount / 100), 2) if discount else None


def pix_price(p: Product, store: Store) -> float | None:
    # PIX discount doesn't stack with promotions (policy 6.2)
    return None if p.id in store.promotions else round(p.price * (1 - PIX_DISCOUNT), 2)


def _min_installment(n: int) -> float:
    return next(minimum for count, minimum in reversed(INSTALLMENT_TIERS) if n <= count)


def max_installments(amount: float) -> int:
    return next((n for n in range(12, 1, -1) if amount / n >= _min_installment(n)), 1)
