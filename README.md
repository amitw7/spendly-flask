# Spendly

Expense tracker built with Flask and SQLite.

    python3 -m venv venv
    venv/bin/pip install -r requirements.txt
    venv/bin/python app.py      # http://127.0.0.1:5001
    venv/bin/python -m pytest

The first run creates a demo account; its sign-in details are in `seed_db()` in `database/db.py`.

Built on a course-style Flask starter (landing, sign-in and register pages, and styles). I added the database, accounts, expense management, summary, date filter and tests with help from Claude Code.
