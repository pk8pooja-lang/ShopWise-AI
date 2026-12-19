"""AI Business Assistant (Groq). Answers are grounded in the real records of this business."""
import streamlit as st

from database import db
from utils import ai, helpers

profile = helpers.require_profile()
helpers.show_flash()
helpers.page_header("AI Business Assistant", "Ask questions about your own sales, stock and expenses.", "🤖")

if not profile["ai_enabled"]:
    st.info("AI features are turned off in **Settings**. All other ShopWise features keep working.")
    st.stop()
if not ai.get_api_key():
    st.warning("The AI assistant needs a free Groq API key. Everything else in ShopWise works without it.")
    st.markdown(ai.SETUP_HELP)
    st.stop()

QUICK = ["Summarize my sales and profit", "Which products are low on stock?",
         "How can I improve my profit?", "What are my best selling products?"]
history: list = st.session_state.setdefault("ai_chat", [])

st.caption("The assistant only sees a summary of the records saved in ShopWise. If something is missing, it will say so.")
cols = st.columns(len(QUICK))
for col, question in zip(cols, QUICK):
    col.button(question, key=f"quick_{question}", width="stretch",
               on_click=lambda q=question: st.session_state.update(ai_quick=q))
if history and st.button("🧹 Clear conversation"):
    st.session_state["ai_chat"] = []
    st.rerun()

for message in history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

typed = st.chat_input("Ask about your sales, stock, expenses or how to grow…")
question = typed or st.session_state.pop("ai_quick", None)
if question:
    history.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        try:
            with st.spinner("Reading your records…"):
                answer = ai.ask_assistant(history, db.business_snapshot(), profile["ai_model"], profile["language"])
            st.markdown(answer)
            history.append({"role": "assistant", "content": answer})
        except ai.AIError as exc:
            history.pop()  # do not keep a question that got no answer
            st.error(str(exc))
