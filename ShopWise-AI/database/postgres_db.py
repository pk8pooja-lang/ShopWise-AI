"""PostgreSQL data layer for ShopWise AI (Supabase).

Every function here talks to the database; no Streamlit code lives in this file.
User mistakes (bad input, not enough stock, ...) raise ValueError with a friendly
message, which the pages show to the user. Every write runs inside one PostgreSQL transaction, so a failure never leaves
half-saved orders or incorrect stock.
"""
from __future__ import annotations

import io
import json
import os
import random
import re
import psycopg2
from psycopg2.extras import DictCursor
from psycopg2.pool import ThreadedConnectionPool
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from utils import calculations as calc

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = BASE_DIR / "schema.sql"
ORDER_STATUSES = ["Pending", "Processing", "Completed", "Cancelled"]
MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_CSV_ROWS = 5000
CSV_REQUIRED = ["name", "category", "purchase_price", "selling_price", "quantity"]
CSV_COLUMNS = CSV_REQUIRED + ["min_stock"]


class DuplicateOrderError(ValueError):
    """The same order form was submitted twice (e.g. double click)."""


def _like(text: str) -> str:
    """Build a safe ILIKE pattern, treating user-entered % and _ literally."""
    escaped = str(text or "").strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _date_str(value) -> str:
    """Accept a date, datetime, or YYYY-MM-DD string; default to today."""
    if value is None or value == "":
        return calc.today().isoformat()
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("Date must look like YYYY-MM-DD.")


# ---------------------------------------------------------------------------
# PostgreSQL connection handling (Supabase)
# ---------------------------------------------------------------------------

def db_path() -> Path:
    """Retained for backward compatibility; PostgreSQL is configured by DATABASE_URL."""
    return Path("supabase-postgresql")


class _PGConnection:
    """Small DB-API adapter preserving the original SQLite-style function interface."""
    def __init__(self, raw):
        self.raw = raw

    @staticmethod
    def _sql(sql: str) -> str:
        # All question marks in this module are parameter placeholders.
        return sql.replace("?", "%s")

    def execute(self, sql, params=()):
        cur = self.raw.cursor(cursor_factory=DictCursor)
        cur.execute(self._sql(sql), tuple(params or ()))
        return cur

    def executemany(self, sql, params):
        cur = self.raw.cursor(cursor_factory=DictCursor)
        cur.executemany(self._sql(sql), params)
        return cur

    def close(self):
        self.raw.close()


_connection_pool = None


def _get_db_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            import streamlit as st
            url = st.secrets.get("DATABASE_URL")
        except Exception:
            url = None

    if not url:
        raise RuntimeError(
            "DATABASE_URL is missing. Add it in Streamlit Cloud → Settings → Secrets."
        )

    return url


def _get_pool():
    global _connection_pool

    if _connection_pool is None:
        _connection_pool = ThreadedConnectionPool(
            minconn=1,
            maxconn=5,
            dsn=_get_db_url(),
            connect_timeout=10,
        )

    return _connection_pool


def init_db() -> None:
    """Verify the configured Supabase PostgreSQL connection."""
    pool = _get_pool()
    raw = pool.getconn()

    try:
        with raw.cursor() as cur:
            cur.execute("SELECT 1")
    finally:
        pool.putconn(raw, close=bool(raw.closed))


@contextmanager
def get_conn(write: bool = False):
    """Reuse a pooled PostgreSQL connection for each transaction."""
    pool = _get_pool()
    raw = pool.getconn()
    conn = _PGConnection(raw)

    try:
        raw.autocommit = False
        yield conn
        raw.commit()

    except BaseException:
        raw.rollback()
        raise

    finally:
        pool.putconn(raw, close=bool(raw.closed))

def _q(sql: str, params: tuple | list = ()) -> pd.DataFrame:
    with get_conn() as conn:
        cur = conn.execute(sql, params)
        rows = cur.fetchall()
        columns = [d.name if hasattr(d, "name") else d[0] for d in cur.description]
    return pd.DataFrame([dict(r) for r in rows], columns=columns)


# ---------------------------------------------------------------------------
# Business profile
# ---------------------------------------------------------------------------
def get_profile() -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM business_profile WHERE id = 1").fetchone()
    return dict(row) if row else None


def save_profile(name, category, currency="PKR", language="English",
                 ai_model=calc.DEFAULT_AI_MODEL, ai_enabled=True, default_min_stock=5) -> None:
    name = (name or "").strip()
    category = (category or "").strip()
    currency = (currency or "").strip().upper()
    ai_model = (ai_model or "").strip()
    if not 2 <= len(name) <= 80:
        raise ValueError("Business name must be 2 to 80 characters.")
    if not 2 <= len(category) <= 60:
        raise ValueError("Business category must be 2 to 60 characters.")
    if not re.fullmatch(r"[A-Z]{1,6}", currency):
        raise ValueError("Currency must be a short code such as PKR or USD.")
    if language not in calc.LANGUAGES:
        raise ValueError("Please choose English, Urdu or Roman Urdu.")
    if not ai_model or len(ai_model) > 80 or re.search(r"\s", ai_model):
        raise ValueError("AI model name looks invalid (no spaces, max 80 characters).")
    min_stock = calc.to_int(default_min_stock, "Default minimum stock", 0, 100000)
    with get_conn(write=True) as conn:
        conn.execute(
            """INSERT INTO business_profile
               (id, name, category, currency, language, ai_model, ai_enabled, default_min_stock, created_at)
               VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 name = excluded.name, category = excluded.category, currency = excluded.currency,
                 language = excluded.language, ai_model = excluded.ai_model,
                 ai_enabled = excluded.ai_enabled, default_min_stock = excluded.default_min_stock""",
            (name, category, currency, language, ai_model, int(bool(ai_enabled)), min_stock, calc.now_str()),
        )


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
def _default_min_stock() -> int:
    profile = get_profile()
    return int(profile["default_min_stock"]) if profile else 5


