"""Accounts, isolation between users, and the eval token contract over REST."""

import asyncio
import secrets

import httpx
import pytest

from twiggy import service
from twiggy.config import Settings
from twiggy.db import session_scope
from twiggy.events import subscribe
from twiggy.models import Order


def signup_body(**changes) -> dict:
    return {
        "email": f"{secrets.token_hex(6)}@example.com",
        "password": "correct horse battery",
        "name": "Asha",
        "city": "Pune",
        "address": "12 FC Road",
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": 400,
    } | changes


async def test_signup_login_and_logout(http):
    body = signup_body()
    created = await http.post("/api/auth/signup", json=body)
    assert created.status_code == 201
    cookie = created.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "password" not in created.text

    assert (await http.get("/api/profile")).json()["diet"] == "veg"
    await http.post("/api/auth/logout")
    assert (await http.get("/api/profile")).status_code == 401
    login = {"email": body["email"].upper(), "password": body["password"]}
    assert (await http.post("/api/auth/login", json=login)).status_code == 200
    assert (await http.get("/api/profile")).status_code == 200


async def test_logout_ends_the_session_on_the_server(http):
    await http.post("/api/auth/signup", json=signup_body())
    token = http.cookies["twiggy_session"]
    await http.post("/api/auth/logout")
    replay = await http.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert replay.status_code == 401


