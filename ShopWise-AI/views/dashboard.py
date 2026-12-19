"""Business dashboard: every number comes from the database."""
from datetime import timedelta

import plotly.graph_objects as go
import streamlit as st

from database import db
from utils import calculations as calc
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header(f"Welcome back, {profile['name']}", "A quick look at how your business is doing.", "📊")

stats = db.dashboard_stats()
cols = st.columns(5)
with cols[0]:
    helpers.kpi_card("Total Sales", helpers.money(stats["revenue"], cur),
                     f"{stats['completed_orders']} completed orders", "teal", "💰")
with cols[1]:
    helpers.kpi_card("Total Orders", f"{stats['total_orders']:,}", f"{stats['open_orders']} still open", "teal", "🧾")
with cols[2]:
    profit_tone = "green" if stats["net_profit"] >= 0 else "red"
    helpers.kpi_card("Estimated Profit", helpers.money(stats["net_profit"], cur),
                     "Sales − costs − expenses", profit_tone, "📈")
with cols[3]:
    helpers.kpi_card("Total Products", f"{stats['products']:,}", "in your catalogue", "teal", "📦")
with cols[4]:
    low_tone = "red" if stats["out_of_stock"] else ("amber" if stats["low_stock"] else "green")
    helpers.kpi_card("Low Stock", f"{stats['low_stock']:,}", f"{stats['out_of_stock']} out of stock", low_tone, "⚠️")

st.subheader("Important alerts")
for level, message in db.business_alerts(cur):
    helpers.show_alert(level, message)

today = calc.today()
st.subheader("Sales overview · last 30 days")
series = db.profit_series((today - timedelta(days=29)).isoformat(), today.isoformat())
if series["revenue"].sum() == 0 and series["expenses"].sum() == 0:
    helpers.empty_state("No completed sales or expenses in the last 30 days yet. "
                        "Create an order and mark it Completed to see your chart.")
else:
    fig = go.Figure()
    fig.add_bar(x=series["date"], y=series["revenue"], name="Sales (revenue)", marker_color=helpers.TEAL)
    fig.add_scatter(x=series["date"], y=series["profit"], name="Estimated profit", mode="lines+markers",
                    line=dict(color=helpers.GREEN, width=3))
    fig.update_yaxes(title_text=cur)
    st.plotly_chart(helpers.style_fig(fig), width="stretch")

st.subheader("Monthly performance · last 6 months")
monthly = db.monthly_performance(6)
if monthly.empty or (monthly[["revenue", "expenses"]].sum().sum() == 0):
    helpers.empty_state("Monthly performance will appear once you have sales or expenses.")
else:
    labels = [calc.period_label(p, "M") for p in monthly["period"]]
    fig = go.Figure()
    fig.add_bar(x=labels, y=monthly["revenue"], name="Sales (revenue)", marker_color=helpers.TEAL)
    fig.add_bar(x=labels, y=monthly["expenses"], name="Expenses", marker_color=helpers.AMBER)
    fig.add_bar(x=labels, y=monthly["profit"], name="Estimated profit", marker_color=helpers.GREEN)
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text=cur)
    st.plotly_chart(helpers.style_fig(fig), width="stretch")

left, right = st.columns([3, 2])
with left:
    st.subheader("Recent orders")
    recent = db.list_orders(limit=8)
    if recent.empty:
        helpers.empty_state("No orders yet. Your latest orders will show up here.")
    else:
        st.dataframe(
            recent[["id", "order_date", "customer", "items", "total", "status"]], hide_index=True, width="stretch",
            column_config={"id": st.column_config.NumberColumn("Order #", format="%d"),
                           "order_date": "Date", "customer": "Customer", "items": "Items",
                           "total": st.column_config.NumberColumn(f"Total ({cur})", format="%.0f"),
                           "status": "Status"})
with right:
    st.subheader("Low stock products")
    low = db.low_stock_products()
    if low.empty:
        st.success("No products are running low. 👍")
    else:
        st.dataframe(low[["name", "quantity", "min_stock"]].head(8), hide_index=True, width="stretch",
                     column_config={"name": "Product", "quantity": "In stock", "min_stock": "Minimum"})
