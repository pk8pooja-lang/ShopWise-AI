"""Settings: business profile, currency, language, AI, demo data."""
import streamlit as st

from database import db
from utils import ai
from utils import calculations as calc
from utils import helpers

profile = helpers.require_profile()
helpers.show_flash()
helpers.page_header("Settings", "Your business details and app preferences.", "⚙️")

tab_biz, tab_ai, tab_data = st.tabs(["🏪 Business & preferences", "🤖 AI", "🗄️ Data"])

with tab_biz:
    currencies = calc.CURRENCIES if profile["currency"] in calc.CURRENCIES else calc.CURRENCIES + [profile["currency"]]
    with st.form("settings_form"):
        name = st.text_input("Business name *", value=profile["name"], max_chars=80)
        category = st.text_input("Business category *", value=profile["category"], max_chars=60)
        a, b = st.columns(2)
        currency = a.selectbox("Currency", currencies, index=currencies.index(profile["currency"]))
        language = b.selectbox("Preferred language for AI replies", calc.LANGUAGES,
                               index=calc.LANGUAGES.index(profile["language"]))
        default_min = st.number_input("Default minimum stock for new products", min_value=0, step=1,
                                      value=int(profile["default_min_stock"]))
        ai_enabled = st.toggle("Turn AI features on", value=bool(profile["ai_enabled"]))
        model = st.text_input("AI model name (Groq)", value=profile["ai_model"], max_chars=80,
                              help="Groq changes its model list from time to time. Use the 'Test AI connection' button in the AI tab.")
        saved = st.form_submit_button("Save settings", type="primary")
    if saved:
        try:
            db.save_profile(name, category, currency, language, model, ai_enabled, default_min)
            helpers.flash("success", "Settings saved.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

with tab_ai:
    key_present = bool(ai.get_api_key())
    st.markdown(f"**Groq API key:** {'🟢 found' if key_present else '🔴 not found'}  (the key itself is never shown)")
    st.markdown(f"**AI features:** {'on' if profile['ai_enabled'] else 'off'} · **Model:** `{profile['ai_model']}`")
    if not key_present:
        st.markdown(ai.SETUP_HELP)
    else:
        if st.button("🔌 Test AI connection"):
            try:
                with st.spinner("Contacting Groq…"):
                    reply = ai.test_connection(profile["ai_model"])
                st.success(f"Connected. The model answered: “{reply}”")
            except ai.AIError as exc:
                st.error(str(exc))
    st.caption("Without a key, the AI pages show a notice. Products, orders, finance and reports keep working.")

with tab_data:
    st.warning(
        "**Data storage note:** this version uses a local SQLite file. "
        "On Streamlit Community Cloud, local files are not durable and records may disappear "
        "after an app restart or redeploy. Do not use this deployment as the only copy of real "
        "business records. A persistent database (for example, Supabase) is needed for production use."
    )
    st.subheader("Demo data")
    st.write("Demo data is sample products, customers, orders and expenses so you can explore the app. "
             "It is marked internally and can be removed without touching your real records.")
    c1, c2 = st.columns(2)
    if c1.button("➕ Add demo data"):
        counts = db.load_demo_data()
        helpers.flash("success", f"Demo data added: {counts['products']} products, {counts['customers']} customers, "
                                 f"{counts['orders']} orders, {counts['expenses']} expenses.")
        st.rerun()
    if c2.button("🧹 Remove demo data", disabled=not db.has_demo_data()):
        db.clear_demo_data()
        helpers.flash("success", "Demo data removed. Your own records were not touched.")
        st.rerun()

    st.subheader("Danger zone")
    with st.expander("Delete ALL my business data"):
        st.error("This permanently deletes every product, customer, order, expense and saved report. "
                 "Your business name and settings are kept.")
        typed = st.text_input("Type DELETE to confirm", key="reset_confirm")
        if st.button("Delete everything", disabled=typed.strip() != "DELETE"):
            db.reset_all_data()
            for k in ("cart", "ai_chat", "marketing_result"):
                st.session_state.pop(k, None)
            helpers.flash("success", "All business data was deleted.")
            st.rerun()
    st.caption("Tip: use the CSV download buttons on the Products, Orders and Reports pages to keep backups of your records.")
