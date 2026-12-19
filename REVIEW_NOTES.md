# ShopWise AI — Review notes

## Changes made in this review
- Replaced the phrase “real profit” on the welcome page with “estimated profit”, matching the calculation shown in Finance & Reports.
- Softened the absolute “never oversell” claim to “help prevent overselling”.
- Added a visible warning on the first-run page and Settings → Data that local SQLite storage is not durable on Streamlit Community Cloud.

## Checks completed in this environment
- All 22 Python source files compiled successfully.
- All 36 tests in `tests/test_core.py` passed.
- Project structure was inspected: app entry point, 11 views, database layer/schema, utility modules, tests, Streamlit configuration, secrets example, README and ignore rules.

## Checks not completed here
- The full UI/AI test suite could not be collected because Streamlit is not installed in this environment.
- Installing missing packages was blocked by unavailable package-index network access.
- A live Groq request was not run; it requires the user's own API key.
- A real interactive browser/mobile visual review was not possible in this environment.

## Important scope limitations (not bugs hidden by the UI)
- This is currently a single-business app with no password/login or multi-user separation.
- The current database is SQLite, not Supabase.
- Streamlit Community Cloud local disk is temporary; connect a persistent database before using this for real business records.
- Groq AI requires a user-provided API key and is subject to provider limits.