def clean_product(name, category, purchase_price, selling_price, quantity, min_stock=None,
                  default_min: int = 5) -> dict:
    """Validate one product and return clean values (raises ValueError)."""
    name = str(name or "").strip()
    category = str(category or "").strip() or "General"
    if not name:
        raise ValueError("Product name is required.")
    if len(name) > 100:
        raise ValueError("Product name is too long (max 100 characters).")
    if len(category) > 50:
        raise ValueError("Category is too long (max 50 characters).")
    blank_min = min_stock is None or str(min_stock).strip() == ""
    return {
        "name": name,
        "category": category,
        "purchase_price": calc.to_number(purchase_price, "Purchase price"),
        "selling_price": calc.to_number(selling_price, "Selling price"),
        "quantity": calc.to_int(quantity, "Quantity"),
        "min_stock": default_min if blank_min else calc.to_int(min_stock, "Minimum stock"),
    }


def add_product(name, category, purchase_price, selling_price, quantity, min_stock=None,
                is_demo: bool = False) -> int:
    p = clean_product(name, category, purchase_price, selling_price, quantity, min_stock, _default_min_stock())
    ts = calc.now_str()
    try:
        with get_conn(write=True) as conn:
            cur = conn.execute(
                """INSERT INTO products (name, category, purchase_price, selling_price, quantity,
                   min_stock, is_demo, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""",
                (p["name"], p["category"], p["purchase_price"], p["selling_price"], p["quantity"],
                 p["min_stock"], int(is_demo), ts, ts),
            )
            return int(cur.fetchone()[0])
    except psycopg2.IntegrityError:
        raise ValueError(f"A product named '{p['name']}' already exists.") from None


def update_product(product_id, name, category, purchase_price, selling_price, quantity, min_stock) -> None:
    p = clean_product(name, category, purchase_price, selling_price, quantity, min_stock, _default_min_stock())
    try:
        with get_conn(write=True) as conn:
            cur = conn.execute(
                """UPDATE products SET name=?, category=?, purchase_price=?, selling_price=?,
                   quantity=?, min_stock=?, updated_at=? WHERE id=?""",
                (p["name"], p["category"], p["purchase_price"], p["selling_price"], p["quantity"],
                 p["min_stock"], calc.now_str(), int(product_id)),
            )
            if cur.rowcount == 0:
                raise ValueError("Product not found (it may have been deleted).")
    except psycopg2.IntegrityError:
        raise ValueError(f"Another product is already named '{p['name']}'.") from None


def delete_product(product_id) -> None:
    """Delete a product. Past orders keep their history (product name is copied into each order)."""
    with get_conn(write=True) as conn:
        cur = conn.execute("DELETE FROM products WHERE id = ?", (int(product_id),))
        if cur.rowcount == 0:
            raise ValueError("Product not found (it may have been deleted).")


def get_product(product_id) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (int(product_id),)).fetchone()
    return dict(row) if row else None


def list_categories() -> list[str]:
    df = _q("SELECT DISTINCT category FROM products ORDER BY category")
    return df["category"].tolist()


def list_products(search: str = "", category: str | None = None) -> pd.DataFrame:
    sql = "SELECT * FROM products WHERE 1=1"
    params: list = []
    if search and search.strip():
        sql += " AND name ILIKE ? ESCAPE '\\'"
        params.append(_like(search))
    if category:
        sql += " AND category = ?"
        params.append(category)
    sql += " ORDER BY name"
    df = _q(sql, params)
    df["margin_pct"] = [calc.margin_pct(s, p) for s, p in zip(df["selling_price"], df["purchase_price"])]
    df["status"] = [calc.stock_status(q, m) for q, m in zip(df["quantity"], df["min_stock"])]
    return df


def adjust_stock(product_id, delta) -> int:
    """Add (+) or remove (-) stock. Returns the new quantity. Never goes below zero."""
    delta = calc.to_int(delta, "Quantity change", -10_000_000, 10_000_000)
    with get_conn(write=True) as conn:
        row = conn.execute("SELECT quantity FROM products WHERE id = ?", (int(product_id),)).fetchone()
        if not row:
            raise ValueError("Product not found.")
        new_qty = row["quantity"] + delta
        if new_qty < 0:
            raise ValueError(f"You cannot remove {-delta}: only {row['quantity']} in stock.")
        conn.execute("UPDATE products SET quantity=?, updated_at=? WHERE id=?",
                     (new_qty, calc.now_str(), int(product_id)))
    return new_qty


