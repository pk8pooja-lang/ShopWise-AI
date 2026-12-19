"""Groq AI helpers. The rest of the app works even if everything here fails."""
from __future__ import annotations

import os

import streamlit as st


class AIError(Exception):
    """A problem with the AI service, with a message that is safe to show to the user."""


SETUP_HELP = (
    "Add your key as `GROQ_API_KEY`: in `.streamlit/secrets.toml` when running locally, "
    "or under **App settings → Secrets** on Streamlit Community Cloud. "
    "Get a free key at console.groq.com."
)

LANGUAGE_RULES = {
    "English": "Reply in clear, simple English.",
    "Urdu": "Reply in Urdu, written in Urdu script (اردو). Keep product names and numbers as they are.",
    "Roman Urdu": "Reply in Roman Urdu (Urdu written with English letters), in a friendly everyday tone.",
}

ASSISTANT_RULES = """You are ShopWise AI, a helpful business assistant for small shop owners.
STRICT RULES:
- Use ONLY the business data in the DATA section below. Never invent numbers, products, customers, prices or dates.
- If the data needed to answer is missing or empty, say so plainly and tell the owner what to record in the app to get it.
- Keep answers short and practical. Use simple words and short bullet points.
- When you give advice, connect it to the actual numbers in DATA.
- Revenue is money from sales. Profit is revenue minus product cost minus expenses. Never mix them up.
- You do not have access to anything outside DATA (no internet, no market prices)."""

MARKETING_RULES = """You are ShopWise AI, a marketing copywriter for small local shops.
STRICT RULES:
- Use only the product details given by the owner. Do NOT invent discounts, prices, certifications, awards, ingredients or claims.
- If a price is given, you may mention it with its currency. If none is given, do not mention a price.
- Keep the tone honest, warm and simple. No misleading or exaggerated promises."""


def get_api_key() -> str | None:
    """Read the key from Streamlit secrets or an environment variable. Never hardcoded."""
    try:
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:  # no secrets file at all
        key = None
    key = (key or os.environ.get("GROQ_API_KEY") or "").strip()
    return key or None


def _client():
    key = get_api_key()
    if not key:
        raise AIError("No Groq API key is set. " + SETUP_HELP)
    from groq import Groq

    return Groq(api_key=key, timeout=30.0, max_retries=1)


def _complete(messages: list[dict], model: str, temperature: float = 0.3, max_tokens: int = 1200) -> str:
    import groq

    client = _client()
    try:
        response = client.chat.completions.create(
            model=model, messages=messages, temperature=temperature, max_tokens=max_tokens)
    except groq.AuthenticationError:
        raise AIError("Groq rejected the API key. Please check `GROQ_API_KEY`.") from None
    except groq.RateLimitError:
        raise AIError("The free Groq limit was reached for now. Please wait a minute and try again.") from None
    except (groq.NotFoundError, groq.BadRequestError):
        raise AIError(f"The AI model `{model}` is not available. Choose another model in Settings.") from None
    except groq.APIConnectionError:
        raise AIError("Could not reach Groq. Please check your internet connection and try again.") from None
    except groq.APIStatusError as exc:
        raise AIError(f"Groq returned an error (code {exc.status_code}). Please try again later.") from None
    except Exception:
        raise AIError("Something went wrong while contacting the AI service. Please try again.") from None
    text = (response.choices[0].message.content or "").strip() if response.choices else ""
    if not text:
        raise AIError("The AI returned an empty answer. Please try again.")
    return text


def ask_assistant(history: list[dict], snapshot: str, model: str, language: str) -> str:
    """Answer a business question using only the data snapshot."""
    system = f"{ASSISTANT_RULES}\n{LANGUAGE_RULES.get(language, LANGUAGE_RULES['English'])}\n\nDATA:\n{snapshot}"
    messages = [{"role": "system", "content": system}] + history[-10:]
    return _complete(messages, model, temperature=0.2)


def generate_marketing(product: str, details: str, kinds: list[str], language: str, model: str,
                       tone: str = "Friendly", price: str = "") -> str:
    request = (f"Product: {product}\nDetails from the owner: {details or 'none given'}\n"
               f"Price: {price or 'not given'}\nTone: {tone}\n\nPlease write ONLY these items, each under its own "
               f"short heading:\n" + "\n".join(f"- {k}" for k in kinds))
    system = f"{MARKETING_RULES}\n{LANGUAGE_RULES.get(language, LANGUAGE_RULES['English'])}"
    return _complete([{"role": "system", "content": system}, {"role": "user", "content": request}],
                     model, temperature=0.7, max_tokens=1500)


def test_connection(model: str) -> str:
    """Tiny call used by the Settings page to confirm key + model work."""
    return _complete([{"role": "user", "content": "Reply with the single word: ready"}], model,
                     temperature=0, max_tokens=10)
