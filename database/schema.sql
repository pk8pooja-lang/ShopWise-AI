-- ShopWise AI database schema (SQLite)
-- Run automatically by database/db.py. Safe to run many times (IF NOT EXISTS).

PRAGMA foreign_keys = ON;

-- One row only (id = 1): the business that uses this app.
CREATE TABLE IF NOT EXISTS business_profile (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    name              TEXT    NOT NULL,
    category          TEXT    NOT NULL,
    currency          TEXT    NOT NULL DEFAULT 'PKR',
    language          TEXT    NOT NULL DEFAULT 'English',
    ai_model          TEXT    NOT NULL DEFAULT 'llama-3.3-70b-versatile',
    ai_enabled        INTEGER NOT NULL DEFAULT 1 CHECK (ai_enabled IN (0, 1)),
    default_min_stock INTEGER NOT NULL DEFAULT 5 CHECK (default_min_stock >= 0),
    created_at        TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    category       TEXT    NOT NULL DEFAULT 'General',
    purchase_price REAL    NOT NULL CHECK (purchase_price >= 0),
    selling_price  REAL    NOT NULL CHECK (selling_price >= 0),
    quantity       INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    min_stock      INTEGER NOT NULL DEFAULT 5 CHECK (min_stock >= 0),
    is_demo        INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT    NOT NULL,
    updated_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    phone      TEXT NOT NULL,
    email      TEXT,
    is_demo    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- stock_deducted = 1 means this order has already taken its items out of stock.
-- It is what guarantees stock is never deducted twice for the same order.
-- request_id is a one-time token created by the form: double-clicks cannot save two orders.
CREATE TABLE IF NOT EXISTS orders (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id    INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    status         TEXT NOT NULL DEFAULT 'Pending'
                   CHECK (status IN ('Pending', 'Processing', 'Completed', 'Cancelled')),
    total          REAL NOT NULL CHECK (total >= 0),
    order_date     TEXT NOT NULL,            -- YYYY-MM-DD
    notes          TEXT,
    stock_deducted INTEGER NOT NULL DEFAULT 0 CHECK (stock_deducted IN (0, 1)),
    request_id     TEXT UNIQUE,
    is_demo        INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

-- unit_price and unit_cost are copied from the product when the order is saved,
-- so old orders keep correct revenue/profit even if prices change later.
CREATE TABLE IF NOT EXISTS order_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id   INTEGER REFERENCES products(id) ON DELETE SET NULL,
    product_name TEXT    NOT NULL,
    quantity     INTEGER NOT NULL CHECK (quantity > 0),
    unit_price   REAL    NOT NULL CHECK (unit_price >= 0),
    unit_cost    REAL    NOT NULL CHECK (unit_cost >= 0)
);

CREATE TABLE IF NOT EXISTS expenses (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date TEXT NOT NULL,              -- YYYY-MM-DD
    category     TEXT NOT NULL,
    description  TEXT,
    amount       REAL NOT NULL CHECK (amount > 0),
    is_demo      INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_reports (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    report_type  TEXT NOT NULL,
    date_from    TEXT,
    date_to      TEXT,
    summary_json TEXT NOT NULL,
    created_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_date       ON orders(order_date);
CREATE INDEX IF NOT EXISTS idx_orders_status     ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_customer   ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_items_order       ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_expenses_date     ON expenses(expense_date);