def set_stock(product_id, quantity) -> None:
    qty = calc.to_int(quantity, "Stock quantity")
    with get_conn(write=True) as conn:
        cur = conn.execute("UPDATE products SET quantity=?, updated_at=? WHERE id=?",
                           (qty, calc.now_str(), int(product_id)))
        if cur.rowcount == 0:
            raise ValueError("Product not found.")


def set_min_stock(product_id, min_stock) -> None:
    value = calc.to_int(min_stock, "Minimum stock")
    with get_conn(write=True) as conn:
        cur = conn.execute("UPDATE products SET min_stock=?, updated_at=? WHERE id=?",
                           (value, calc.now_str(), int(product_id)))
        if cur.rowcount == 0:
            raise ValueError("Product not found.")


def low_stock_products() -> pd.DataFrame:
    return _q("""SELECT id, name, category, quantity, min_stock FROM products
                 WHERE quantity <= min_stock ORDER BY quantity ASC, name""")


# ---------------------------------------------------------------------------
# CSV import of products
# ---------------------------------------------------------------------------
def parse_products_csv(data: bytes, default_min: int | None = None) -> tuple[pd.DataFrame, list[dict], int]:
    """Read and validate an uploaded CSV. Nothing is saved here.

    Returns (valid_rows, errors, total_rows). Raises ValueError for problems with the whole file.
    """
    if default_min is None:
        default_min = _default_min_stock()
    if len(data) > MAX_CSV_BYTES:
        raise ValueError(f"File is too large (max {MAX_CSV_BYTES // (1024 * 1024)} MB).")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    try:
        raw = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    except Exception:
        raise ValueError("This file could not be read as a CSV. Please use the template.") from None
    raw.columns = [re.sub(r"\s+", "_", str(c).strip().lower()) for c in raw.columns]
    missing = [c for c in CSV_REQUIRED if c not in raw.columns]
    if missing:
        raise ValueError("Missing column(s): " + ", ".join(missing) +
                         ". Required columns: " + ", ".join(CSV_REQUIRED) + " (min_stock is optional).")
    if raw.empty:
        raise ValueError("The file has no product rows.")
    if len(raw) > MAX_CSV_ROWS:
        raise ValueError(f"Too many rows ({len(raw)}). Maximum is {MAX_CSV_ROWS} per file.")

    valid, errors, seen = [], [], {}
    for idx, row in raw.iterrows():
        line = idx + 2  # +1 for the header row, +1 because humans count from 1
        try:
            item = clean_product(row["name"], row["category"], row["purchase_price"],
                                 row["selling_price"], row["quantity"],
                                 row["min_stock"] if "min_stock" in raw.columns else None, default_min)
            key = item["name"].lower()
            if key in seen:
                raise ValueError(f"Duplicate product name (same as row {seen[key]}).")
            seen[key] = line
            valid.append(item)
        except ValueError as exc:
            errors.append({"row": line, "product": str(row["name"])[:40], "problem": str(exc)})
    return pd.DataFrame(valid, columns=CSV_COLUMNS), errors, len(raw)


def import_products(valid_rows: pd.DataFrame, update_existing: bool = False) -> dict:
    """Save validated rows in one transaction. Returns counts of added / updated / skipped."""
    added = updated = skipped = 0
    ts = calc.now_str()
    with get_conn(write=True) as conn:
        for r in valid_rows.to_dict("records"):
            existing = conn.execute("SELECT id FROM products WHERE name = ?", (r["name"],)).fetchone()
            if existing and update_existing:
                conn.execute(
                    """UPDATE products SET category=?, purchase_price=?, selling_price=?, quantity=?,
                       min_stock=?, updated_at=? WHERE id=?""",
                    (r["category"], r["purchase_price"], r["selling_price"], r["quantity"],
                     r["min_stock"], ts, existing["id"]))
                updated += 1
            elif existing:
                skipped += 1
            else:
                conn.execute(
                    """INSERT INTO products (name, category, purchase_price, selling_price, quantity,
                       min_stock, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)""",
                    (r["name"], r["category"], r["purchase_price"], r["selling_price"],
                     r["quantity"], r["min_stock"], ts, ts))
                added += 1
    return {"added": added, "updated": updated, "skipped": skipped}


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_customer(name, phone, email) -> dict:
    name = str(name or "").strip()
    if not 2 <= len(name) <= 80:
        raise ValueError("Customer name must be 2 to 80 characters.")
    phone_clean = re.sub(r"[\s\-()]", "", str(phone or ""))
    if not re.fullmatch(r"\+?\d{7,15}", phone_clean):
        raise ValueError("Phone number must have 7 to 15 digits (for example 0300-1234567).")
    email = str(email or "").strip()
    if email and (len(email) > 120 or not _EMAIL_RE.match(email)):
        raise ValueError("Email address does not look right (or leave it empty).")
    return {"name": name, "phone": phone_clean, "email": email or None}


def add_customer(name, phone, email=None, is_demo: bool = False) -> int:
    c = clean_customer(name, phone, email)
    with get_conn(write=True) as conn:
        cur = conn.execute(
            "INSERT INTO customers (name, phone, email, is_demo, created_at) VALUES (?,?,?,?,?) RETURNING id",
            (c["name"], c["phone"], c["email"], int(is_demo), calc.now_str()))
        return int(cur.fetchone()[0])


