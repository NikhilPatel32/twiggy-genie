import os

from uuid import uuid4
from contextlib import asynccontextmanager

import httpx
import pytest

from app.main import app

from app.agent import store

from app.agent.client import open_commerce

from app.agent.schemas import Intent

from test_mcp import (
    run,
    new_user,
    http_client,
    session,
    call,
)

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="Requires seeded twiggy_test",
)


def install_planner(monkeypatch, planner):

    @asynccontextmanager
    async def local(token, emit):

        async with open_commerce(
            token,
            emit,
            transport=httpx.ASGITransport(app=app),
        ) as c:

            yield c

    monkeypatch.setattr(store, "open_commerce", local)

    monkeypatch.setattr(store, "plan_intent", planner)


async def turn(http, message, ref=None, rid=None):

    r = await http.post(
        "/api/genie/chat",
        json={
            "request_id": rid or str(uuid4()),
            "message": message,
            "approval_ref": ref,
        },
    )

    assert r.status_code == 200, r.text

    return r.json()


def test_genie_high_value_and_replay(monkeypatch):

    calls = []

    async def planner(ctx):

        calls.append(ctx["message"])

        return (
            Intent(action="preview"),
            {"provider": "fake"},
        )

    install_planner(monkeypatch, planner)

    async def case():

        token = await new_user()

        async with session(token) as mcp:

            await call(
                mcp,
                "add_to_cart",
                dish_id="D0001",
                quantity=6,
            )

        async with http_client(token) as http:

            p = await turn(http, "preview")

            assert p["pending"]["kind"] == "high"

            assert "confirmation_id" not in p["pending"]["preview"]

            # First approval must not create an order.
            p = await turn(
                http,
                "yes",
                p["pending"]["approval_ref"],
            )

            assert p["pending"]["kind"] == "place"

            assert p["order"] is None

            # Second approval creates the order.
            ref = p["pending"]["approval_ref"]

            rid = str(uuid4())

            o = await turn(http, "yes", ref, rid)

            assert o["order"]["total"] == 2058

            # Retried request returns same result.
            assert await turn(http, "yes", ref, rid) == o

            # Repeated confirmation cannot place again.
            assert (await turn(http, "yes"))["order"] is None

            # Confirmation must not invoke the LLM.
            assert calls == ["preview"]

        # Another user's conversation is independent.
        async with http_client(await new_user()) as other:

            assert (await other.get("/api/genie/state")).json()["history"] == []

    run(case)


def test_genie_allergen_edit_and_stale(monkeypatch):

    async def planner(ctx):

        plans = {
            "peanut": Intent(
                action="order",
                restaurant_id="R001",
                query="Lemon Rice",
            ),
            "dosa": Intent(
                action="order",
                restaurant_id="R001",
                query="Mysore Masala Dosa",
            ),
            "two": Intent(
                action="quantity",
                quantity=2,
            ),
            "ambiguous": Intent(
                action="clarify",
                question="Which cuisine?",
            ),
        }

        return (
            plans[ctx["message"]],
            {"provider": "fake"},
        )

    install_planner(monkeypatch, planner)

    async def case():

        token = await new_user()

        async with http_client(token) as http:

            # Allergy restriction.
            assert not (await turn(http, "peanut"))["cart"]["items"]

            # Clarification.
            assert (await turn(http, "ambiguous"))["reply"] == "Which cuisine?"

            # Compatible dish.
            p = await turn(http, "dosa")

            assert p["pending"]["kind"] == "place"

            assert p["cart"]["items"][0]["quantity"] == 1

            # Multi-turn edit.
            p = await turn(http, "two")

            assert p["cart"]["items"][0]["quantity"] == 2

            # External MCP client modifies the live cart.
            async with session(token) as mcp:

                await call(
                    mcp,
                    "set_cart_quantity",
                    dish_id=p["cart"]["items"][0]["dish_id"],
                    quantity=3,
                )

            # Old approval cannot confirm modified cart.
            o = await turn(http, "yes")

            assert o["order"] is None

            assert "STALE_CONFIRMATION" in o["reply"]

    run(case)
