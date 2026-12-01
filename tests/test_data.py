import pytest

from emporio.data import is_purchasable, load_store, max_installments, normalize, pix_price, promo_price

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
    assert not is_purchasable(store.products[96])  # active, stock 0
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