def update_customer(customer_id, name, phone, email=None) -> None:
    c = clean_customer(name, phone, email)
    with get_conn(write=True) as conn:
        cur = conn.execute("UPDATE customers SET name=?, phone=?, email=? WHERE id=?",
                           (c["name"], c["phone"], c["email"], int(customer_id)))
        if cur.rowcount == 0:
            raise ValueError("Customer not found.")


def delete_customer(customer_id) -> None:
    """Delete a customer. Their past orders stay and show as 'Walk-in customer'."""
    with get_conn(write=True) as conn:
        cur = conn.execute("DELETE FROM customers WHERE id=?", (int(customer_id),))
        if cur.rowcount == 0:
            raise ValueError("Customer not found.")


def get_customer(customer_id) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM customers WHERE id=?", (int(customer_id),)).fetchone()
    return dict(row) if row else None


def list_customers(search: str = "") -> pd.DataFrame:
    sql = """SELECT c.id, c.name, c.phone, c.email, c.created_at,
               (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) AS orders,
               COALESCE((SELECT SUM(o.total) FROM orders o
                         WHERE o.customer_id = c.id AND o.status = 'Completed'), 0) AS total_spent
             FROM customers c WHERE 1=1"""
    params: list = []
    if search and search.strip():
        sql += " AND (c.name ILIKE ? ESCAPE '\\' OR c.phone ILIKE ? ESCAPE '\\' OR c.email ILIKE ? ESCAPE '\\')"
        params += [_like(search)] * 3
    sql += " ORDER BY c.name"
    return _q(sql, params)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
def _deduct_stock(conn: _PGConnection, order_id: int) -> None:
    """Take an order's items out of stock ONCE. Raises ValueError if stock is not enough."""
    items = conn.execute(
        "SELECT product_id, product_name, quantity FROM order_items WHERE order_id=?", (order_id,)
    ).fetchall()
    ts = calc.now_str()
    for it in items:
        if it["product_id"] is None:
            raise ValueError(f"'{it['product_name']}' was deleted from your products, "
                             "so this order cannot be completed.")
        cur = conn.execute(
            "UPDATE products SET quantity = quantity - ?, updated_at = ? WHERE id = ? AND quantity >= ?",
            (it["quantity"], ts, it["product_id"], it["quantity"]))
        if cur.rowcount == 0:
            have = conn.execute("SELECT quantity FROM products WHERE id=?", (it["product_id"],)).fetchone()
            raise ValueError(f"Not enough stock for '{it['product_name']}': order needs {it['quantity']}, "
                             f"only {have['quantity']} available.")
    conn.execute("UPDATE orders SET stock_deducted = 1 WHERE id = ?", (order_id,))


def _restore_stock(conn: _PGConnection, order_id: int) -> None:
    """Put an order's items back into stock (only used when a completed order is undone)."""
    ts = calc.now_str()
    conn.execute(
        """UPDATE products SET quantity = quantity + (
               SELECT COALESCE(SUM(oi.quantity), 0) FROM order_items oi
               WHERE oi.order_id = ? AND oi.product_id = products.id), updated_at = ?
           WHERE id IN (SELECT product_id FROM order_items WHERE order_id = ? AND product_id IS NOT NULL)""",
        (order_id, ts, order_id))
    conn.execute("UPDATE orders SET stock_deducted = 0 WHERE id = ?", (order_id,))


def create_order(customer_id, items: list[dict], status: str = "Pending", order_date=None,
                 notes: str = "", request_id: str | None = None, is_demo: bool = False) -> int:
    """Save a new order. items = [{'product_id': 1, 'quantity': 2}, ...]

    * The order can never ask for more than the stock available right now.
    * If status is Completed, stock is reduced immediately (once).
    * request_id makes the same form submission safe against double clicks.
    """
    if status not in ORDER_STATUSES:
        raise ValueError("Unknown order status.")
    if not items:
        raise ValueError("Add at least one product to the order.")
    merged: dict[int, int] = {}
    for it in items:
        qty = calc.to_int(it.get("quantity"), "Quantity", 1, 1_000_000)
        pid = int(it["product_id"])
        merged[pid] = merged.get(pid, 0) + qty
    order_date = _date_str(order_date)
    notes = (notes or "").strip()[:300]
    ts = calc.now_str()
    try:
        with get_conn(write=True) as conn:
            if request_id and conn.execute("SELECT 1 FROM orders WHERE request_id=?", (request_id,)).fetchone():
                raise DuplicateOrderError("This order was already saved.")
            if customer_id is not None and not conn.execute(
                    "SELECT 1 FROM customers WHERE id=?", (int(customer_id),)).fetchone():
                raise ValueError("The selected customer no longer exists.")
            lines, total = [], 0.0
            for pid, qty in merged.items():
                p = conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                if not p:
                    raise ValueError("A selected product no longer exists.")
                if qty > p["quantity"]:
                    raise ValueError(f"Not enough stock for '{p['name']}': you asked for {qty}, "
                                     f"but only {p['quantity']} available.")
                lines.append((pid, p["name"], qty, p["selling_price"], p["purchase_price"]))
                total += qty * p["selling_price"]
            cur = conn.execute(
                """INSERT INTO orders (customer_id, status, total, order_date, notes, stock_deducted,
                   request_id, is_demo, created_at, updated_at) VALUES (?,?,?,?,?,0,?,?,?,?) RETURNING id""",
                (customer_id, status, total, order_date, notes or None, request_id, int(is_demo), ts, ts))
            order_id = int(cur.fetchone()[0])
            conn.executemany(
                """INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price, unit_cost)
                   VALUES (?,?,?,?,?,?)""", [(order_id, *line) for line in lines])
            if status == "Completed":
                _deduct_stock(conn, order_id)
            return order_id
    except psycopg2.IntegrityError:
        raise DuplicateOrderError("This order was already saved.") from None


