# 🛍️ ShopWise AI — Manage Smarter. Grow Better.

An AI-powered business manager for small shops and home businesses, built with **Streamlit + SQLite + Groq + Plotly + Pandas**.
Products, inventory, orders, customers, expenses, profit, reports and an AI assistant, all in one simple app.

## What works

| Area | Features |
|---|---|
| Setup | Business name + category, no fake login (single-business app, no password) |
| Dashboard | Total sales, orders, estimated profit, products, low stock, alerts, recent orders, sales + monthly charts, all from real records |
| Products | Add, edit, delete, search, category filter, **CSV import** with row-by-row validation, CSV download |
| Inventory | Stock overview, low/out-of-stock alerts, add/remove/set stock, per-product minimum level |
| Orders | Cart-style order creation, automatic totals, 4 statuses, history, status updates, stock rules below |
| Customers | Name, phone, optional email, search, edit, delete, order history, total spent |
| Finance | Expenses, revenue vs profit (clearly separated), daily / weekly / monthly summaries |
| Reports | Sales, expenses, profit, inventory; date filters; interactive charts; CSV export; saved summaries |
| AI Assistant | Groq chat that answers **only from your records** and says so when data is missing |
| AI Marketing | Descriptions, captions, post ideas, promo messages in English / Urdu / Roman Urdu |
| Settings | Business info, currency (default PKR), language, AI on/off + model, demo data, reset |

### Stock and order rules (tested)
- An order can never ask for more than the stock available.
- Stock is reduced **only when an order is Completed**, exactly once (guarded by an `orders.stock_deducted` flag inside a database transaction).
- Moving a Completed order to Pending / Processing / Cancelled puts the stock back (once).
- Completing an order whose stock ran out fails cleanly: nothing is half-saved.
- A one-time `request_id` on every order form means a double-click cannot save two orders.
- Product cost and price are copied into each order line, so old profit numbers stay correct when prices change later.
- **Revenue** = money from Completed orders. **Estimated profit** = revenue − cost of the items sold − expenses.

## Project structure
```
ShopWise-AI/
├── app.py                  # theme, first-run check, navigation
├── requirements.txt
├── views/                  # one file per page (see note below)
│   ├── welcome.py  dashboard.py  products.py  inventory.py  orders.py
│   └── customers.py  finance.py  reports.py  ai_assistant.py  marketing.py  settings.py
├── database/
│   ├── schema.sql          # tables, relationships, constraints
│   └── db.py               # ALL database logic (no Streamlit code)
├── utils/
│   ├── calculations.py     # pure maths, dates, validation helpers
│   ├── helpers.py          # UI cards, CSS, CSV export, shared widgets
│   └── ai.py               # Groq calls + friendly error handling
├── tests/                  # automated tests
├── .streamlit/
│   ├── config.toml         # green/teal theme
│   └── secrets.toml.example
└── .gitignore              # keeps secrets.toml and *.db out of GitHub
```
> **Why `views/` and not `pages/`?** With `st.navigation`, a folder named `pages/` makes Streamlit run a page file directly when someone opens a bookmarked link on a cold server, skipping the theme and navigation. Naming it `views/` avoids that (tested).

### Database relationships
`business_profile` (1 row) · `products` · `customers` · `orders` → `customers` (optional) · `order_items` → `orders` (cascade) and → `products` (set null, name kept) · `expenses` · `saved_reports`.

## Run it locally
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```
Optional AI: copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and paste your free key from console.groq.com. Without a key, everything except the two AI pages still works.

## Run the tests
```bash
pip install pytest
python -m pytest tests -q
```
Covers stock/order logic, profit maths, CSV validation, every page rendering (empty and with demo data), form interactions, and AI error handling (Groq is mocked, so no key is needed).

## Deploy (free) on Streamlit Community Cloud
1. Push the project to a **GitHub** repo (`secrets.toml` and `*.db` are already git-ignored).
2. Go to share.streamlit.io → **New app** → pick the repo, branch and `app.py`.
3. Under **Advanced settings → Secrets** paste: `GROQ_API_KEY = "your-key"`.
4. Deploy.

## Free-tier limitations (check each provider's page, limits change)
- **Streamlit Community Cloud:** free, but apps go to sleep after inactivity and take a moment to wake up. **Its disk is temporary: a SQLite file is wiped when the app restarts or is redeployed.** Fine for a hackathon demo (use the built-in demo data), not for real long-term records.
- **Groq:** free tier is rate-limited per minute/day and model lists change. If you see a "limit reached" or "model not available" message, wait or change the model name in Settings → "Test AI connection".
- **SQLite:** great for one user; not meant for many people editing at the same time.

## Making data permanent later
`database/db.py` is the only file that talks to the database. To keep data permanently for free, move it to **Supabase (Postgres)**; Supabase's free plan has a small database size limit and pauses projects after a period of inactivity. Supabase Auth can also provide real multi-user login.
