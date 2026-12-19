"""Inventory: available stock, alerts, stock updates and minimum levels."""
import plotly.express as px
import streamlit as st

from database import db
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("Inventory", "See what is in stock, what is running low, and update quantities.", "🗃️")

products = db.list_products()
if products.empty:
    helpers.empty_state("You have no products yet. Add products first, then manage their stock here.")
    st.stop()

out = products[products["status"] == "Out of stock"]
low = products[products["status"] == "Low stock"]
if not out.empty:
    st.error("🚫 **Out of stock:** " + ", ".join(out["name"]))
if not low.empty:
    st.warning("⚠️ **Running low:** " + ", ".join(f"{r.name} ({r.quantity} left, minimum {r.min_stock})"
                                                 for r in low.itertuples()))
if out.empty and low.empty:
    st.success("All products are above their minimum stock level. 👍")

k1, k2, k3 = st.columns(3)
with k1:
    helpers.kpi_card("Items in stock", f"{int(products['quantity'].sum()):,}", f"across {len(products)} products", "teal", "📦")
with k2:
    helpers.kpi_card("Stock value (at cost)", helpers.money((products['quantity'] * products['purchase_price']).sum(), cur),
                     "what you paid for it", "green", "💵")
with k3:
    helpers.kpi_card("Needs attention", f"{len(out) + len(low)}", f"{len(out)} out · {len(low)} low",
                     "red" if len(out) else ("amber" if len(low) else "green"), "⚠️")

tab_view, tab_update, tab_min = st.tabs(["📋 Available stock", "🔄 Update stock", "🎯 Minimum levels"])

with tab_view:
    only = st.radio("Show", ["All", "Needs attention"], horizontal=True)
    view = products if only == "All" else products[products["status"] != "In stock"]
    st.dataframe(view[["name", "category", "quantity", "min_stock", "status"]], hide_index=True, width="stretch",
                 column_config={"name": "Product", "category": "Category", "quantity": "In stock",
                                "min_stock": "Minimum", "status": "Status"})
    st.caption("Stock goes down automatically when an order is marked **Completed** (only once per order).")

labels = {int(r.id): f"{r.name} (now {r.quantity})" for r in products.itertuples()}

with tab_update:
    with st.form("update_stock_form", clear_on_submit=True):
        pid = st.selectbox("Product", list(labels), format_func=labels.get)
        mode = st.radio("What do you want to do?",
                        ["➕ Add stock (new items arrived)", "➖ Remove stock (damaged or lost)",
                         "🔢 Set exact count (after counting the shelf)"])
        amount = st.number_input("Quantity", min_value=0, step=1, value=0)
        go = st.form_submit_button("Update stock", type="primary")
    if go:
        try:
            if mode.startswith("➕"):
                new_qty = db.adjust_stock(pid, amount)
            elif mode.startswith("➖"):
                new_qty = db.adjust_stock(pid, -amount)
            else:
                db.set_stock(pid, amount)
                new_qty = amount
            helpers.flash("success", f"Stock updated. {db.get_product(pid)['name']} now has {new_qty} in stock.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

with tab_min:
    st.write("The minimum level is the number at which ShopWise warns you to re-order.")
    with st.form("min_stock_form", clear_on_submit=True):
        pid = st.selectbox("Product", list(labels), format_func=labels.get, key="min_pid")
        value = st.number_input("New minimum stock level", min_value=0, step=1, value=int(profile["default_min_stock"]))
        go = st.form_submit_button("Save minimum level", type="primary")
    if go:
        try:
            db.set_min_stock(pid, value)
            helpers.flash("success", "Minimum level saved.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