def update_order_status(order_id, new_status: str) -> bool:
    """Change an order's status. Returns False if nothing changed.

    Stock rules (guarded by orders.stock_deducted, so they can never double-apply):
      * moving to Completed takes the items out of stock once;
      * moving a Completed order to any other status puts the items back.
    """
    if new_status not in ORDER_STATUSES:
        raise ValueError("Unknown order status.")
    with get_conn(write=True) as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (int(order_id),)).fetchone()
        if not order:
            raise ValueError("Order not found.")
        if order["status"] == new_status:
            return False
        if new_status == "Completed":
            if not order["stock_deducted"]:
                _deduct_stock(conn, order["id"])
        elif order["stock_deducted"]:
            _restore_stock(conn, order["id"])
        conn.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?",
                     (new_status, calc.now_str(), order["id"]))
    return True


def delete_order(order_id) -> None:
    with get_conn(write=True) as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (int(order_id),)).fetchone()
        if not order:
            raise ValueError("Order not found.")
        if order["stock_deducted"]:
            _restore_stock(conn, order["id"])
        conn.execute("DELETE FROM orders WHERE id=?", (order["id"],))


def get_order(order_id) -> tuple[dict | None, pd.DataFrame]:
    with get_conn() as conn:
        order = conn.execute(
            """SELECT o.*, COALESCE(c.name, 'Walk-in customer') AS customer
               FROM orders o LEFT JOIN customers c ON c.id = o.customer_id WHERE o.id=?""",
            (int(order_id),)).fetchone()
        item_cur = conn.execute(
            """SELECT product_name AS product, quantity, unit_price, quantity * unit_price AS subtotal
               FROM order_items WHERE order_id=? ORDER BY id""", (int(order_id),))
        items = pd.DataFrame([dict(r) for r in item_cur.fetchall()],
                             columns=[d.name if hasattr(d, "name") else d[0] for d in item_cur.description])
    return (dict(order) if order else None), items


def list_orders(statuses: list[str] | None = None, search: str = "", date_from: str | None = None,
                date_to: str | None = None, customer_id: int | None = None,
                limit: int | None = None) -> pd.DataFrame:
    sql = """SELECT o.id, o.order_date, COALESCE(c.name, 'Walk-in customer') AS customer,
               COALESCE((SELECT STRING_AGG(oi.product_name || ' x' || oi.quantity::text, ', ')
                         FROM order_items oi WHERE oi.order_id = o.id), '') AS items,
               o.total, o.status, COALESCE(o.notes, '') AS notes
             FROM orders o LEFT JOIN customers c ON c.id = o.customer_id WHERE 1=1"""
    params: list = []
    if statuses is not None:
        if not statuses:
            return _q(sql + " AND 1=0")
        sql += " AND o.status IN (%s)" % ",".join("?" * len(statuses))
        params += statuses
    if search and search.strip():
        sql += """ AND (c.name ILIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM order_items x
                   WHERE x.order_id = o.id AND x.product_name ILIKE ? ESCAPE '\\'))"""
        params += [_like(search)] * 2
    if date_from:
        sql += " AND o.order_date >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND o.order_date <= ?"
        params.append(date_to)
    if customer_id is not None:
        sql += " AND o.customer_id = ?"
        params.append(int(customer_id))
    sql += " ORDER BY o.order_date DESC, o.id DESC"
    if limit:
        sql += " LIMIT %d" % int(limit)
    return _q(sql, params)


# ---------------------------------------------------------------------------
# Expenses
# ---------------------------------------------------------------------------
def add_expense(expense_date, category, description, amount, is_demo: bool = False) -> int:
    category = str(category or "").strip()
    if not category or len(category) > 50:
        raise ValueError("Please choose an expense category.")
    description = str(description or "").strip()[:200]
    amt = calc.to_number(amount, "Amount", minimum=0.01)
    with get_conn(write=True) as conn:
        cur = conn.execute(
            """INSERT INTO expenses (expense_date, category, description, amount, is_demo, created_at)
               VALUES (?,?,?,?,?,?) RETURNING id""",
            (_date_str(expense_date), category, description or None, amt, int(is_demo), calc.now_str()))
        return int(cur.fetchone()[0])


def delete_expense(expense_id) -> None:
    with get_conn(write=True) as conn:
        cur = conn.execute("DELETE FROM expenses WHERE id=?", (int(expense_id),))
        if cur.rowcount == 0:
            raise ValueError("Expense not found.")


