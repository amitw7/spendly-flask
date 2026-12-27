import pytest

from app import app as flask_app
from database.db import init_db


@pytest.fixture
def app(tmp_path):
    flask_app.config.update(TESTING=True, DATABASE=str(tmp_path / "test.db"))
    with flask_app.app_context():
        init_db()
    return flask_app


def post(client, url, **data):
    client.get("/login")
    with client.session_transaction() as s:
        data["csrf"] = s["csrf"]
    return client.post(url, data=data)


def register(client, email):
    return post(client, "/register", name="Test", email=email, password="test-password")


EXPENSE = dict(amount="12.50", category="Food", date="2026-01-15", description="Lunch")


def test_login_required(client):
    assert client.get("/profile").status_code == 302


def test_post_without_csrf_is_rejected(client):
    assert client.post("/login", data={}).status_code == 400


def test_add_edit_filter_delete(client):
    register(client, "a@example.com")
    post(client, "/expenses/add", **EXPENSE)
    assert "₹12.50" in client.get("/profile").text
    post(client, "/expenses/1/edit", **{**EXPENSE, "amount": "20"})
    assert "₹20.00" in client.get("/profile").text
    assert "Lunch" not in client.get("/profile?from=2026-02-01").text
    post(client, "/expenses/1/delete")
    assert "Lunch" not in client.get("/profile").text


@pytest.mark.parametrize("amount", ["0", "-5", "abc", "NaN", "1.005"])
def test_bad_amount_is_rejected(client, amount):
    register(client, "a@example.com")
    response = post(client, "/expenses/add", **{**EXPENSE, "amount": amount})
    assert response.status_code == 200
    assert "Lunch" not in client.get("/profile").text


def test_other_users_expense_is_hidden(client):
    register(client, "a@example.com")
    post(client, "/expenses/add", **EXPENSE)
    post(client, "/logout")
    register(client, "b@example.com")
    assert client.get("/expenses/1/edit").status_code == 404
    assert post(client, "/expenses/1/delete").status_code == 404


def test_login_and_duplicate_email(client):
    register(client, "a@example.com")
    post(client, "/logout")
    assert "already exists" in register(client, "a@example.com").text
    assert "Wrong email" in post(client, "/login", email="a@example.com", password="nope").text
    response = post(client, "/login", email="a@example.com", password="test-password")
    assert response.headers["Location"].endswith("/profile")
