"""Tests for the business logic: stock, orders, profit, CSV import, validation."""
import threading
from datetime import timedelta

import pytest

from utils import calculations as calc


def make_product(db, name="Rice", buy=100, sell=150, qty=10, mn=2):
    return db.add_product(name, "Grocery", buy, sell, qty, mn)


# ---------------------------------------------------------------- products
def test_product_validation(db):
    with pytest.raises(ValueError, match="name is required"):
        db.add_product("  ", "x", 1, 2, 3)
    with pytest.raises(ValueError, match="Purchase price must be a number"):
        db.add_product("A", "x", "abc", 2, 3)
    with pytest.raises(ValueError, match="cannot be less than"):
        db.add_product("A", "x", -5, 2, 3)
    with pytest.raises(ValueError, match="whole number"):
        db.add_product("A", "x", 1, 2, 2.5)
    with pytest.raises(ValueError, match="normal number"):
        db.add_product("A", "x", "nan", 2, 3)


def test_duplicate_product_name_is_case_insensitive(db):
    make_product(db, "Rice")
    with pytest.raises(ValueError, match="already exists"):
        make_product(db, "rice")


def test_edit_search_filter_delete(db):
    pid = make_product(db, "Rice")
    make_product(db, "Soap")
    db.update_product(pid, "Basmati Rice", "Grocery", 100, 160, 8, 2)
    assert db.get_product(pid)["selling_price"] == 160
    assert list(db.list_products("basmati")["name"]) == ["Basmati Rice"]
    assert len(db.list_products(category="Grocery")) == 2
    assert len(db.list_products("100%")) == 0  # % is treated as text, not a wildcard
    db.delete_product(pid)
    assert db.get_product(pid) is None


def test_stock_adjustments(db):
    pid = make_product(db, qty=5)
    assert db.adjust_stock(pid, 3) == 8
    assert db.adjust_stock(pid, -8) == 0
    with pytest.raises(ValueError, match="only 0 in stock"):
        db.adjust_stock(pid, -1)
    db.set_stock(pid, 20)
    db.set_min_stock(pid, 4)
    p = db.get_product(pid)
    assert (p["quantity"], p["min_stock"]) == (20, 4)


def test_low_stock_detection(db):
    make_product(db, "A", qty=2, mn=5)
    make_product(db, "B", qty=50, mn=5)
    make_product(db, "C", qty=0, mn=5)
    low = db.low_stock_products()
    assert set(low["name"]) == {"A", "C"}
    status = dict(zip(db.list_products()["name"], db.list_products()["status"]))
    assert status == {"A": "Low stock", "B": "In stock", "C": "Out of stock"}


# ------------------------------------------------------------------ orders
def test_order_cannot_exceed_stock(db):
    pid = make_product(db, qty=5)
    with pytest.raises(ValueError, match="Not enough stock"):
        db.create_order(None, [{"product_id": pid, "quantity": 6}])
    # same product listed twice is added together before checking
    with pytest.raises(ValueError, match="Not enough stock"):
        db.create_order(None, [{"product_id": pid, "quantity": 3}, {"product_id": pid, "quantity": 3}])
    assert db.list_orders().empty  # nothing half-saved


def test_order_needs_items_and_valid_quantity(db):
    pid = make_product(db)
    with pytest.raises(ValueError, match="at least one product"):
        db.create_order(None, [])
    with pytest.raises(ValueError, match="cannot be less than"):
        db.create_order(None, [{"product_id": pid, "quantity": 0}])


def test_total_is_calculated_automatically(db):
    a, b = make_product(db, "A", sell=150), make_product(db, "B", sell=40)
    oid = db.create_order(None, [{"product_id": a, "quantity": 2}, {"product_id": b, "quantity": 3}])
    order, items = db.get_order(oid)
    assert order["total"] == 2 * 150 + 3 * 40
    assert len(items) == 2


def test_stock_reduced_only_when_completed_and_never_twice(db):
    pid = make_product(db, qty=10)
    oid = db.create_order(None, [{"product_id": pid, "quantity": 4}], status="Pending")
    assert db.get_product(pid)["quantity"] == 10  # pending does not touch stock
    db.update_order_status(oid, "Processing")
    assert db.get_product(pid)["quantity"] == 10
    assert db.update_order_status(oid, "Completed") is True
    assert db.get_product(pid)["quantity"] == 6
    assert db.update_order_status(oid, "Completed") is False  # no duplicate deduction
    assert db.get_product(pid)["quantity"] == 6


