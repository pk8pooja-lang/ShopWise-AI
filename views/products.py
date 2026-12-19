"""Product management: list, add, edit, delete, search, filter and CSV import."""
import pandas as pd
import streamlit as st

from database import db
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("Products", "Add, edit, search and import everything you sell.", "📦")

NEW_CATEGORY = "➕ New category…"
EXPORT_COLUMNS = ["name", "category", "purchase_price", "selling_price", "quantity", "min_stock"]

tab_all, tab_add, tab_edit, tab_import = st.tabs(["📋 All products", "➕ Add product", "✏️ Edit / Delete", "📥 Import CSV"])

# ---------------------------------------------------------------- all products
with tab_all:
    c1, c2 = st.columns([2, 1])
    search = c1.text_input("Search", placeholder="Type part of a product name…", key="prod_search")
    category = c2.selectbox("Category", ["All categories"] + db.list_categories(), key="prod_category")
    df = db.list_products(search, None if category == "All categories" else category)
    if df.empty:
        helpers.empty_state("No products found. Add one in the ➕ tab or import a CSV file.")
    else:
        st.caption(f"Showing {len(df)} product(s)")
        st.dataframe(
            df[["name", "category", "purchase_price", "selling_price", "margin_pct", "quantity", "min_stock", "status"]],
            hide_index=True, width="stretch",
            column_config={
                "name": "Product", "category": "Category",
                "purchase_price": st.column_config.NumberColumn(f"Purchase price ({cur})", format="%.2f"),
                "selling_price": st.column_config.NumberColumn(f"Selling price ({cur})", format="%.2f"),
                "margin_pct": st.column_config.NumberColumn("Margin %", format="%.0f"),
                "quantity": "In stock", "min_stock": "Minimum", "status": "Stock status"})
        st.download_button("⬇️ Download product list (CSV)", helpers.df_to_csv_bytes(df[EXPORT_COLUMNS]),
                           "shopwise_products.csv", "text/csv")

# ---------------------------------------------------------------- add product
with tab_add:
    categories = db.list_categories()
    with st.form("add_product_form", clear_on_submit=True):
        name = st.text_input("Product name *", max_chars=100)
        a, b = st.columns(2)
        choice = a.selectbox("Category", categories + [NEW_CATEGORY])
        new_category = b.text_input("New category name (only if you chose ➕ New category)", max_chars=50)
        c, d = st.columns(2)
        purchase = c.number_input(f"Purchase price ({cur}) *", min_value=0.0, step=1.0, format="%.2f")
        selling = d.number_input(f"Selling price ({cur}) *", min_value=0.0, step=1.0, format="%.2f")
        e, f = st.columns(2)
        quantity = e.number_input("Quantity in stock *", min_value=0, step=1, value=0)
        min_stock = f.number_input("Minimum stock (alert level)", min_value=0, step=1,
                                   value=int(profile["default_min_stock"]))
        submitted = st.form_submit_button("Save product", type="primary")
    if submitted:
        final_category = (new_category.strip() or "General") if choice == NEW_CATEGORY else choice
        try:
            db.add_product(name, final_category, purchase, selling, quantity, min_stock)
            helpers.flash("success", f"Saved '{name.strip()}'.")
            if selling < purchase:
                helpers.flash("warning", "Heads up: the selling price is lower than the purchase price, "
                                         "so you lose money on every sale.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

# ---------------------------------------------------------------- edit / delete
with tab_edit:
    everything = db.list_products()
    if everything.empty:
        helpers.empty_state("There are no products to edit yet.")
    else:
        labels = {int(r.id): f"{r.name} (stock: {r.quantity})" for r in everything.itertuples()}
        pid = st.selectbox("Choose a product", list(labels), format_func=labels.get, key="edit_product_id")
        product = db.get_product(pid)
        with st.form(f"edit_form_{pid}"):
            name = st.text_input("Product name *", value=product["name"], max_chars=100)
            category = st.text_input("Category", value=product["category"], max_chars=50)
            c, d = st.columns(2)
            purchase = c.number_input(f"Purchase price ({cur})", min_value=0.0, step=1.0, format="%.2f",
                                      value=float(product["purchase_price"]))
            selling = d.number_input(f"Selling price ({cur})", min_value=0.0, step=1.0, format="%.2f",
                                     value=float(product["selling_price"]))
            e, f = st.columns(2)
            quantity = e.number_input("Quantity in stock", min_value=0, step=1, value=int(product["quantity"]))
            min_stock = f.number_input("Minimum stock", min_value=0, step=1, value=int(product["min_stock"]))
            saved = st.form_submit_button("Save changes", type="primary")
        if saved:
            try:
                db.update_product(pid, name, category, purchase, selling, quantity, min_stock)
                helpers.flash("success", "Product updated.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

        with st.expander("🗑️ Delete this product"):
            st.write("Old orders keep their history. Pending orders that contain this product can no longer be completed.")
            confirm = st.checkbox(f"Yes, delete '{product['name']}'", key=f"confirm_delete_{pid}")
            if st.button("Delete product", disabled=not confirm, key=f"delete_{pid}"):
                try:
                    db.delete_product(pid)
                    helpers.flash("success", f"Deleted '{product['name']}'.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

# ---------------------------------------------------------------- CSV import
with tab_import:
    st.markdown("Upload a **CSV** file to add many products at once. Required columns: "
                "`name`, `category`, `purchase_price`, `selling_price`, `quantity`. "
                "Optional: `min_stock`.")
    template = pd.DataFrame([["Basmati Rice 5kg", "Grocery", 1450, 1690, 40, 10],
                             ["Bath Soap", "Personal Care", 85, 115, 100, 20]], columns=EXPORT_COLUMNS)
    st.download_button("⬇️ Download CSV template", helpers.df_to_csv_bytes(template),
                       "shopwise_product_template.csv", "text/csv")
    upload = st.file_uploader("Choose a CSV file (max 2 MB)", type=["csv"], accept_multiple_files=False)
    if upload is not None:
        try:
            valid, errors, total = db.parse_products_csv(upload.getvalue(), int(profile["default_min_stock"]))
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.write(f"Checked **{total}** row(s): ✅ **{len(valid)}** ready to import, "
                     f"❌ **{len(errors)}** with problems.")
            if errors:
                st.error("These rows will be skipped. Fix them in your file and upload again if you need them:")
                st.dataframe(pd.DataFrame(errors).rename(columns={"row": "Row in file", "product": "Product",
                                                                  "problem": "Problem"}),
                             hide_index=True, width="stretch")
            if not valid.empty:
                st.markdown("**Preview of rows that will be imported**")
                st.dataframe(valid, hide_index=True, width="stretch")
                mode = st.radio("If a product with the same name already exists:",
                                ["Skip it (keep my current data)", "Update it with the file's values"])
                if st.button(f"Import {len(valid)} product(s)", type="primary"):
                    result = db.import_products(valid, update_existing=mode.startswith("Update"))
                    helpers.flash("success", f"Import finished: {result['added']} added, "
                                             f"{result['updated']} updated, {result['skipped']} skipped.")
                    st.rerun()
