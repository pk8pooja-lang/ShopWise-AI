"""Welcome / business setup page (shown only on first visit)."""
import streamlit as st

from database import db
from utils import calculations as calc
from utils import helpers

st.markdown(
    """
<div class="sw-hero" style="text-align:center; padding: 2rem 1.5rem;">
  <div style="font-size:3rem; line-height:1;">🛍️</div>
  <h1 style="font-size:2.2rem; margin-top:.4rem;">ShopWise AI</h1>
  <p style="font-size:1.15rem;"><b>Manage Smarter. Grow Better.</b></p>
  <p>Products, stock, orders, customers, expenses and profit: all in one simple place,
  with an AI helper that reads your own records.</p>
</div>""",
    unsafe_allow_html=True,
)

c1, c2, c3 = st.columns(3)
with c1:
    helpers.feature_card("📦 Know your stock", "Track products, get low-stock alerts, and help prevent overselling.")
with c2:
    helpers.feature_card("💰 Understand your profit", "See estimated profit using recorded sales, product costs and expenses.")
with c3:
    helpers.feature_card("🤖 Ask the AI", "Get plain-language answers and marketing text in English, Urdu or Roman Urdu.")

st.write("")
left, right = st.columns([3, 2])
with left:
    st.subheader("Set up your business")
    with st.form("setup_form"):
        name = st.text_input("Business name *", max_chars=80, placeholder="e.g. Ali General Store")
        category = st.selectbox("Business category *", calc.BUSINESS_CATEGORIES)
        other = st.text_input("Your category (only if you chose 'Other')", max_chars=50)
        demo = st.checkbox("Also add DEMO data so I can look around (labelled as demo, removable in Settings)")
        submitted = st.form_submit_button("Start managing my business →", type="primary", width="stretch")
    if submitted:
        final_category = other.strip() if category == "Other" and other.strip() else category
        try:
            if category == "Other" and not other.strip():
                raise ValueError("Please type your business category.")
            db.save_profile(name, final_category)
            if demo:
                db.load_demo_data()
                helpers.flash("info", "Demo data was added. You can remove it any time from Settings.")
            helpers.flash("success", "Your business is ready. Welcome to ShopWise AI!")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
with right:
    st.subheader("Good to know")
    st.info(
        "This is a **single-business** app. There is **no password or multi-user login**: "
        "anyone who opens this app link can see and change this business's data."
    )
    st.caption("Your records are saved in a local SQLite database. All core features work without an AI key.")
    st.warning(
        "**Before deploying:** Streamlit Community Cloud uses temporary local storage. "
        "Your SQLite records may be lost after a restart or redeploy. "
        "Use demo data for a public hackathon demo; connect a persistent database such as Supabase "
        "before relying on this app for real business records."
    )