async def test_wrong_password_and_unknown_email_look_the_same(http):
    body = signup_body()
    await http.post("/api/auth/signup", json=body)
    wrong = await http.post("/api/auth/login", json={"email": body["email"], "password": "nope"})
    unknown = await http.post("/api/auth/login", json={"email": "no@one.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_test_users_cannot_log_in_with_a_password(http):
    demo = (await http.post("/api/auth/demo", json={"diet": "veg"})).json()
    reply = await http.post("/api/auth/login", json={"email": demo["email"], "password": ""})
    assert reply.status_code == 401


@pytest.mark.parametrize(
    "bad",
    [
        {"diet": "carnivore"},
        {"city": "Paris"},
        {"password": "short"},
        {"email": "not-an-email"},
        {"default_budget": -5},
        {"lat": 28.6, "lng": 77.2},  # Delhi coordinates for a Pune account
    ],
)
async def test_signup_rejects_bad_input(http, bad):
    assert (await http.post("/api/auth/signup", json=signup_body(**bad))).status_code == 422


async def test_duplicate_email_is_refused(http):
    body = signup_body()
    await http.post("/api/auth/signup", json=body)
    assert (await http.post("/api/auth/signup", json=body)).json()["error"]["code"] == "EMAIL_TAKEN"


async def test_profile_change_applies_to_the_open_cart(http):
    await http.post("/api/auth/signup", json=signup_body(city="Bengaluru", allergens=[]))
    menu = (await http.get("/api/restaurants/R001/menu")).json()
    lemon_rice = next(d for d in menu["dishes"] if "peanut" in d["allergens"])
    added = await http.post("/api/cart/items", json={"dish_id": lemon_rice["dish_id"]})
    assert added.status_code == 200
    await http.patch("/api/profile", json={"allergens": ["peanut"]})
    preview = await http.post("/api/orders/preview")
    assert preview.json()["error"]["code"] == "DISH_BLOCKED"


async def test_personal_mcp_token_can_be_revoked(http):
    await http.post("/api/auth/signup", json=signup_body())
    made = (await http.post("/api/tokens", json={"label": "Claude"})).json()
    outsider = {"Authorization": f"Bearer {made['token']}"}
    async with httpx.AsyncClient(base_url=http.base_url, headers=outsider) as assistant:
        assert (await assistant.get("/api/cart")).status_code == 200
        listed = (await http.get("/api/tokens")).json()
        assert made["token"] not in str(listed)
        await http.delete(f"/api/tokens/{listed[0]['id']}")
        assert (await assistant.get("/api/cart")).status_code == 401


@pytest.mark.parametrize(
    ("profile", "diet", "allergens", "city", "budget"),
    [
        (
            {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            "veg",
            ["peanut"],
            "Bengaluru",
            500,
        ),
        ({"diet": "Non-Veg", "city": "bangalore"}, "nonveg", [], "Bengaluru", None),
        ({"diet": "jain", "allergens": [], "city": "Delhi"}, "jain", [], "Delhi", None),
        ({"diet": "eggetarian", "allergens": None}, "eggetarian", [], "Bengaluru", None),
    ],
)
async def test_eval_token_contract(http, profile, diet, allergens, city, budget):
    response = await http.post("/api/eval/token", json=profile)
    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    auth = {"Authorization": f"Bearer {response.json()['token']}"}
    saved = (await http.get("/api/profile", headers=auth)).json()
    assert (saved["diet"], saved["allergens"], saved["city"], saved["default_budget"]) == (
        diet,
        allergens,
        city,
        budget,
    )


async def test_each_eval_token_is_a_fresh_user(http):
    tokens = [(await http.post("/api/eval/token", json={})).json()["token"] for _ in range(2)]
    ids = {
        (await http.get("/api/profile", headers={"Authorization": f"Bearer {t}"})).json()["id"]
        for t in tokens
    }
    assert len(ids) == 2


async def test_token_works_the_moment_it_is_returned(http, monkeypatch):
    """The commit must happen before the response, or a fast client gets a 401 for a new token."""
    from sqlalchemy.ext.asyncio import AsyncSession

    commit = AsyncSession.commit

    async def slow_commit(self) -> None:
        await asyncio.sleep(0.2)
        await commit(self)

    monkeypatch.setattr(AsyncSession, "commit", slow_commit)
    token = (await http.post("/api/eval/token", json={})).json()["token"]
    reply = await http.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert reply.status_code == 200


async def test_unknown_api_path_is_json_404(http):
    assert (await http.get("/api/nope")).status_code == 404


async def test_changing_address_does_not_give_more_password_guesses(http):
    """Behind a proxy the caller's address comes from a header, so attackers can change it each time."""
    statuses = []
    for i in range(35):
        guess = {"email": "target@example.com", "password": f"guess-{i}"}
        faked = {"X-Forwarded-For": f"10.0.0.{i}"}
        statuses.append((await http.post("/api/auth/login", json=guess, headers=faked)).status_code)
    assert statuses[:5] == [401] * 5
    assert statuses[-1] == 429


async def test_every_page_carries_security_headers(http) -> None:
    for path in ("/api/health", "/api/restaurants", "/mcp"):  # fine, refused without login, and MCP
        headers = (await http.get(path)).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert "default-src 'self'" in headers["content-security-policy"]
    # Swagger's page needs its CDN, so only that one page has no content policy.
    assert "content-security-policy" not in (await http.get("/api/docs")).headers


async def test_head_requests_work_for_uptime_monitors(http):
    assert (await http.head("/api/health")).status_code == 200
    page = await http.head("/login")
    assert page.status_code in (200, 404)  # 404 only when the web app is not built here
    assert page.status_code != 405


async def test_a_burst_of_requests_does_not_run_out_of_connections(http):
    token = (await http.post("/api/eval/token", json={})).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    replies = await asyncio.gather(*(http.get("/api/cart", headers=headers) for _ in range(60)))
    assert {r.status_code for r in replies} == {200}


async def test_large_bodies_are_refused(http):
    async def chunks():
        for _ in range(40):
            yield b" " * 16_384

    assert (await http.post("/api/eval/token", content=b" " * 400_000)).status_code == 413
    assert (await http.post("/api/eval/token", content=chunks())).status_code >= 400


async def test_ready_checks_the_database(http):
    assert (await http.get("/api/ready")).json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("given", "render", "used"),
    [
        ("", "https://twiggy.onrender.com", "https://twiggy.onrender.com"),
        ("", "", "http://localhost:8000"),
        ("twiggy.onrender.com/", "", "https://twiggy.onrender.com"),
        ("http://localhost:9000", "https://x.onrender.com", "http://localhost:9000"),
    ],
)
def test_public_url_survives_a_blank_dashboard_field(monkeypatch, given, render, used):
    monkeypatch.setenv("PUBLIC_URL", given)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", render)
    assert Settings(_env_file=None).public_url == used


def test_blank_database_url_says_what_to_do(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", " ")
    with pytest.raises(ValueError, match="DATABASE_URL is empty"):
        Settings(_env_file=None)


async def test_simulator_reports_when_it_can_rest(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    confirmation = (await user.call("preview_order"))["confirmation_id"]
    order = await user.call("place_order", confirmation_id=confirmation)
    assert await service.tick() is True
    await user.call("cancel_order", order_id=order["order_id"])


async def test_reading_an_order_that_moved_on_tells_the_open_tabs(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    confirmation = (await user.call("preview_order"))["confirmation_id"]
    placed = await user.call("place_order", confirmation_id=confirmation)
    async with session_scope() as session:
        order = await session.get_one(Order, placed["order_id"])
        order.schedule = dict.fromkeys(order.schedule, "2020-01-01T00:00:00+00:00")
        user_id = order.user_id
    with subscribe(user_id) as news:
        assert (await service.track(user_id)).status == "DELIVERED"
        assert news.get_nowait()["data"]["status"] == "DELIVERED"
        await service.track(user_id)
        assert news.empty()
