"""Reports & analytics: sales, expenses, profit, inventory, with CSV export."""
import plotly.graph_objects as go
import streamlit as st

from database import db
from utils import calculations as calc
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("Reports & Analytics", "Pick a period, explore the charts, and download any report as CSV.", "📈")

d_from, d_to, label = helpers.date_filter("rep", default="Last 30 days")
tab_sales, tab_exp, tab_profit, tab_inv, tab_saved = st.tabs(
    ["💰 Sales", "🧾 Expenses", "📈 Estimated profit", "🗃️ Inventory", "💾 Saved reports"])


def save_box(kind: str, data: dict, key: str) -> None:
    """Small 'save this summary' control used by the report tabs."""
    with st.expander("💾 Save this summary"):
        name = st.text_input("Report name", value=f"{kind} · {label}", max_chars=80, key=f"{key}_name")
        if st.button("Save summary", key=f"{key}_btn"):
            try:
                db.save_report(name, kind, d_from, d_to, data)
                helpers.flash("success", "Report summary saved. Find it in the “Saved reports” tab.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


# ---------------------------------------------------------------- sales
with tab_sales:
    summary = db.summary(d_from, d_to)
    items = db.completed_items(d_from, d_to)
    c = st.columns(3)
    with c[0]:
        helpers.kpi_card("Sales (revenue)", helpers.money(summary["revenue"], cur), label, "teal", "💰")
    with c[1]:
        helpers.kpi_card("Completed orders", f"{summary['orders_completed']:,}", "in this period", "teal", "🧾")
    with c[2]:
        helpers.kpi_card("Units sold", f"{summary['units_sold']:,}", "items", "green", "📦")
    if items.empty:
        helpers.empty_state("No completed sales in this period.")
    else:
        freq_label = st.radio("Chart by", ["Daily", "Weekly", "Monthly"], horizontal=True, key="sales_freq")
        freq = {"Daily": "D", "Weekly": "W", "Monthly": "M"}[freq_label]
        grouped = calc.group_by_period(items, "order_date", freq, ["revenue"])
        fig = go.Figure(go.Bar(x=[calc.period_label(p, freq) for p in grouped["period"]], y=grouped["revenue"],
                               marker_color=helpers.TEAL, name="Revenue"))
        fig.update_yaxes(title_text=cur)
        left, right = st.columns(2)
        with left:
            st.plotly_chart(helpers.style_fig(fig, 320), width="stretch")
        with right:
            top = db.top_products(d_from, d_to, 8)
            fig2 = go.Figure(go.Bar(x=top["revenue"], y=top["product"], orientation="h", marker_color=helpers.GREEN))
            fig2.update_layout(title="Top products by revenue", yaxis=dict(autorange="reversed"))
            st.plotly_chart(helpers.style_fig(fig2, 320), width="stretch")
        table = items[["order_date", "order_id", "product", "quantity", "unit_price", "revenue"]]
        st.dataframe(table.iloc[::-1], hide_index=True, width="stretch",
                     column_config={"order_date": "Date", "order_id": st.column_config.NumberColumn("Order #", format="%d"),
                                    "product": "Product", "quantity": "Qty",
                                    "unit_price": st.column_config.NumberColumn(f"Price ({cur})", format="%.2f"),
                                    "revenue": st.column_config.NumberColumn(f"Revenue ({cur})", format="%.2f")})
        st.download_button("⬇️ Download sales report (CSV)", helpers.df_to_csv_bytes(table), "shopwise_sales_report.csv",
                           "text/csv", key="dl_sales")
    save_box("Sales", {k: summary[k] for k in ("revenue", "orders_completed", "units_sold")}, "save_sales")

# ---------------------------------------------------------------- expenses
with tab_exp:
    expenses = db.list_expenses(d_from, d_to)
    cats = db.expenses_by_category(d_from, d_to)
    helpers.kpi_card("Total expenses", helpers.money(expenses["amount"].sum(), cur), f"{len(expenses)} expense(s) · {label}",
                     "amber", "🧾")
    if expenses.empty:
        helpers.empty_state("No expenses recorded in this period.")
    else:
        left, right = st.columns(2)
        with left:
            fig = go.Figure(go.Pie(labels=cats["category"], values=cats["amount"], hole=0.5,
                                   marker=dict(colors=[helpers.AMBER, helpers.TEAL, helpers.GREEN, "#3B82A0", helpers.RED,
                                                       "#8E6BBF", "#C9A227", "#5B7A74", "#9CCDC3", "#E3B7A0"])))
            fig.update_layout(title="Where the money went")
            st.plotly_chart(helpers.style_fig(fig, 320), width="stretch")
        with right:
            daily = calc.group_by_period(expenses, "expense_date", "D", ["amount"])
            fig2 = go.Figure(go.Bar(x=daily["period"], y=daily["amount"], marker_color=helpers.AMBER))
            fig2.update_layout(title="Expenses over time")
            fig2.update_yaxes(title_text=cur)
            st.plotly_chart(helpers.style_fig(fig2, 320), width="stretch")
        st.dataframe(expenses, hide_index=True, width="stretch",
                     column_config={"id": st.column_config.NumberColumn("ID", format="%d"), "expense_date": "Date",
                                    "category": "Category", "description": "Description",
                                    "amount": st.column_config.NumberColumn(f"Amount ({cur})", format="%.2f")})
        st.download_button("⬇️ Download expense report (CSV)", helpers.df_to_csv_bytes(expenses),
                           "shopwise_expense_report.csv", "text/csv", key="dl_exp")
    save_box("Expenses", {"total_expenses": float(expenses["amount"].sum()), "count": len(expenses)}, "save_exp")

# ---------------------------------------------------------------- profit
with tab_profit:
    s = db.summary(d_from, d_to)
    c = st.columns(4)
    with c[0]:
        helpers.kpi_card("Revenue", helpers.money(s["revenue"], cur), "money from sales", "teal", "💰")
    with c[1]:
        helpers.kpi_card("Product cost", helpers.money(s["cogs"], cur), "cost of items sold", "amber", "📦")
    with c[2]:
        helpers.kpi_card("Expenses", helpers.money(s["expenses"], cur), "business costs", "amber", "🧾")
    with c[3]:
        helpers.kpi_card("Estimated profit", helpers.money(s["net_profit"], cur), f"{s['net_margin_pct']:.0f}% margin",
                         "green" if s["net_profit"] >= 0 else "red", "📈")
    series = db.profit_series(d_from, d_to)
    freq_label = st.radio("Group by", ["Daily", "Weekly", "Monthly"], horizontal=True, key="profit_freq", index=1)
    freq = {"Daily": "D", "Weekly": "W", "Monthly": "M"}[freq_label]
    grouped = calc.group_by_period(series, "date", freq, ["revenue", "cogs", "expenses", "profit"])
    if grouped.empty or (grouped[["revenue", "expenses"]].sum().sum() == 0):
        helpers.empty_state("No completed sales or expenses in this period.")
    else:
        names = [calc.period_label(p, freq) for p in grouped["period"]]
        fig = go.Figure()
        fig.add_scatter(x=names, y=grouped["revenue"], name="Revenue", mode="lines+markers", line=dict(color=helpers.TEAL))
        fig.add_scatter(x=names, y=grouped["profit"], name="Estimated profit", mode="lines+markers",
                        line=dict(color=helpers.GREEN, width=3))
        fig.update_yaxes(title_text=cur)
        st.plotly_chart(helpers.style_fig(fig), width="stretch")
        table = grouped.copy()
        table["period"] = names
        table = table.rename(columns={"period": "Period", "revenue": "Revenue", "cogs": "Product cost",
                                      "expenses": "Expenses", "profit": "Estimated profit"})
        st.dataframe(table, hide_index=True, width="stretch")
        st.download_button("⬇️ Download profit report (CSV)", helpers.df_to_csv_bytes(table),
                           "shopwise_profit_report.csv", "text/csv", key="dl_profit")
    st.caption("Profit here = sales − cost of the products sold − expenses. It is an estimate based on the records you entered.")
    save_box("Profit", {k: s[k] for k in ("revenue", "cogs", "expenses", "net_profit")}, "save_profit")

# ---------------------------------------------------------------- inventory
with tab_inv:
    inv = db.inventory_report()
    if inv.empty:
        helpers.empty_state("No products yet.")
    else:
        c = st.columns(3)
        with c[0]:
            helpers.kpi_card("Stock value (cost)", helpers.money(inv["stock_value_cost"].sum(), cur), "what you paid", "teal", "💵")
        with c[1]:
            helpers.kpi_card("Stock value (selling)", helpers.money(inv["stock_value_retail"].sum(), cur), "if all sold", "green", "🏷️")
        with c[2]:
            helpers.kpi_card("Needs attention", f"{(inv['status'] != 'In stock').sum()}", "low or out of stock", "amber", "⚠️")
        by_cat = inv.groupby("category")["stock_value_cost"].sum().reset_index().sort_values("stock_value_cost", ascending=False)
        fig = go.Figure(go.Bar(x=by_cat["category"], y=by_cat["stock_value_cost"], marker_color=helpers.TEAL))
        fig.update_layout(title="Stock value by category (at cost)")
        fig.update_yaxes(title_text=cur)
        st.plotly_chart(helpers.style_fig(fig, 320), width="stretch")
        table = inv[["name", "category", "quantity", "min_stock", "status", "purchase_price", "selling_price",
                     "stock_value_cost", "stock_value_retail", "potential_profit"]]
        st.dataframe(table, hide_index=True, width="stretch",
                     column_config={"name": "Product", "category": "Category", "quantity": "In stock",
                                    "min_stock": "Minimum", "status": "Status",
                                    "purchase_price": st.column_config.NumberColumn("Purchase price", format="%.2f"),
                                    "selling_price": st.column_config.NumberColumn("Selling price", format="%.2f"),
                                    "stock_value_cost": st.column_config.NumberColumn("Value at cost", format="%.0f"),
                                    "stock_value_retail": st.column_config.NumberColumn("Value at selling price", format="%.0f"),
                                    "potential_profit": st.column_config.NumberColumn("Potential profit", format="%.0f")})
        st.download_button("⬇️ Download inventory report (CSV)", helpers.df_to_csv_bytes(table),
                           "shopwise_inventory_report.csv", "text/csv", key="dl_inv")

# ---------------------------------------------------------------- saved
with tab_saved:
    saved = db.list_saved_reports()
    if saved.empty:
        helpers.empty_state("No saved summaries yet. Use “Save this summary” in the other tabs.")
    else:
        for r in saved.itertuples():
            period = f"{r.date_from} to {r.date_to}" if r.date_from else "All time"
            with st.expander(f"{r.name} · {r.report_type} · saved {r.created_at[:16]}"):
                st.caption(f"Period: {period}")
                st.json(r.summary_json)
                if st.button("Delete", key=f"del_report_{r.id}"):
                    db.delete_saved_report(r.id)
                    helpers.flash("success", "Saved report deleted.")
                    st.rerun()