def list_expenses(date_from: str | None = None, date_to: str | None = None) -> pd.DataFrame:
    sql = "SELECT id, expense_date, category, COALESCE(description,'') AS description, amount FROM expenses WHERE 1=1"
    params: list = []
    if date_from:
        sql += " AND expense_date >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND expense_date <= ?"
        params.append(date_to)
    return _q(sql + " ORDER BY expense_date DESC, id DESC", params)


# ---------------------------------------------------------------------------
# Analytics (revenue vs profit)
# ---------------------------------------------------------------------------
def completed_items(date_from: str | None = None, date_to: str | None = None) -> pd.DataFrame:
    """One row per sold product line of COMPLETED orders. Only these count as revenue."""
    sql = """SELECT o.id AS order_id, o.order_date, oi.product_name AS product, oi.quantity,
               oi.unit_price, oi.unit_cost,
               oi.quantity * oi.unit_price AS revenue, oi.quantity * oi.unit_cost AS cost
             FROM order_items oi JOIN orders o ON o.id = oi.order_id WHERE o.status = 'Completed'"""
    params: list = []
    if date_from:
        sql += " AND o.order_date >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND o.order_date <= ?"
        params.append(date_to)
    return _q(sql + " ORDER BY o.order_date, o.id", params)


def summary(date_from: str | None = None, date_to: str | None = None) -> dict:
    items = completed_items(date_from, date_to)
    exp = list_expenses(date_from, date_to)
    result = calc.profit_breakdown(float(items["revenue"].sum()), float(items["cost"].sum()),
                                   float(exp["amount"].sum()))
    result["orders_completed"] = int(items["order_id"].nunique())
    result["units_sold"] = int(items["quantity"].sum())
    return result


def profit_series(date_from: str | None, date_to: str | None) -> pd.DataFrame:
    """Daily revenue, product cost, expenses and estimated profit (zero-filled for a date range)."""
    items = completed_items(date_from, date_to)
    exp = list_expenses(date_from, date_to)
    sales = (items.groupby("order_date").agg(revenue=("revenue", "sum"), cogs=("cost", "sum"))
             if not items.empty else pd.DataFrame({"revenue": [], "cogs": []}, dtype=float))
    spent = (exp.groupby("expense_date")["amount"].sum().rename("expenses")
             if not exp.empty else pd.Series([], name="expenses", dtype=float))
    df = sales.join(spent, how="outer").fillna(0.0)
    if date_from and date_to:
        full = pd.date_range(date_from, date_to).strftime("%Y-%m-%d")
        df = df.reindex(full, fill_value=0.0)
    df.index.name = "date"
    df = df.reset_index()
    for col in ("revenue", "cogs", "expenses"):
        if col not in df.columns:
            df[col] = 0.0
    df["profit"] = df["revenue"] - df["cogs"] - df["expenses"]
    df["date"] = pd.to_datetime(df["date"])
    return df[["date", "revenue", "cogs", "expenses", "profit"]]


def monthly_performance(months: int = 6) -> pd.DataFrame:
    start = calc.month_start(calc.today(), months - 1)
    series = profit_series(start.isoformat(), calc.today().isoformat())
    return calc.group_by_period(series, "date", "M", ["revenue", "cogs", "expenses", "profit"])


def top_products(date_from: str | None = None, date_to: str | None = None, n: int = 5) -> pd.DataFrame:
    items = completed_items(date_from, date_to)
    if items.empty:
        return pd.DataFrame(columns=["product", "units", "revenue", "profit"])
    grouped = items.groupby("product").agg(units=("quantity", "sum"), revenue=("revenue", "sum"),
                                           cost=("cost", "sum")).reset_index()
    grouped["profit"] = grouped["revenue"] - grouped["cost"]
    return grouped.sort_values("revenue", ascending=False).head(n)[["product", "units", "revenue", "profit"]]


def expenses_by_category(date_from: str | None = None, date_to: str | None = None) -> pd.DataFrame:
    exp = list_expenses(date_from, date_to)
    if exp.empty:
        return pd.DataFrame(columns=["category", "amount"])
    return exp.groupby("category")["amount"].sum().reset_index().sort_values("amount", ascending=False)


def inventory_report() -> pd.DataFrame:
    df = list_products()
    df["stock_value_cost"] = df["quantity"] * df["purchase_price"]
    df["stock_value_retail"] = df["quantity"] * df["selling_price"]
    df["potential_profit"] = df["stock_value_retail"] - df["stock_value_cost"]
    return df


def dashboard_stats() -> dict:
    with get_conn() as conn:
        orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        open_orders = conn.execute("SELECT COUNT(*) FROM orders WHERE status IN ('Pending','Processing')").fetchone()[0]
        products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        low = conn.execute("SELECT COUNT(*) FROM products WHERE quantity <= min_stock").fetchone()[0]
        out = conn.execute("SELECT COUNT(*) FROM products WHERE quantity <= 0").fetchone()[0]
    allt = summary()
    return {"total_orders": orders, "open_orders": open_orders, "products": products,
            "low_stock": low, "out_of_stock": out, "revenue": allt["revenue"],
            "net_profit": allt["net_profit"], "completed_orders": allt["orders_completed"]}


