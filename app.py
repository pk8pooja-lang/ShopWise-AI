"""ShopWise AI - Manage Smarter. Grow Better.

Run with:  streamlit run app.py
This file sets up the theme, checks that a business exists, and builds the navigation.
"""
import streamlit as st

from database import db
from utils import ai, helpers

st.set_page_config(page_title="ShopWise AI", page_icon="🛍️", layout="wide")
helpers.inject_css()
db.init_db()

profile = db.get_profile()

if profile is None:
    # First visit: show only the welcome / business setup page.
    st.navigation([st.Page("views/welcome.py", title="Welcome", icon="👋")], position="hidden").run()
else:
    navigation = st.navigation({
        "Overview": [st.Page("views/dashboard.py", title="Dashboard", icon="📊", default=True)],
        "Manage": [
            st.Page("views/products.py", title="Products", icon="📦"),
            st.Page("views/inventory.py", title="Inventory", icon="🗃️"),
            st.Page("views/orders.py", title="Orders", icon="🧾"),
            st.Page("views/customers.py", title="Customers", icon="👥"),
        ],
        "Money": [
            st.Page("views/finance.py", title="Finance & Profit", icon="💰"),
            st.Page("views/reports.py", title="Reports", icon="📈"),
        ],
        "AI Tools": [
            st.Page("views/ai_assistant.py", title="AI Assistant", icon="🤖"),
            st.Page("views/marketing.py", title="AI Marketing", icon="📣"),
        ],
        "System": [st.Page("views/settings.py", title="Settings", icon="⚙️")],
    })
    with st.sidebar:
        st.markdown("---")
        st.markdown(f"**🛍️ {profile['name']}**")
        st.caption(profile["category"])
        if profile["ai_enabled"] and ai.get_api_key():
            st.caption("🟢 AI features ready")
        else:
            st.caption("⚪ AI features off (everything else works)")
        st.caption("ShopWise AI · Manage Smarter. Grow Better.")
    navigation.run()
