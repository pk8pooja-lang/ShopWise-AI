"""Orders: create orders with a cart, view history, update status."""
import uuid

import streamlit as st

from database import db
from utils import calculations as calc
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("Orders", "Create customer orders and follow them until they are completed.", "🧾")

tab_new, tab_history = st.tabs(["➕ New order", "📋 Order history & status"])

# ---------------------------------------------------------------- new order
with tab_new:
    products = db.list_products()
    if products.empty:
        helpers.empty_state("Add some products first, then you can create orders.")
    else:
        in_stock = products[products["quantity"] > 0]
        by_id = {int(r.id): r for r in products.itertuples()}
        cart: dict = st.session_state.setdefault("cart", {})  # {product_id: quantity}
        cart = {pid: q for pid, q in cart.items() if pid in by_id}  # drop products deleted meanwhile
        st.session_state["cart"] = cart

        st.markdown("##### 1. Add products")
        if in_stock.empty:
            st.warning("Every product is out of stock. Update stock in the Inventory page first.")
        else:
            options = {int(r.id): r for r in in_stock.itertuples()}
            a, b, c = st.columns([3, 1, 1])
            pid = a.selectbox("Product", list(options), key="order_product", format_func=lambda i:
                              f"{options[i].name} · {helpers.money(options[i].selling_price, cur)} · stock {options[i].quantity}")
            qty = b.number_input("Quantity", min_value=1, step=1, value=1, key="order_qty")
            c.markdown("<div style='height:1.9rem'></div>", unsafe_allow_html=True)
            if c.button("Add to order", width="stretch"):
                wanted = cart.get(pid, 0) + int(qty)
                if wanted > options[pid].quantity:
                    st.error(f"Only {options[pid].quantity} of '{options[pid].name}' are in stock "
                             f"({cart.get(pid, 0)} already in this order).")
                else:
                    cart[pid] = wanted
                    st.rerun()

        st.markdown("##### 2. Order items")
        if not cart:
            helpers.empty_state("No items yet. Choose a product above and press “Add to order”.")
        else:
            total = 0.0
            for pid_in_cart, quantity in list(cart.items()):
                row = by_id[pid_in_cart]
                line_total = quantity * row.selling_price
                total += line_total
                x, y, z, w = st.columns([4, 1, 2, 1])
                x.write(row.name)
                y.write(f"× {quantity}")
                z.write(helpers.money(line_total, cur))
                if w.button("🗑️", key=f"remove_{pid_in_cart}", help="Remove from order"):
                    cart.pop(pid_in_cart)
                    st.rerun()
            st.markdown(f"### Order total: {helpers.money(total, cur)}")

            st.markdown("##### 3. Customer and status")
            customers = db.list_customers()
            customer_map = {int(r.id): f"{r.name} · {r.phone}" for r in customers.itertuples()}
            d, e = st.columns(2)
            customer_id = d.selectbox("Customer", [None] + list(customer_map), key="order_customer",
                                      format_func=lambda i: "Walk-in customer (no record)" if i is None else customer_map[i])
            status = e.selectbox("Status", db.ORDER_STATUSES, index=db.ORDER_STATUSES.index("Completed"), key="order_status")
            f, g = st.columns(2)
            order_date = f.date_input("Order date", value=calc.today(), max_value=calc.today(), key="order_date")
            notes = g.text_input("Notes (optional)", max_chars=300, key="order_notes")
            if status == "Completed":
                st.caption("✅ Completed orders reduce stock right away.")
            else:
                st.caption("ℹ️ Stock is reduced later, when you change this order to Completed.")

            request_id = st.session_state.setdefault("order_request_id", uuid.uuid4().hex)
            if st.button("💾 Save order", type="primary"):
                try:
                    order_id = db.create_order(customer_id, [{"product_id": p, "quantity": q} for p, q in cart.items()],
                                               status, order_date, notes, request_id=request_id)
                    st.session_state["cart"] = {}
                    st.session_state["order_request_id"] = uuid.uuid4().hex
                    helpers.flash("success", f"Order #{order_id} saved ({status}).")
                    st.rerun()
                except db.DuplicateOrderError:
                    st.session_state["cart"] = {}
                    st.session_state["order_request_id"] = uuid.uuid4().hex
                    helpers.flash("info", "That order was already saved, so it was not added twice.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            if st.button("Clear order"):
                st.session_state["cart"] = {}
                st.rerun()

# ---------------------------------------------------------------- history
with tab_history:
    a, b = st.columns([2, 2])
    statuses = a.multiselect("Status", db.ORDER_STATUSES, default=db.ORDER_STATUSES, key="hist_status")
    search = b.text_input("Search by customer or product", key="hist_search")
    orders = db.list_orders(statuses=statuses, search=search, limit=500)
    if orders.empty:
        helpers.empty_state("No orders match. New orders will appear here.")
    else:
        st.caption(f"{len(orders)} order(s)")
        st.dataframe(orders, hide_index=True, width="stretch",
                     column_config={"id": st.column_config.NumberColumn("Order #", format="%d"),
                                    "order_date": "Date", "customer": "Customer", "items": "Items",
                                    "total": st.column_config.NumberColumn(f"Total ({cur})", format="%.0f"),
                                    "status": "Status", "notes": "Notes"})
        st.download_button("⬇️ Download orders (CSV)", helpers.df_to_csv_bytes(orders), "shopwise_orders.csv", "text/csv")

        st.markdown("##### Open an order")
        labels = {int(r.id): f"#{r.id} · {r.order_date} · {r.customer} · {helpers.money(r.total, cur)} · {r.status}"
                  for r in orders.itertuples()}
        oid = st.selectbox("Order", list(labels), format_func=labels.get, key="hist_order")
        order, items = db.get_order(oid)
        if order:
            st.dataframe(items, hide_index=True, width="stretch",
                         column_config={"product": "Product", "quantity": "Qty",
                                        "unit_price": st.column_config.NumberColumn(f"Price ({cur})", format="%.2f"),
                                        "subtotal": st.column_config.NumberColumn(f"Subtotal ({cur})", format="%.2f")})
            with st.form(f"status_form_{oid}"):
                new_status = st.selectbox("Change status to", db.ORDER_STATUSES,
                                          index=db.ORDER_STATUSES.index(order["status"]))
                done = st.form_submit_button("Update status", type="primary")
            st.caption("Moving an order to **Completed** takes its items out of stock (once). "
                       "Moving a Completed order to another status puts them back.")
            if done:
                try:
                    changed = db.update_order_status(oid, new_status)
                    helpers.flash("success" if changed else "info",
                                  f"Order #{oid} is now {new_status}." if changed else "The status was already that.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            with st.expander("🗑️ Delete this order"):
                sure = st.checkbox("Yes, delete this order permanently", key=f"del_order_ok_{oid}")
                if st.button("Delete order", disabled=not sure, key=f"del_order_{oid}"):
                    try:
                        db.delete_order(oid)
                        helpers.flash("success", f"Order #{oid} deleted.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
