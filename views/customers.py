"""Customer management: add, search, edit, delete, and view order history."""
import streamlit as st

from database import db
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("Customers", "Keep customer details and see what each customer has ordered.", "👥")

tab_list, tab_add, tab_manage = st.tabs(["📋 All customers", "➕ Add customer", "🔎 Details & history"])

with tab_list:
    search = st.text_input("Search by name, phone or email", key="cust_search")
    customers = db.list_customers(search)
    if customers.empty:
        helpers.empty_state("No customers found. Add your first customer in the ➕ tab.")
    else:
        st.caption(f"{len(customers)} customer(s)")
        st.dataframe(customers[["name", "phone", "email", "orders", "total_spent"]], hide_index=True, width="stretch",
                     column_config={"name": "Name", "phone": "Phone", "email": "Email", "orders": "Orders",
                                    "total_spent": st.column_config.NumberColumn(f"Total spent ({cur})", format="%.0f")})
        st.download_button("⬇️ Download customers (CSV)",
                           helpers.df_to_csv_bytes(customers[["name", "phone", "email", "orders", "total_spent"]]),
                           "shopwise_customers.csv", "text/csv")

with tab_add:
    with st.form("add_customer_form", clear_on_submit=True):
        name = st.text_input("Customer name *", max_chars=80)
        phone = st.text_input("Phone number *", max_chars=20, placeholder="0300-1234567")
        email = st.text_input("Email (optional)", max_chars=120)
        saved = st.form_submit_button("Save customer", type="primary")
    if saved:
        try:
            db.add_customer(name, phone, email)
            helpers.flash("success", f"Saved customer '{name.strip()}'.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

with tab_manage:
    everyone = db.list_customers()
    if everyone.empty:
        helpers.empty_state("Add a customer first to see their details here.")
    else:
        labels = {int(r.id): f"{r.name} · {r.phone}" for r in everyone.itertuples()}
        cid = st.selectbox("Choose a customer", list(labels), format_func=labels.get, key="cust_pick")
        customer = db.get_customer(cid)
        row = everyone[everyone["id"] == cid].iloc[0]
        a, b = st.columns(2)
        with a:
            helpers.kpi_card("Orders", f"{int(row['orders'])}", "all statuses", "teal", "🧾")
        with b:
            helpers.kpi_card("Total spent", helpers.money(row["total_spent"], cur), "completed orders only", "green", "💰")

        st.markdown("##### Order history")
        history = db.list_orders(customer_id=cid)
        if history.empty:
            helpers.empty_state("This customer has no orders yet.")
        else:
            st.dataframe(history[["id", "order_date", "items", "total", "status"]], hide_index=True, width="stretch",
                         column_config={"id": st.column_config.NumberColumn("Order #", format="%d"),
                                        "order_date": "Date", "items": "Items",
                                        "total": st.column_config.NumberColumn(f"Total ({cur})", format="%.0f"),
                                        "status": "Status"})

        st.markdown("##### Edit details")
        with st.form(f"edit_customer_{cid}"):
            name = st.text_input("Name *", value=customer["name"], max_chars=80)
            phone = st.text_input("Phone *", value=customer["phone"], max_chars=20)
            email = st.text_input("Email (optional)", value=customer["email"] or "", max_chars=120)
            saved = st.form_submit_button("Save changes", type="primary")
        if saved:
            try:
                db.update_customer(cid, name, phone, email)
                helpers.flash("success", "Customer updated.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        with st.expander("🗑️ Delete this customer"):
            st.write("Their past orders are kept and will show as “Walk-in customer”.")
            sure = st.checkbox(f"Yes, delete {customer['name']}", key=f"cust_del_ok_{cid}")
            if st.button("Delete customer", disabled=not sure, key=f"cust_del_{cid}"):
                try:
                    db.delete_customer(cid)
                    helpers.flash("success", "Customer deleted.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