def business_alerts(currency: str = "PKR") -> list[tuple[str, str]]:
    """Plain-language alerts computed from real data. Returns [(level, message), ...]."""
    alerts: list[tuple[str, str]] = []
    stats = dashboard_stats()
    if stats["products"] == 0:
        return [("info", "You have no products yet. Add your first product on the Products page to get started.")]

    def names(df: pd.DataFrame) -> str:
        shown = ", ".join(df["name"].head(4))
        return shown + (f" and {len(df) - 4} more" if len(df) > 4 else "")

    low = low_stock_products()
    out = low[low["quantity"] <= 0]
    running = low[low["quantity"] > 0]
    if not out.empty:
        alerts.append(("error", f"{len(out)} product(s) are OUT of stock: {names(out)}."))
    if not running.empty:
        alerts.append(("warning", f"{len(running)} product(s) are running low: {names(running)}."))
    if stats["open_orders"]:
        alerts.append(("info", f"{stats['open_orders']} order(s) are still Pending or Processing."))

    today = calc.today()
    cur30 = summary((today - timedelta(days=29)).isoformat(), today.isoformat())
    prev30 = summary((today - timedelta(days=59)).isoformat(), (today - timedelta(days=30)).isoformat())
    change = calc.pct_change(cur30["revenue"], prev30["revenue"])
    if change is not None and change <= -20:
        alerts.append(("warning", f"Sales in the last 30 days are down {abs(change):.0f}% compared with the 30 days before."))
    elif change is not None and change >= 20:
        alerts.append(("success", f"Sales in the last 30 days are up {change:.0f}% compared with the 30 days before."))
    if cur30["net_profit"] < 0 and (cur30["revenue"] or cur30["expenses"]):
        alerts.append(("warning", f"In the last 30 days your product costs and expenses were higher than your sales "
                                  f"({currency} {abs(cur30['net_profit']):,.0f} loss)."))
    if not alerts:
        alerts.append(("success", "Everything looks healthy: no stock problems or unusual changes right now."))
    return alerts


# ---------------------------------------------------------------------------
# Saved reports
# ---------------------------------------------------------------------------
def save_report(name: str, report_type: str, date_from: str | None, date_to: str | None, data: dict) -> int:
    name = (name or "").strip()
    if not 2 <= len(name) <= 80:
        raise ValueError("Give the report a name (2 to 80 characters).")
    with get_conn(write=True) as conn:
        cur = conn.execute(
            """INSERT INTO saved_reports (name, report_type, date_from, date_to, summary_json, created_at)
               VALUES (?,?,?,?,?,?) RETURNING id""",
            (name, report_type, date_from, date_to, json.dumps(data, default=str), calc.now_str()))
        return int(cur.fetchone()[0])


def list_saved_reports() -> pd.DataFrame:
    return _q("""SELECT id, name, report_type, date_from, date_to, created_at, summary_json
                 FROM saved_reports ORDER BY id DESC""")


def delete_saved_report(report_id) -> None:
    with get_conn(write=True) as conn:
        conn.execute("DELETE FROM saved_reports WHERE id=?", (int(report_id),))


# ---------------------------------------------------------------------------
# Snapshot of business data for the AI assistant
# ---------------------------------------------------------------------------
def business_snapshot() -> str:
    """A compact text summary of REAL records. The AI is told to use only this."""
    profile = get_profile() or {}
    cur = profile.get("currency", "PKR")
    today = calc.today()

    def m(x: float) -> str:
        return f"{cur} {x:,.0f}"

    lines = [f"Business: {profile.get('name', 'Unknown')} (category: {profile.get('category', 'Unknown')})",
             f"Today's date: {today.isoformat()}. Currency: {cur}."]
    stats = dashboard_stats()
    lines.append(f"Products: {stats['products']}. Orders recorded: {stats['total_orders']} "
                 f"({stats['open_orders']} pending/processing, {stats['completed_orders']} completed).")
    if stats["products"] == 0:
        lines.append("NO PRODUCT DATA has been entered yet.")
    low = low_stock_products()
    if low.empty:
        lines.append("Low-stock products: none.")
    else:
        lines.append("Low-stock products (quantity / minimum): " +
                     "; ".join(f"{r.name} ({r.quantity}/{r.min_stock})" for r in low.head(20).itertuples()))
    allt = summary()
    lines.append(f"ALL TIME: revenue {m(allt['revenue'])}, product cost {m(allt['cogs'])}, expenses {m(allt['expenses'])}, "
                 f"estimated net profit {m(allt['net_profit'])}.")
    d30, d60 = (today - timedelta(days=29)).isoformat(), (today - timedelta(days=59)).isoformat()
    last = summary(d30, today.isoformat())
    prev = summary(d60, (today - timedelta(days=30)).isoformat())
    lines.append(f"LAST 30 DAYS: revenue {m(last['revenue'])}, product cost {m(last['cogs'])}, expenses {m(last['expenses'])}, "
                 f"estimated net profit {m(last['net_profit'])}, completed orders {last['orders_completed']}.")
    lines.append(f"PREVIOUS 30 DAYS: revenue {m(prev['revenue'])}, estimated net profit {m(prev['net_profit'])}, "
                 f"completed orders {prev['orders_completed']}.")
    top = top_products(d30, today.isoformat(), 5)
    if top.empty:
        lines.append("Top products (last 30 days): no completed sales in this period.")
    else:
        lines.append("Top products by revenue (last 30 days): " + "; ".join(
            f"{r.product} ({int(r.units)} sold, revenue {m(r.revenue)}, profit {m(r.profit)})" for r in top.itertuples()))
    cats = expenses_by_category(d30, today.isoformat())
    lines.append("Expenses by category (last 30 days): " + (
        "; ".join(f"{r.category} {m(r.amount)}" for r in cats.itertuples()) if not cats.empty else "none recorded."))
    recent = list_orders(limit=5)
    if recent.empty:
        lines.append("Recent orders: none recorded.")
    else:
        lines.append("Most recent orders: " + "; ".join(
            f"#{r.id} {r.order_date} {r.customer} {m(r.total)} [{r.status}]" for r in recent.itertuples()))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Demo data (clearly labelled, removable) and reset
