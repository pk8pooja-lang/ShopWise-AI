"""AI Marketing Assistant: descriptions, captions, post ideas and promo messages."""
import streamlit as st

from database import db
from utils import ai
from utils import calculations as calc
from utils import helpers

profile = helpers.require_profile()
cur = profile["currency"]
helpers.show_flash()
helpers.page_header("AI Marketing Assistant", "Turn product details into ready-to-post marketing text.", "📣")

if not profile["ai_enabled"]:
    st.info("AI features are turned off in **Settings**. All other ShopWise features keep working.")
    st.stop()
if not ai.get_api_key():
    st.warning("Marketing text needs a free Groq API key. Everything else in ShopWise works without it.")
    st.markdown(ai.SETUP_HELP)
    st.stop()

KINDS = {
    "Product description": "A product description (2 to 4 sentences)",
    "Promotional captions": "3 short promotional captions with suitable emojis",
    "Social media post ideas": "3 social media post ideas (what to post, in one or two lines each)",
    "Promotional message": "A short WhatsApp/SMS promotional message for customers",
}
products = db.list_products()
choices = ["✍️ Type my own product"] + [f"{r.name}" for r in products.itertuples()]

with st.form("marketing_form"):
    pick = st.selectbox("Product", choices, help="Pick one from your catalogue or type a new one below.")
    typed = st.text_input("Product name (if you chose “Type my own product”)", max_chars=100)
    details = st.text_area("Details (features, size, who it is for…)", max_chars=600,
                           placeholder="e.g. Fresh homemade chocolate cake, 2 lb, made with real cocoa, free delivery in the area")
    a, b, c = st.columns(3)
    language = a.selectbox("Language", calc.LANGUAGES, index=calc.LANGUAGES.index(profile["language"]))
    tone = b.selectbox("Tone", ["Friendly", "Professional", "Fun & playful", "Festive"])
    price_text = c.text_input(f"Price in {cur} (optional)", max_chars=20)
    kinds = st.multiselect("What do you want?", list(KINDS), default=list(KINDS))
    go = st.form_submit_button("✨ Generate", type="primary")

if go:
    product = typed.strip() if pick == choices[0] else pick
    if not product:
        st.error("Please type or choose a product name.")
    elif not kinds:
        st.error("Please choose at least one thing to generate.")
    else:
        if pick != choices[0] and not details.strip():
            row = products[products["name"] == pick].iloc[0]
            details = f"Category: {row['category']}"
            price_text = price_text or f"{row['selling_price']:,.0f}"
        try:
            with st.spinner("Writing your marketing text…"):
                text = ai.generate_marketing(product, details.strip(), [KINDS[k] for k in kinds], language,
                                             profile["ai_model"], tone, f"{cur} {price_text}" if price_text else "")
            st.session_state["marketing_result"] = (product, language, text)
        except ai.AIError as exc:
            st.error(str(exc))

if "marketing_result" in st.session_state:
    product, language, text = st.session_state["marketing_result"]
    st.subheader(f"Result · {product} · {language}")
    st.markdown(text)
    st.download_button("⬇️ Download as text file", text.encode("utf-8"), "shopwise_marketing.txt", "text/plain")
    st.caption("AI text can contain mistakes. Please read it and fix anything that is not true for your shop before posting.")
