"""Pure-Python helpers (no Streamlit, no database) so they are easy to test."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

import pandas as pd

# ---- Constants -------------------------------------------------------------
PKT = timezone(timedelta(hours=5))  # Pakistan Standard Time (Pakistan has no DST)
LANGUAGES = ["English", "Urdu", "Roman Urdu"]
CURRENCIES = ["PKR", "USD", "AED", "SAR", "GBP", "EUR", "INR"]
DEFAULT_AI_MODEL = "llama-3.3-70b-versatile"
BUSINESS_CATEGORIES = [
    "Grocery / General Store",
    "Clothing & Fashion",
    "Electronics & Mobile",
    "Food & Bakery",
    "Cosmetics & Beauty",
    "Stationery & Books",
    "Pharmacy / Medical Store",
    "Home-based Business",
    "Other",
]
EXPENSE_CATEGORIES = [
    "Rent", "Electricity & Utilities", "Salaries", "Transport", "Stock / Supplies",
    "Marketing", "Internet & Phone", "Maintenance", "Taxes & Fees", "Other",
]
PRESETS = ["Today", "This week", "Last 7 days", "This month", "Last 30 days", "This year", "All time"]


# ---- Time ------------------------------------------------------------------
def now() -> datetime:
    return datetime.now(PKT)


def today() -> date:
    return now().date()


def now_str() -> str:
    return now().strftime("%Y-%m-%d %H:%M:%S")


def preset_range(name: str, ref: date | None = None) -> tuple[date | None, date | None]:
    """Return (start, end) dates for a named period. 'All time' returns (None, None)."""
    ref = ref or today()
    if name == "Today":
        return ref, ref
    if name == "This week":
        return ref - timedelta(days=ref.weekday()), ref
    if name == "Last 7 days":
        return ref - timedelta(days=6), ref
    if name == "This month":
        return ref.replace(day=1), ref
    if name == "Last 30 days":
        return ref - timedelta(days=29), ref
    if name == "This year":
        return ref.replace(month=1, day=1), ref
    return None, None


def month_start(ref: date, months_back: int) -> date:
    """First day of the month that is `months_back` months before ref's month."""
    total = ref.year * 12 + (ref.month - 1) - months_back
    return date(total // 12, total % 12 + 1, 1)


# ---- Parsing / validation --------------------------------------------------
def to_number(value, field: str, minimum: float = 0.0, maximum: float = 1e9) -> float:
    """Convert user input to a finite float, with a friendly error message."""
    text = str(value).strip().replace(",", "") if value is not None else ""
    if text == "":
        raise ValueError(f"{field} is required.")
    try:
        number = float(text)
    except ValueError:
        raise ValueError(f"{field} must be a number (got '{value}').") from None
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a normal number.")
    if number < minimum:
        raise ValueError(f"{field} cannot be less than {minimum:g}.")
    if number > maximum:
        raise ValueError(f"{field} is too large.")
    return number


def to_int(value, field: str, minimum: int = 0, maximum: int = 10_000_000) -> int:
    """Convert to a whole number. '10' and '10.0' are fine, '10.5' is rejected."""
    number = to_number(value, field, minimum, maximum)
    if number != int(number):
        raise ValueError(f"{field} must be a whole number (got '{value}').")
    return int(number)


# ---- Business maths --------------------------------------------------------
def profit_breakdown(revenue: float, cogs: float, expenses: float) -> dict:
    """Revenue is money coming in. Profit is what is left after costs."""
    gross = revenue - cogs
    net = gross - expenses
    margin = (net / revenue * 100) if revenue else 0.0
    return {
        "revenue": revenue,
        "cogs": cogs,
        "gross_profit": gross,
        "expenses": expenses,
        "net_profit": net,
        "net_margin_pct": margin,
    }


def stock_status(quantity: int, min_stock: int) -> str:
    if quantity <= 0:
        return "Out of stock"
    if quantity <= min_stock:
        return "Low stock"
    return "In stock"


def margin_pct(selling: float, purchase: float) -> float:
    return (selling - purchase) / selling * 100 if selling else 0.0


def pct_change(new: float, old: float) -> float | None:
    if not old:
        return None
    return (new - old) / old * 100


def group_by_period(df: pd.DataFrame, date_col: str, freq: str, value_cols: list[str]) -> pd.DataFrame:
    """Sum value columns per day ('D'), week starting Monday ('W') or month ('M')."""
    if df.empty:
        return pd.DataFrame(columns=["period", *value_cols])
    data = df.copy()
    data[date_col] = pd.to_datetime(data[date_col])
    if freq == "D":
        key = data[date_col].dt.normalize()
    elif freq == "W":
        key = data[date_col].dt.to_period("W-SUN").dt.start_time
    elif freq == "M":
        key = data[date_col].dt.to_period("M").dt.start_time
    else:
        raise ValueError("freq must be 'D', 'W' or 'M'")
    out = data.groupby(key)[value_cols].sum().reset_index()
    out = out.rename(columns={out.columns[0]: "period"})
    return out.sort_values("period").reset_index(drop=True)


def period_label(ts, freq: str) -> str:
    ts = pd.Timestamp(ts)
    if freq == "W":
        return "Week of " + ts.strftime("%d %b %Y")
    if freq == "M":
        return ts.strftime("%b %Y")
    return ts.strftime("%d %b %Y")