def test_order_created_as_completed_deducts_once(db):
    pid = make_product(db, qty=10)
    oid = db.create_order(None, [{"product_id": pid, "quantity": 3}], status="Completed")
    assert db.get_product(pid)["quantity"] == 7
    db.update_order_status(oid, "Completed")
    assert db.get_product(pid)["quantity"] == 7


def test_undoing_a_completed_order_restores_stock_once(db):
    pid = make_product(db, qty=10)
    oid = db.create_order(None, [{"product_id": pid, "quantity": 4}], status="Completed")
    db.update_order_status(oid, "Cancelled")
    assert db.get_product(pid)["quantity"] == 10
    db.update_order_status(oid, "Pending")  # cancelled -> pending must not restore again
    assert db.get_product(pid)["quantity"] == 10
    db.update_order_status(oid, "Completed")
    assert db.get_product(pid)["quantity"] == 6


def test_completing_fails_cleanly_when_stock_ran_out(db):
    pid = make_product(db, qty=5)
    first = db.create_order(None, [{"product_id": pid, "quantity": 4}], status="Pending")
    second = db.create_order(None, [{"product_id": pid, "quantity": 4}], status="Pending")
    db.update_order_status(first, "Completed")
    with pytest.raises(ValueError, match="Not enough stock"):
        db.update_order_status(second, "Completed")
    order, _ = db.get_order(second)
    assert order["status"] == "Pending" and order["stock_deducted"] == 0
    assert db.get_product(pid)["quantity"] == 1


def test_multi_item_failure_rolls_back_every_item(db):
    a, b = make_product(db, "A", qty=10), make_product(db, "B", qty=1)
    oid = db.create_order(None, [{"product_id": a, "quantity": 5}, {"product_id": b, "quantity": 1}])
    db.set_stock(b, 0)
    with pytest.raises(ValueError):
        db.update_order_status(oid, "Completed")
    assert db.get_product(a)["quantity"] == 10  # A was NOT reduced


def test_duplicate_submission_is_blocked(db):
    pid = make_product(db, qty=10)
    items = [{"product_id": pid, "quantity": 2}]
    db.create_order(None, items, "Completed", request_id="abc123")
    with pytest.raises(db.DuplicateOrderError):
        db.create_order(None, items, "Completed", request_id="abc123")
    assert len(db.list_orders()) == 1
    assert db.get_product(pid)["quantity"] == 8


def test_concurrent_completion_deducts_exactly_once(db):
    pid = make_product(db, qty=10)
    oid = db.create_order(None, [{"product_id": pid, "quantity": 4}], status="Pending")
    errors = []

    def worker():
        try:
            db.update_order_status(oid, "Completed")
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert db.get_product(pid)["quantity"] == 6


def test_delete_order_restores_stock(db):
    pid = make_product(db, qty=10)
    oid = db.create_order(None, [{"product_id": pid, "quantity": 4}], status="Completed")
    db.delete_order(oid)
    assert db.get_product(pid)["quantity"] == 10
    assert db.list_orders().empty


def test_deleting_a_product_keeps_order_history(db):
    pid = make_product(db, "Rice", qty=10)
    oid = db.create_order(None, [{"product_id": pid, "quantity": 2}], status="Completed")
    db.delete_product(pid)
    order, items = db.get_order(oid)
    assert items.iloc[0]["product"] == "Rice" and order["total"] == 300
    pending = None
    pid2 = make_product(db, "Soap", qty=5)
    pending = db.create_order(None, [{"product_id": pid2, "quantity": 1}], status="Pending")
    db.delete_product(pid2)
    with pytest.raises(ValueError, match="was deleted"):
        db.update_order_status(pending, "Completed")


def test_order_with_unknown_customer_rejected(db):
    pid = make_product(db)
    with pytest.raises(ValueError, match="customer"):
        db.create_order(9999, [{"product_id": pid, "quantity": 1}])


