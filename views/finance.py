"""Finance & profit: expenses, revenue vs profit, daily / weekly / monthly summaries."""
import plotly.graph_objects as go
import streamlit as st

from database import db
from utils import calculations as calc
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("Finance & Profit", "Track expenses and see the difference between sales and real profit.", "💰")

tab_sum, tab_periods, tab_add, tab_exp = st.tabs(
    ["📊 Summary", "🗓️ Daily / weekly / monthly", "➕ Add expense", "🧾 Expenses"])

# ---------------------------------------------------------------- summary
with tab_sum:
    d_from, d_to, label = helpers.date_filter("fin_sum", default="This month")
    s = db.summary(d_from, d_to)
    st.caption(f"Period: **{label}** · only Completed orders count as sales")
    c = st.columns(5)
    with c[0]:
        helpers.kpi_card("Revenue (sales)", helpers.money(s["revenue"], cur), f"{s['orders_completed']} completed orders", "teal", "💰")
    with c[1]:
        helpers.kpi_card("Product cost", helpers.money(s["cogs"], cur), "what the sold items cost you", "amber", "📦")
    with c[2]:
        helpers.kpi_card("Gross profit", helpers.money(s["gross_profit"], cur), "revenue − product cost", "teal", "➖")
    with c[3]:
        helpers.kpi_card("Expenses", helpers.money(s["expenses"], cur), "rent, bills, salaries…", "amber", "🧾")
    with c[4]:
        helpers.kpi_card("Estimated net profit", helpers.money(s["net_profit"], cur),
                         f"{s['net_margin_pct']:.0f}% of revenue", "green" if s["net_profit"] >= 0 else "red", "📈")
    st.info("**Revenue is not profit.** Revenue is all the money from sales. "
            "Profit is what is left after paying for the products you sold **and** your expenses.")

    left, right = st.columns(2)
    with left:
        net_color = helpers.GREEN if s["net_profit"] >= 0 else helpers.RED
        fig = go.Figure(go.Bar(
            x=["Revenue (sales)", "Product cost", "Expenses", "Estimated net profit"],
            y=[s["revenue"], s["cogs"], s["expenses"], s["net_profit"]],
            marker_color=[helpers.TEAL, helpers.AMBER, helpers.AMBER, net_color],
            text=[helpers.money(v, cur) for v in (s["revenue"], s["cogs"], s["expenses"], s["net_profit"])],
            textposition="outside", cliponaxis=False))
        fig.update_layout(title="Revenue vs profit", showlegend=False)
        fig.update_yaxes(title_text=cur)
        if s["revenue"] == 0 and s["expenses"] == 0:
            helpers.empty_state("No completed sales or expenses in this period.")
        else:
            st.plotly_chart(helpers.style_fig(fig, 320), width="stretch")
    with right:
        cats = db.expenses_by_category(d_from, d_to)
        if cats.empty:
            helpers.empty_state("No expenses recorded in this period.")
        else:
            fig = go.Figure(go.Bar(x=cats["amount"], y=cats["category"], orientation="h", marker_color=helpers.AMBER))
            fig.update_layout(title="Expenses by category", yaxis=dict(autorange="reversed"))
            fig.update_xaxes(title_text=cur)
            st.plotly_chart(helpers.style_fig(fig, 320), width="stretch")

# ---------------------------------------------------------------- periods
with tab_periods:
    a, b = st.columns([1, 2])
    freq_label = a.radio("Group by", ["Daily", "Weekly", "Monthly"], horizontal=True)
    freq = {"Daily": "D", "Weekly": "W", "Monthly": "M"}[freq_label]
    default_period = {"D": "Last 30 days", "W": "Last 30 days", "M": "This year"}[freq]
    p_from, p_to, p_label = helpers.date_filter("fin_per", default=default_period)
    series = db.profit_series(p_from, p_to)
    grouped = calc.group_by_period(series, "date", freq, ["revenue", "cogs", "expenses", "profit"])
    if grouped.empty or (grouped[["revenue", "expenses"]].sum().sum() == 0):
        helpers.empty_state("No completed sales or expenses in this period.")
    else:
        names = [calc.period_label(p, freq) for p in grouped["period"]]
        fig = go.Figure()
        fig.add_bar(x=names, y=grouped["revenue"], name="Revenue", marker_color=helpers.TEAL)
        fig.add_bar(x=names, y=grouped["expenses"], name="Expenses", marker_color=helpers.AMBER)
        fig.add_scatter(x=names, y=grouped["profit"], name="Estimated profit", mode="lines+markers",
                        line=dict(color=helpers.GREEN, width=3))
        fig.update_layout(barmode="group")
        fig.update_yaxes(title_text=cur)
        st.plotly_chart(helpers.style_fig(fig), width="stretch")
        table = grouped.copy()
        table["period"] = names
        st.dataframe(table.iloc[::-1], hide_index=True, width="stretch",
                     column_config={"period": "Period",
                                    "revenue": st.column_config.NumberColumn(f"Revenue ({cur})", format="%.0f"),
                                    "cogs": st.column_config.NumberColumn(f"Product cost ({cur})", format="%.0f"),
                                    "expenses": st.column_config.NumberColumn(f"Expenses ({cur})", format="%.0f"),
                                    "profit": st.column_config.NumberColumn(f"Est. profit ({cur})", format="%.0f")})

# ---------------------------------------------------------------- add expense
with tab_add:
    with st.form("expense_form", clear_on_submit=True):
        a, b = st.columns(2)
        when = a.date_input("Date", value=calc.today(), max_value=calc.today())
        category = b.selectbox("Category", calc.EXPENSE_CATEGORIES)
        description = st.text_input("Description (optional)", max_chars=200, placeholder="e.g. March shop rent")
        amount = st.number_input(f"Amount ({cur}) *", min_value=0.0, step=100.0, format="%.2f")
        saved = st.form_submit_button("Save expense", type="primary")
    if saved:
        try:
            db.add_expense(when, category, description, amount)
            helpers.flash("success", f"Expense of {helpers.money(amount, cur)} saved.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

# ---------------------------------------------------------------- expense list
with tab_exp:
    e_from, e_to, e_label = helpers.date_filter("fin_exp", default="This month")
    expenses = db.list_expenses(e_from, e_to)
    if expenses.empty:
        helpers.empty_state("No expenses in this period.")
    else:
        st.caption(f"{len(expenses)} expense(s) · total {helpers.money(expenses['amount'].sum(), cur)}")
        st.dataframe(expenses, hide_index=True, width="stretch",
                     column_config={"id": st.column_config.NumberColumn("ID", format="%d"), "expense_date": "Date",
                                    "category": "Category", "description": "Description",
                                    "amount": st.column_config.NumberColumn(f"Amount ({cur})", format="%.0f")})
        st.download_button("⬇️ Download expenses (CSV)", helpers.df_to_csv_bytes(expenses), "shopwise_expenses.csv", "text/csv")
        with st.expander("🗑️ Delete an expense"):
            labels = {int(r.id): f"{r.expense_date} · {r.category} · {helpers.money(r.amount, cur)} · {r.description}"
                      for r in expenses.itertuples()}
            eid = st.selectbox("Expense", list(labels), format_func=labels.get, key="exp_del_pick")
            sure = st.checkbox("Yes, delete this expense", key=f"exp_del_ok_{eid}")
            if st.button("Delete expense", disabled=not sure, key=f"exp_del_{eid}"):
                try:
                    db.delete_expense(eid)
                    helpers.flash("success", "Expense deleted.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