# ---------------------------------------------------------------------------
_DEMO_PRODUCTS = [  # name, category, purchase, selling, stock, minimum
    ("Basmati Rice 5kg", "Grocery", 1450, 1890, 400, 15),
    ("Cooking Oil 1L", "Grocery", 520, 690, 450, 20),
    ("Sugar 1kg", "Grocery", 135, 180, 400, 20),
    ("Tea Pack 430g", "Beverages", 620, 840, 300, 12),
    ("Cold Drink 1.5L", "Beverages", 150, 220, 500, 24),
    ("Potato Chips", "Snacks", 45, 70, 30, 30),  # stays low on purpose: shows the low-stock alert
    ("Biscuit Family Pack", "Snacks", 95, 140, 400, 20),
    ("Dishwash Liquid", "Household", 260, 390, 250, 10),
    ("Laundry Detergent 1kg", "Household", 410, 580, 250, 10),
    ("Bath Soap", "Personal Care", 85, 135, 450, 25),
    ("Shampoo Sachet Box", "Personal Care", 190, 300, 250, 12),
    ("Notebook 200 pages", "Stationery", 110, 170, 14, 15),  # runs out on purpose: shows the out-of-stock alert
]
_DEMO_CUSTOMERS = [("Ahmed Raza", "03001234567", "ahmed@example.com"), ("Sana Malik", "03217654321", None),
                   ("Bilal Khan", "03335558888", None), ("Ayesha Noor", "03451112233", "ayesha@example.com"),
                   ("Usman Tariq", "03009990000", None)]


def load_demo_data() -> dict:
    """Add clearly labelled sample records (is_demo = 1). Existing real data is not touched."""
    rng = random.Random(42)
    today = calc.today()
    product_ids = []
    for name, cat, buy, sell, qty, mn in _DEMO_PRODUCTS:
        try:
            product_ids.append(add_product(name, cat, buy, sell, qty, mn, is_demo=True))
        except ValueError:
            pass  # a real product with that name already exists: leave it alone
    customer_ids = [add_customer(n, p, e, is_demo=True) for n, p, e in _DEMO_CUSTOMERS]
    orders = 0
    for _ in range(110):
        if not product_ids:
            break
        picks = rng.sample(product_ids, k=min(len(product_ids), rng.randint(1, 3)))
        status = rng.choices(["Completed", "Pending", "Cancelled"], weights=[85, 8, 7])[0]
        try:
            create_order(rng.choice(customer_ids + [None]),
                         [{"product_id": p, "quantity": rng.randint(1, 5)} for p in picks],
                         status=status, order_date=today - timedelta(days=rng.randint(0, 59)),
                         notes="Demo order", is_demo=True)
            orders += 1
        except ValueError:
            continue  # a demo product ran out of stock: skip this order
    expenses = 0
    for months_back in (0, 1):
        first = calc.month_start(today, months_back)
        for day_offset, cat, desc, amt in ((0, "Rent", "Shop rent", 9000), (4, "Electricity & Utilities", "Electricity bill", 3500),
                                           (6, "Salaries", "Helper salary", 6000), (9, "Internet & Phone", "Internet", 1200)):
            when = first + timedelta(days=day_offset)
            if when <= today:
                add_expense(when, cat, desc + " (demo)", amt, is_demo=True)
                expenses += 1
    return {"products": len(product_ids), "customers": len(customer_ids), "orders": orders, "expenses": expenses}


def clear_demo_data() -> None:
    """Remove only the demo records. Stock from demo orders is restored first, then demo rows are deleted."""
    with get_conn(write=True) as conn:
        for row in conn.execute("SELECT id, stock_deducted FROM orders WHERE is_demo = 1").fetchall():
            if row["stock_deducted"]:
                _restore_stock(conn, row["id"])
        conn.execute("DELETE FROM orders WHERE is_demo = 1")
        conn.execute("DELETE FROM expenses WHERE is_demo = 1")
        conn.execute("DELETE FROM customers WHERE is_demo = 1")
        conn.execute("DELETE FROM products WHERE is_demo = 1")


def has_demo_data() -> bool:
    with get_conn() as conn:
        return any(conn.execute(f"SELECT 1 FROM {t} WHERE is_demo = 1 LIMIT 1").fetchone()
                   for t in ("products", "customers", "orders", "expenses"))


def reset_all_data() -> None:
    """Delete ALL business records (the business profile is kept)."""
    with get_conn(write=True) as conn:
        for table in ("order_items", "orders", "expenses", "customers", "products", "saved_reports"):
            conn.execute(f"DELETE FROM {table}")