# --------------------------------------------------------------- customers
def test_customer_validation_and_history(db):
    with pytest.raises(ValueError, match="Phone"):
        db.add_customer("Ali", "abc")
    with pytest.raises(ValueError, match="Email"):
        db.add_customer("Ali", "0300-1234567", "not-an-email")
    cid = db.add_customer("Ali", "0300-1234567", "")  # email is optional
    assert db.get_customer(cid)["phone"] == "03001234567"
    pid = make_product(db, qty=10)
    db.create_order(cid, [{"product_id": pid, "quantity": 2}], "Completed")
    db.create_order(cid, [{"product_id": pid, "quantity": 1}], "Pending")
    row = db.list_customers("ali").iloc[0]
    assert row["orders"] == 2 and row["total_spent"] == 300  # only completed counts as spent
    assert len(db.list_orders(customer_id=cid)) == 2
    db.delete_customer(cid)
    assert (db.list_orders()["customer"] == "Walk-in customer").all()


# ----------------------------------------------------------------- finance
def test_revenue_is_not_profit(db):
    pid = make_product(db, buy=100, sell=150, qty=50)
    db.create_order(None, [{"product_id": pid, "quantity": 10}], "Completed")  # revenue 1500, cost 1000
    db.create_order(None, [{"product_id": pid, "quantity": 5}], "Pending")  # ignored
    db.create_order(None, [{"product_id": pid, "quantity": 5}], "Cancelled")  # ignored
    db.add_expense(calc.today(), "Rent", "", 200)
    s = db.summary()
    assert s["revenue"] == 1500 and s["cogs"] == 1000
    assert s["gross_profit"] == 500 and s["expenses"] == 200 and s["net_profit"] == 300
    assert s["orders_completed"] == 1


def test_profit_uses_cost_at_time_of_sale(db):
    pid = make_product(db, buy=100, sell=150, qty=50)
    db.create_order(None, [{"product_id": pid, "quantity": 2}], "Completed")
    db.update_product(pid, "Rice", "Grocery", 140, 200, 48, 2)  # prices change later
    s = db.summary()
    assert s["revenue"] == 300 and s["cogs"] == 200


def test_date_filtering_and_series(db):
    pid = make_product(db, buy=100, sell=150, qty=50)
    today = calc.today()
    db.create_order(None, [{"product_id": pid, "quantity": 1}], "Completed", order_date=today - timedelta(days=40))
    db.create_order(None, [{"product_id": pid, "quantity": 2}], "Completed", order_date=today)
    start = (today - timedelta(days=6)).isoformat()
    assert db.summary(start, today.isoformat())["revenue"] == 300
    assert db.summary()["revenue"] == 450
    series = db.profit_series(start, today.isoformat())
    assert len(series) == 7 and series["revenue"].sum() == 300
    weekly = calc.group_by_period(db.profit_series(None, None), "date", "W", ["revenue"])
    assert weekly["revenue"].sum() == 450


def test_dashboard_numbers_come_from_records(db):
    assert db.dashboard_stats()["products"] == 0
    pid = make_product(db, qty=3, mn=5)
    db.create_order(None, [{"product_id": pid, "quantity": 1}], "Completed")
    stats = db.dashboard_stats()
    assert stats["products"] == 1 and stats["total_orders"] == 1
    assert stats["revenue"] == 150 and stats["net_profit"] == 50 and stats["low_stock"] == 1
    levels = [lvl for lvl, _ in db.business_alerts()]
    assert "warning" in levels


def test_expense_validation(db):
    with pytest.raises(ValueError, match="Amount"):
        db.add_expense(calc.today(), "Rent", "", 0)
    with pytest.raises(ValueError, match="Date"):
        db.add_expense("31-12-2026", "Rent", "", 10)
    eid = db.add_expense(calc.today(), "Rent", "March", 500)
    assert len(db.list_expenses()) == 1
    db.delete_expense(eid)
    assert db.list_expenses().empty


def test_saved_reports(db):
    rid = db.save_report("Weekly", "Profit", "2026-12-01", "2026-12-07", {"net_profit": 10})
    assert db.list_saved_reports().iloc[0]["name"] == "Weekly"
    db.delete_saved_report(rid)
    assert db.list_saved_reports().empty


# --------------------------------------------------------------- CSV import
GOOD = b"name,category,purchase_price,selling_price,quantity,min_stock\nTea,Beverages,500,600,10,3\nSugar,Grocery,100,120,20,\n"


def test_csv_import_valid(db):
    valid, errors, total = db.parse_products_csv(GOOD)
    assert total == 2 and len(valid) == 2 and not errors
    assert valid.iloc[1]["min_stock"] == 5  # blank -> default from settings
    assert db.import_products(valid) == {"added": 2, "updated": 0, "skipped": 0}
    assert len(db.list_products()) == 2


