import json

from emporio.data import load_store
from emporio.tools import NOT_FOUND, get_order_status, run_tool, search_products, tool_schemas

store = load_store()


def found(**kw):
    return search_products(store, **kw)["products"]


def test_budget_search_violoes():
    r = search_products(store, category="Violões", max_price=1000)
    assert r["total_found"] == 14
    ids = [p["id"] for p in r["products"]]
    assert ids[0] == 83  # cheapest purchasable first
    assert {82, 91, 112} <= set(ids)  # were cut off when unavailable items took slots
    assert [p["purchasable"] for p in r["products"]][-2:] == [False, False]  # unavailable last


def test_limit_reports_total():
    r = search_products(store, category="Violões", limit=5)
    assert len(r["products"]) == 5 and r["total_found"] == 35


def test_accent_and_case_insensitive():
    assert found(query="TAKAMINE gd20")[0]["list_price"] == 2199
    assert found(query="violao")  # matches "Violão" in descriptions


def test_unavailable_products_flagged():
    p = found(query="Giannini GF-3D")[0]
    assert p["purchasable"] is False and p["stock"] == 0


def test_promo_fields():
    p = found(query="Kalani KAL-700T")[0]
    assert (p["discount_percent"], p["promo_price"], p["pix_price"], p["max_installments"]) == (10, 323.1, None, 4)


def test_on_sale_filter():
    assert {p["id"] for p in found(on_sale=True)} == {127, 121, 90, 94}


def test_order_by_email_and_id():
    r = get_order_status(store, "ANACAROL.ferreira@coldmail.com", 8)
    assert r["orders"][0]["status"] == "shipped" and r["orders"][0]["tracking_code"] == "BRJL5544332BR"
    assert r["customer_first_name"] == "Ana"


def test_orders_by_phone_only():
    r = get_order_status(store, "67984321098")
    assert sorted(o["order_id"] for o in r["orders"]) == [1, 19]


def test_wrong_contact_and_missing_order_look_the_same():
    a = get_order_status(store, "lucas.mendes@jmail.com", 8)  # real order, wrong customer
    b = get_order_status(store, "lucas.mendes@jmail.com", 999)
    assert a == b == {"error": NOT_FOUND}


def test_run_tool_errors_are_json():
    assert "error" in json.loads(run_tool(store, "nope", {}))
    assert "error" in json.loads(run_tool(store, "get_policy", {"topic": "nope"}))


def test_run_tool_policy():
    assert "PIX" in json.loads(run_tool(store, "get_policy", {"topic": "payment"}))


def test_schemas():
    schemas = {s["name"]: s for s in tool_schemas(store)}
    assert set(schemas) == {"search_products", "get_order_status", "get_policy"}
    assert "Violões" in schemas["search_products"]["input_schema"]["properties"]["category"]["enum"]
    assert schemas["get_order_status"]["input_schema"]["required"] == ["email_or_phone"]


def test_phone_must_match_fully():
    assert get_order_status(store, "98432-1098") == {"error": NOT_FOUND}  # no area code
    assert get_order_status(store, "4321098") == {"error": NOT_FOUND}
    assert sorted(o["order_id"] for o in get_order_status(store, "+55 (67) 98432-1098")["orders"]) == [1, 19]


def test_wrong_argument_types_become_errors():
    assert "error" in json.loads(run_tool(store, "get_order_status", {"email_or_phone": 67984321098}))
    assert "error" in json.loads(run_tool(store, "search_products", {"query": 123}))


def test_shared_email_is_ambiguous():
    # customers 11 and 43 share this email; neither should see the other's orders
    assert get_order_status(store, "bruno.martins@jmail.com") == {"error": NOT_FOUND}
    assert get_order_status(store, "(67) 98543-2109")["orders"][0]["order_id"] == 10
