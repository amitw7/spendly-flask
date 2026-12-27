import os
import secrets
import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

from flask import Flask, abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import close_db, get_db, init_db, seed_db

CATEGORIES = ["Food", "Transport", "Shopping", "Bills", "Health", "Entertainment", "Other"]
BASE_DIR = Path(__file__).parent


def load_secret_key():
    """Use SECRET_KEY if set, otherwise keep a random key in a local file."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = BASE_DIR / ".secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret_key(),
    DATABASE=str(BASE_DIR / "expense_tracker.db"),
    SESSION_COOKIE_SAMESITE="Lax",
)
app.teardown_appcontext(close_db)


@app.template_filter("rupees")
def rupees(paise):
    return f"₹{paise / 100:,.2f}"


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def load_user_and_check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
            abort(400)
    g.user = None
    if "user_id" in session:
        g.user = get_db().execute(
            "SELECT id, name, email FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def sign_in(user_id):
    session.clear()
    session["user_id"] = user_id
    return redirect(url_for("profile"))


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or "@" not in email:
            error = "Enter your name and a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        else:
            db = get_db()
            try:
                with db:
                    user_id = db.execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        (name, email, generate_password_hash(password)),
                    ).lastrowid
                return sign_in(user_id)
            except sqlite3.IntegrityError:
                error = "An account with that email already exists."
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE email = ?",
            (request.form.get("email", "").strip().lower(),),
        ).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            return sign_in(user["id"])
        error = "Wrong email or password."
    return render_template("login.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("landing"))


def valid_date(text):
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


@app.route("/profile")
@login_required
def profile():
    start = request.args.get("from", "")
    end = request.args.get("to", "")
    where, params = "user_id = ?", [g.user["id"]]
    if valid_date(start):
        where += " AND date >= ?"
        params.append(start)
    if valid_date(end):
        where += " AND date <= ?"
        params.append(end)
    db = get_db()
    expenses = db.execute(
        f"SELECT * FROM expenses WHERE {where} ORDER BY date DESC, id DESC", params
    ).fetchall()
    breakdown = db.execute(
        f"SELECT category, SUM(amount) AS amount FROM expenses WHERE {where}"
        " GROUP BY category ORDER BY amount DESC", params
    ).fetchall()
    return render_template(
        "profile.html", expenses=expenses, breakdown=breakdown,
        total=sum(row["amount"] for row in breakdown), start=start, end=end,
    )


def read_expense_form():
    """Return (values, error) from the submitted expense form."""
    values = {key: request.form.get(key, "").strip()
              for key in ("amount", "category", "date", "description")}
    try:
        amount = Decimal(values["amount"])
        if not (amount.is_finite() and Decimal("0.01") <= amount <= Decimal("1000000000")):
            raise InvalidOperation
        if amount != amount.quantize(Decimal("0.01")):
            raise InvalidOperation
    except InvalidOperation:
        return values, "Enter an amount above zero with at most two decimals."
    if values["category"] not in CATEGORIES:
        return values, "Choose a category from the list."
    if not valid_date(values["date"]):
        return values, "Enter a valid date."
    values["paise"] = int(amount * 100)
    return values, None


def expense_form(title, values, error=None):
    return render_template(
        "expense_form.html", title=title, values=values, error=error, categories=CATEGORIES
    )


def own_expense(expense_id):
    row = get_db().execute(
        "SELECT * FROM expenses WHERE id = ? AND user_id = ?", (expense_id, g.user["id"])
    ).fetchone()
    if row is None:
        abort(404)
    return row


@app.route("/expenses/add", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "POST":
        values, error = read_expense_form()
        if error:
            return expense_form("Add expense", values, error)
        with get_db() as db:
            db.execute(
                "INSERT INTO expenses (user_id, amount, category, date, description)"
                " VALUES (?, ?, ?, ?, ?)",
                (g.user["id"], values["paise"], values["category"], values["date"],
                 values["description"]),
            )
        return redirect(url_for("profile"))
    return expense_form("Add expense", {"date": date.today().isoformat()})


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(id):
    row = own_expense(id)
    if request.method == "POST":
        values, error = read_expense_form()
        if error:
            return expense_form("Edit expense", values, error)
        with get_db() as db:
            db.execute(
                "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ?"
                " WHERE id = ? AND user_id = ?",
                (values["paise"], values["category"], values["date"], values["description"],
                 id, g.user["id"]),
            )
        return redirect(url_for("profile"))
    return expense_form("Edit expense", {**row, "amount": f"{row['amount'] / 100:.2f}"})


@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])
@login_required
def delete_expense(id):
    row = own_expense(id)
    if request.method == "POST":
        with get_db() as db:
            db.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (id, g.user["id"]))
        return redirect(url_for("profile"))
    return render_template("delete.html", expense=row)


if __name__ == "__main__":
    with app.app_context():
        init_db()
        seed_db()
    app.run(debug=True, port=5001)
