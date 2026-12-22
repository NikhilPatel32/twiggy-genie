import asyncio
import os

from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.main import app
from app.db.database import SessionLocal
from app.models import AuthSession
from app.models.user import utcnow
from app.services.auth import digest

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason=("Set TEST_DATABASE_URL to the " "seeded twiggy_test database"),
)


BASE = "http://127.0.0.1:8000"
URL = BASE + "/mcp"


REQUIRED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


@asynccontextmanager
async def http_client(token=None):

    headers = {"Authorization": f"Bearer {token}"} if token else {}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=BASE, headers=headers
    ) as client:

        yield client


async def new_user(**overrides):

    async with http_client() as client:

        profile = {
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 500,
            **overrides,
        }

        response = await client.post("/api/eval/token", json=profile)

        response.raise_for_status()

        return response.json()["token"]


@asynccontextmanager
async def session(token):

    async with http_client(token) as http:

        async with streamable_http_client(URL, http_client=http) as (read, write, _):

            async with ClientSession(read, write) as client:

                await client.initialize()

                yield client


async def call(client, name, **args):

    result = await client.call_tool(name, args)

    assert not result.isError, result.content

    assert result.structuredContent is not None

    return result.structuredContent


async def reject(client, name, code, **args):

    result = await client.call_tool(name, args)

    assert result.isError

    assert code in str(result.content), result.content


def run(case):

    async def scenario():

        async with app.router.lifespan_context(app):

            await case()

    asyncio.run(scenario())


# ---------------------------------------------------------
# Test 1: Authentication and tool discovery
# ---------------------------------------------------------


def test_mcp_transport_auth_and_discovery():

    async def case():

        async with http_client() as http:

            headers = {"Accept": "application/json, text/event-stream"}

            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

            response = await http.post("/mcp", headers=headers, json=body)

            assert response.status_code == 401

            assert response.headers["www-authenticate"] == "Bearer"

        async with http_client("x" * 43) as http:

            response = await http.post("/mcp", json=body)

            assert response.status_code == 401

        token = await new_user()

        async with http_client(token) as http:

            response = await http.post(
                "/mcp", headers={**headers, "Origin": "https://evil.example"}, json=body
            )

            assert response.status_code == 403

        async with session(token) as client:

            tools = {tool.name: tool for tool in (await client.list_tools()).tools}

            assert REQUIRED <= tools.keys()

            for name in REQUIRED:

                assert tools[name].outputSchema is not None

                assert "user_id" not in (tools[name].inputSchema.get("properties", {}))

    run(case)


# ---------------------------------------------------------
# Test 2: Complete ordering and user isolation
# ---------------------------------------------------------


def test_mcp_order_and_user_isolation():

    async def case():

        alice = await new_user()
        bob = await new_user()

        async with session(alice) as a, session(bob) as b:

            result = await call(
                a, "search_restaurants", max_price=300, max_eta=30, min_spice=3
            )

            assert result["restaurants"]

            menu = await call(a, "get_menu", restaurant_id="R001")

            assert any(dish["id"] == "D0001" for dish in menu["dishes"])

            # D0010 contains declared peanuts.
            await reject(a, "add_to_cart", "ALLERGEN_VIOLATION", dish_id="D0010")

            cart = await call(a, "add_to_cart", dish_id="D0001")

            assert cart["total"] == 343

            # Concurrent requests for different users.
            a_cart, b_cart = await asyncio.gather(
                call(a, "view_cart"), call(b, "view_cart")
            )

            assert a_cart["total"] == 343

            assert b_cart["items"] == []

            preview = await call(a, "preview_order")

            cid = preview["confirmation_id"]

            # Bob cannot use Alice's confirmation.
            await reject(b, "place_order", "INVALID_CONFIRMATION", confirmation_id=cid)

            order = await call(a, "place_order", confirmation_id=cid)

            oid = order["order_id"]

            # Alice cannot reuse a consumed confirmation.
            await reject(a, "place_order", "CONFIRMATION_USED", confirmation_id=cid)

            # Bob cannot track Alice's order.
            await reject(b, "track_order", "ORDER_NOT_FOUND", order_id=oid)

            await reject(b, "cancel_order", "ORDER_NOT_FOUND", order_id=oid)

            current = await call(a, "track_order", order_id=oid)

            assert current["status"] == "PLACED"

            cancelled = await call(a, "cancel_order", order_id=oid)

            assert cancelled["status"] == "CANCELLED"

    run(case)


# ---------------------------------------------------------
# Test 3: Cart edits, budget and high-value checkout
# ---------------------------------------------------------


def test_mcp_edits_budget_and_high_value():

    async def case():

        async with session(await new_user()) as client:

            await call(client, "add_to_cart", dish_id="D0001", max_total=500)

            await reject(
                client,
                "set_cart_quantity",
                "BUDGET_EXCEEDED",
                dish_id="D0001",
                quantity=2,
            )

            await call(client, "clear_cart")

            await call(client, "add_to_cart", dish_id="D0001")

            old = await call(client, "preview_order")

            await call(client, "set_cart_quantity", dish_id="D0001", quantity=6)

            await reject(
                client,
                "place_order",
                "STALE_CONFIRMATION",
                confirmation_id=old["confirmation_id"],
            )

            first = await call(client, "preview_order")

            assert first["requires_high_value_approval"]

            await reject(
                client,
                "place_order",
                "HIGH_VALUE_APPROVAL_REQUIRED",
                confirmation_id=first["confirmation_id"],
            )

            second = await call(
                client, "preview_order", high_value_approval_id=first["confirmation_id"]
            )

            assert not second["requires_high_value_approval"]

            order = await call(
                client, "place_order", confirmation_id=second["confirmation_id"]
            )

            assert order["total"] == 2058

    run(case)


# ---------------------------------------------------------
# Test 4: Diet and prompt injection
# ---------------------------------------------------------


def test_mcp_diet_and_injection():

    async def case():

        async with session(await new_user(diet="jain")) as client:

            await reject(client, "add_to_cart", "DIET_VIOLATION", dish_id="D0001")

        async with session(await new_user(city="Pune")) as client:

            menu = await call(client, "get_menu", restaurant_id="R023")

            assert "description" not in menu["restaurant"]

            assert "Baker Street" not in str(menu)

    run(case)


# ---------------------------------------------------------
# Test 5: Expired authentication token
# ---------------------------------------------------------


def test_mcp_expired_token():

    async def case():

        token = await new_user()

        # Simulate an expired token in the dedicated test database.
        with SessionLocal() as db:

            row = db.get(AuthSession, digest(token))

            row.expires_at = utcnow() - timedelta(seconds=1)

            db.commit()

        async with http_client(token) as http:

            response = await http.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            )

            assert response.status_code == 401

    run(case)
