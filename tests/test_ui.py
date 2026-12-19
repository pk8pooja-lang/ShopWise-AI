"""UI tests: run the real Streamlit app headlessly (streamlit.testing.AppTest) and click through it."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 60


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOPWISE_DB", str(tmp_path / "ui.db"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    from database import db

    db.init_db()
    return db


def page(name: str) -> AppTest:
    return AppTest.from_file(str(ROOT / "views" / f"{name}.py"), default_timeout=TIMEOUT)


def no_exception(at: AppTest):
    assert not at.exception, [e.value for e in at.exception]


def button(at, label):
    return next(b for b in at.button if label in b.label)


# ------------------------------------------------------------ first-run flow
def test_first_run_shows_welcome_and_creates_business(env):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT).run()
    no_exception(at)
    assert any("Manage Smarter" in m.value for m in at.markdown)
    at.text_input[0].set_value("Ali General Store")
    at.button[0].click().run()  # form submit
    no_exception(at)
    assert env.get_profile()["name"] == "Ali General Store"


def test_welcome_rejects_empty_name(env):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT).run()
    at.button[0].click().run()
    assert env.get_profile() is None
    assert any("Business name" in e.value for e in at.error)


def test_welcome_with_demo_data(env):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT).run()
    at.text_input[0].set_value("Demo Mart")
    at.checkbox[0].check()
    at.button[0].click().run()
    no_exception(at)
    assert env.has_demo_data()


def test_full_app_loads_dashboard_after_setup(env):
    env.save_profile("Shop", "Grocery / General Store")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT).run()
    no_exception(at)
    assert any("Welcome back, Shop" in m.value for m in at.markdown)


# ------------------------------------------------- every page renders (empty DB)
PAGES = ["dashboard", "products", "inventory", "orders", "customers", "finance", "reports",
         "ai_assistant", "marketing", "settings"]


@pytest.mark.parametrize("name", PAGES)
def test_page_renders_with_empty_database(env, name):
    env.save_profile("Empty Shop", "Bakery")
    at = page(name).run()
    no_exception(at)


@pytest.mark.parametrize("name", PAGES)
def test_page_renders_with_demo_data(env, name):
    env.save_profile("Demo Shop", "Grocery / General Store")
    env.load_demo_data()
    at = page(name).run()
    no_exception(at)


def test_dashboard_numbers_match_database(env):
    env.save_profile("Shop", "Grocery")
    pid = env.add_product("Rice", "Grocery", 100, 150, 10, 2)
    env.create_order(None, [{"product_id": pid, "quantity": 2}], "Completed")
    at = page("dashboard").run()
    no_exception(at)
    html = " ".join(m.value for m in at.markdown).replace("\u00a0", " ")  # amounts use a non-breaking space
    assert "PKR 300" in html  # total sales
    assert "PKR 100" in html  # estimated profit (300 - 200)


# ------------------------------------------------------------ interactions
def test_add_product_through_form(env):
    env.save_profile("Shop", "Grocery")
    at = page("products").run()
    form_inputs = [t for t in at.text_input if "Product name" in t.label]
    form_inputs[0].set_value("Green Tea")
    at.number_input[0].set_value(100.0)
    at.number_input[1].set_value(150.0)
    at.number_input[2].set_value(12)
    button(at, "Save product").click().run()
    no_exception(at)
    assert env.list_products().iloc[0]["name"] == "Green Tea"


def test_add_product_form_shows_validation_error(env):
    env.save_profile("Shop", "Grocery")
    at = page("products").run()
    button(at, "Save product").click().run()  # empty name
    assert any("name is required" in e.value for e in at.error)
    assert env.list_products().empty


def test_csv_upload_widget_only_allows_csv(env):
    env.save_profile("Shop", "Grocery")
    at = page("products").run()
    assert len(at.get("file_uploader")) == 1
    assert at.get("file_uploader")[0].proto.type == [".csv"]  # Streamlit stores the extension with a dot


def test_order_flow_add_item_save_and_stock_drop(env):
    env.save_profile("Shop", "Grocery")
    pid = env.add_product("Rice", "Grocery", 100, 150, 10, 2)
    at = page("orders").run()
    no_exception(at)
    at.number_input[0].set_value(3)
    button(at, "Add to order").click().run()
    no_exception(at)
    assert at.session_state["cart"] == {pid: 3}
    button(at, "Save order").click().run()
    no_exception(at)
    assert env.get_product(pid)["quantity"] == 7
    assert len(env.list_orders()) == 1


def test_order_ui_blocks_quantity_above_stock(env):
    env.save_profile("Shop", "Grocery")
    pid = env.add_product("Rice", "Grocery", 100, 150, 4, 2)
    at = page("orders").run()
    at.number_input[0].set_value(5)
    button(at, "Add to order").click().run()
    assert any("Only 4" in e.value for e in at.error)
    assert not at.session_state["cart"]


def test_double_click_save_does_not_duplicate_order(env):
    env.save_profile("Shop", "Grocery")
    pid = env.add_product("Rice", "Grocery", 100, 150, 10, 2)
    at = page("orders").run()
    button(at, "Add to order").click().run()
    token = at.session_state["order_request_id"] if "order_request_id" in at.session_state else None
    button(at, "Save order").click().run()
    # simulate the same submission arriving again with the old token
    with pytest.raises(env.DuplicateOrderError):
        env.create_order(None, [{"product_id": pid, "quantity": 1}], "Completed", request_id=token)
    assert len(env.list_orders()) == 1 and env.get_product(pid)["quantity"] == 9


def test_status_update_to_completed_via_ui(env):
    env.save_profile("Shop", "Grocery")
    pid = env.add_product("Rice", "Grocery", 100, 150, 10, 2)
    oid = env.create_order(None, [{"product_id": pid, "quantity": 4}], "Pending")
    at = page("orders").run()
    sel = next(s for s in at.selectbox if s.label == "Change status to")
    sel.set_value("Completed")
    button(at, "Update status").click().run()
    no_exception(at)
    assert env.get_product(pid)["quantity"] == 6
    # pressing the same update again must not deduct twice
    at.run()
    sel = next(s for s in at.selectbox if s.label == "Change status to")
    sel.set_value("Completed")
    button(at, "Update status").click().run()
    assert env.get_product(pid)["quantity"] == 6


def test_expense_form(env):
    env.save_profile("Shop", "Grocery")
    at = page("finance").run()
    amount = next(n for n in at.number_input if "Amount" in n.label)
    amount.set_value(2500.0)
    button(at, "Save expense").click().run()
    no_exception(at)
    assert env.list_expenses().iloc[0]["amount"] == 2500


def test_customer_form_validation(env):
    env.save_profile("Shop", "Grocery")
    at = page("customers").run()
    at.text_input[1].set_value("Ali")
    at.text_input[2].set_value("abc")
    button(at, "Save customer").click().run()
    assert any("Phone" in e.value for e in at.error)
    assert env.list_customers().empty


def test_settings_save_and_demo_buttons(env):
    env.save_profile("Shop", "Grocery")
    at = page("settings").run()
    at.text_input[0].set_value("Renamed Shop")
    button(at, "Save settings").click().run()
    assert env.get_profile()["name"] == "Renamed Shop"
    button(at, "Add demo data").click().run()
    assert env.has_demo_data()
    button(at, "Remove demo data").click().run()
    assert not env.has_demo_data()


# ---------------------------------------------------------------- AI behaviour
def test_ai_pages_show_notice_without_key_but_do_not_crash(env):
    env.save_profile("Shop", "Grocery")
    for name in ("ai_assistant", "marketing"):
        at = page(name).run()
        no_exception(at)
        assert any("Groq API key" in w.value for w in at.warning)


def test_ai_assistant_with_mocked_groq(env, monkeypatch):
    env.save_profile("Shop", "Grocery")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    from utils import ai

    seen = {}

    def fake(history, snapshot, model, language):
        seen.update(snapshot=snapshot, model=model, language=language)
        return "Your stock looks fine."

    monkeypatch.setattr(ai, "ask_assistant", fake)
    at = page("ai_assistant").run()
    no_exception(at)
    at.chat_input[0].set_value("How is my stock?").run()
    no_exception(at)
    assert "Shop" in seen["snapshot"] and seen["language"] == "English"
    assert any("Your stock looks fine." in m.value for m in at.markdown)


def test_ai_failure_is_shown_as_friendly_error(env, monkeypatch):
    env.save_profile("Shop", "Grocery")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    from utils import ai

    def boom(*a, **k):
        raise ai.AIError("The free Groq limit was reached for now.")

    monkeypatch.setattr(ai, "ask_assistant", boom)
    at = page("ai_assistant").run()
    at.chat_input[0].set_value("hello").run()
    no_exception(at)
    assert any("limit" in e.value for e in at.error)


def test_marketing_with_mocked_groq(env, monkeypatch):
    env.save_profile("Shop", "Grocery")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    from utils import ai

    captured = {}

    def fake(product, details, kinds, language, model, tone, price):
        captured.update(product=product, language=language, kinds=kinds, price=price)
        return "## Caption\nFresh cake today!"

    monkeypatch.setattr(ai, "generate_marketing", fake)
    at = page("marketing").run()
    no_exception(at)
    next(t for t in at.text_input if "Product name" in t.label).set_value("Chocolate Cake")
    next(s for s in at.selectbox if s.label == "Language").set_value("Roman Urdu")
    button(at, "Generate").click().run()
    no_exception(at)
    assert captured["product"] == "Chocolate Cake" and captured["language"] == "Roman Urdu"
    assert any("Fresh cake today!" in m.value for m in at.markdown)