def test_csv_reports_each_bad_row_with_row_number(db):
    bad = (b"name,category,purchase_price,selling_price,quantity\n"
           b"Tea,Bev,500,600,10\n"
           b",Bev,1,2,3\n"
           b"Milk,Dairy,abc,200,5\n"
           b"Eggs,Dairy,10,12,-4\n"
           b"Tea,Bev,1,2,3\n"
           b"Bread,Bakery,40,50,2.5\n")
    valid, errors, total = db.parse_products_csv(bad)
    assert total == 6 and list(valid["name"]) == ["Tea"]
    assert [e["row"] for e in errors] == [3, 4, 5, 6, 7]
    assert "Duplicate" in errors[3]["problem"]


def test_csv_import_skip_or_update_existing(db):
    make_product(db, "Tea", buy=1, sell=2, qty=1)
    valid, _, _ = db.parse_products_csv(GOOD)
    assert db.import_products(valid, update_existing=False) == {"added": 1, "updated": 0, "skipped": 1}
    assert db.import_products(valid, update_existing=True) == {"added": 0, "updated": 2, "skipped": 0}
    assert db.list_products("tea").iloc[0]["selling_price"] == 600


def test_csv_file_level_errors(db):
    with pytest.raises(ValueError, match="Missing column"):
        db.parse_products_csv(b"name,price\nTea,5\n")
    with pytest.raises(ValueError, match="no product rows"):
        db.parse_products_csv(b"name,category,purchase_price,selling_price,quantity\n")
    with pytest.raises(ValueError, match="too large"):
        db.parse_products_csv(b"x" * (db.MAX_CSV_BYTES + 1))
    with pytest.raises(ValueError):
        db.parse_products_csv(b"\x00\x01\x02 not a csv")


def test_csv_with_spaced_headers_and_commas_in_numbers(db):
    data = b'Name,Category,Purchase Price,Selling Price,Quantity\nTV,Electronics,"45,000","52,000",3\n'
    valid, errors, _ = db.parse_products_csv(data)
    assert not errors and valid.iloc[0]["selling_price"] == 52000


# ---------------------------------------------------------------- demo data
def test_demo_data_is_removable_and_leaves_real_data(db):
    real = make_product(db, "My Real Product", qty=10)
    db.add_expense(calc.today(), "Rent", "real", 999)
    counts = db.load_demo_data()
    assert counts["products"] > 5 and counts["orders"] > 10 and db.has_demo_data()
    db.clear_demo_data()
    assert not db.has_demo_data()
    assert list(db.list_products()["name"]) == ["My Real Product"]
    assert db.get_product(real)["quantity"] == 10
    assert db.list_orders().empty and len(db.list_expenses()) == 1 and db.list_customers().empty


def test_demo_stock_never_negative(db):
    db.load_demo_data()
    assert (db.list_products()["quantity"] >= 0).all()


def test_reset_all_data_keeps_profile(db):
    make_product(db)
    db.reset_all_data()
    assert db.list_products().empty and db.get_profile()["name"] == "Test Shop"


# ------------------------------------------------------------------ profile
def test_profile_validation(db):
    with pytest.raises(ValueError, match="Business name"):
        db.save_profile("A", "Grocery")
    with pytest.raises(ValueError, match="Currency"):
        db.save_profile("Shop", "Grocery", currency="rupees!!")
    with pytest.raises(ValueError, match="English"):
        db.save_profile("Shop", "Grocery", language="Klingon")
    db.save_profile("New Name", "Bakery", "USD", "Roman Urdu", "llama-3.1-8b-instant", False, 7)
    p = db.get_profile()
    assert (p["name"], p["currency"], p["language"], p["ai_enabled"], p["default_min_stock"]) == \
           ("New Name", "USD", "Roman Urdu", 0, 7)


def test_snapshot_only_contains_real_data(db):
    text = db.business_snapshot()
    assert "NO PRODUCT DATA" in text and "no completed sales" in text
    pid = make_product(db, "Rice", qty=1, mn=5)
    db.create_order(None, [{"product_id": pid, "quantity": 1}], "Completed")
    text = db.business_snapshot()
    assert "Rice" in text and "PKR 150" in text


def test_demo_shop_is_profitable_and_shows_both_stock_alerts(db):
    db.load_demo_data()
    assert db.summary()["net_profit"] > 0  # a demo should not open with a loss
    status = set(db.list_products()["status"])
    assert {"Out of stock", "Low stock", "In stock"} <= status
