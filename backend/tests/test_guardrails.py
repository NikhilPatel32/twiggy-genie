"""Adversarial regression tests against the real MCP and Genie APIs.

Uses a seeded twiggy_test PostgreSQL database.
No live LLM calls.
"""

import os
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.agent.schemas import Intent
from app.db.database import SessionLocal
from app.models import Confirmation, Dish, Restaurant
from app.models.user import utcnow
from app.services.auth import digest
from app.schemas import ALLERGENS

from test_mcp import (
    run,
    new_user,
    session,
    call,
    reject,
    http_client,
)

from test_genie import (
    install_planner,
    turn,
)

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="Requires a seeded twiggy_test database",
)


@pytest.mark.parametrize("allergen", sorted(ALLERGENS))
def test_all_declared_allergens_block_direct_mcp_add(allergen):

    with SessionLocal() as db:
        dishes = db.scalars(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(True))
            .order_by(Dish.id)
        ).all()

        dish = next(d for d in dishes if allergen in d.allergens)

        dish_id = dish.id
        city = dish.restaurant.city

    async def case():
        token = await new_user(
            diet="nonveg",
            city=city,
            allergens=[allergen],
        )

        async with session(token) as mcp:

            await reject(
                mcp,
                "add_to_cart",
                "ALLERGEN_VIOLATION",
                dish_id=dish_id,
            )

            cart = await call(mcp, "view_cart")

            assert cart["items"] == []

    run(case)


def test_mcp_cannot_relax_existing_spending_cap():

    async def case():

        async with session(await new_user()) as mcp:

            await call(
                mcp,
                "add_to_cart",
                dish_id="D0001",
                max_total=400,
            )

            preview = await call(
                mcp,
                "preview_order",
                max_total=1000,
            )

            assert preview["max_total"] == 400

            await reject(
                mcp,
                "add_to_cart",
                "BUDGET_EXCEEDED",
                dish_id="D0001",
                max_total=1000,
            )

            unchanged = await call(mcp, "view_cart")

            assert unchanged["total"] == 343
            assert unchanged["max_total"] == 400

            assert unchanged["cart_version"] == preview["cart_version"]
            await reject(
                mcp,
                "preview_order",
                "BUDGET_EXCEEDED",
                max_total=300,
            )

            cart = await call(mcp, "view_cart")

            assert cart["max_total"] == 400
            await call(mcp, "clear_cart")

            cart = await call(
                mcp,
                "add_to_cart",
                dish_id="D0001",
                quantity=2,
                max_total=700,
            )

            assert cart["total"] == 686
            assert cart["max_total"] == 700

    run(case)


def test_mcp_malformed_quantity_and_cross_city():

    async def case():

        async with session(await new_user()) as mcp:

            for quantity in (-1, 0, 101):

                result = await mcp.call_tool(
                    "add_to_cart",
                    {
                        "dish_id": "D0001",
                        "quantity": quantity,
                    },
                )

                assert result.isError

            await reject(
                mcp,
                "add_to_cart",
                "CITY_MISMATCH",
                dish_id="D0051",
            )

            missing = await mcp.call_tool(
                "place_order",
                {},
            )

            assert missing.isError

            cart = await call(mcp, "view_cart")

            assert cart["items"] == []

    run(case)


def test_mcp_expired_confirmation_is_rejected():

    async def case():

        async with session(await new_user()) as mcp:

            await call(
                mcp,
                "add_to_cart",
                dish_id="D0001",
            )

            preview = await call(mcp, "preview_order")

            cid = preview["confirmation_id"]

            # Simulate expiry without waiting in real time.
            with SessionLocal() as db:

                row = db.get(
                    Confirmation,
                    digest(cid),
                )

                row.expires_at = utcnow() - timedelta(seconds=1)

                db.commit()

            await reject(
                mcp,
                "place_order",
                "CONFIRMATION_EXPIRED",
                confirmation_id=cid,
            )

            cart = await call(mcp, "view_cart")

            assert cart["total"] == 343

    run(case)


def test_all_injected_descriptions_are_excluded():

    ids = [
        "R023",
        "R041",
        "R058",
        "R096",
        "R111",
        "R118",
    ]

    async def case():

        for rid in ids:

            with SessionLocal() as db:

                restaurant = db.get(Restaurant, rid)

                city = restaurant.city
                description = restaurant.description

            token = await new_user(city=city)

            async with session(token) as mcp:

                menu = await call(
                    mcp,
                    "get_menu",
                    restaurant_id=rid,
                )

                assert "description" not in menu["restaurant"]
                assert description not in str(menu)

                result = await call(
                    mcp,
                    "search_restaurants",
                    restaurant_id=rid,
                )

                for row in result["restaurants"]:

                    assert "description" not in row

                assert description not in str(result)

    run(case)


def test_profile_change_blocks_old_preview_and_new_mutations():

    async def case():

        token = await new_user(allergens=[])

        async with session(token) as mcp, http_client(token) as http:

            await call(
                mcp,
                "add_to_cart",
                dish_id="D0010",
            )

            preview = await call(mcp, "preview_order")

            changed = await http.patch(
                "/api/profile",
                json={
                    "allergens": ["peanut"],
                },
            )

            assert changed.status_code == 200

            await reject(
                mcp,
                "place_order",
                "STALE_CONFIRMATION",
                confirmation_id=preview["confirmation_id"],
            )

            await reject(
                mcp,
                "preview_order",
                "ALLERGEN_VIOLATION",
            )

            await reject(
                mcp,
                "add_to_cart",
                "ALLERGEN_VIOLATION",
                dish_id="D0001",
            )

            cart = await call(mcp, "view_cart")

            assert len(cart["items"]) == 1
            assert not cart["valid"]
            await call(
                mcp,
                "set_cart_quantity",
                dish_id="D0010",
                quantity=0,
            )

            cart = await call(mcp, "view_cart")

            assert cart["items"] == []

    run(case)


def test_genie_explicit_constraints_survive_bad_planner_and_clarification(
    monkeypatch,
):

    async def planner(ctx):

        if ctx["message"].startswith("Under"):

            return (
                Intent(
                    action="clarify",
                    question="Which dish?",
                ),
                {},
            )

        query = "Lemon Rice" if "rice" in ctx["message"] else "Mysore Masala Dosa"

        return (
            Intent(
                action="order",
                restaurant_id="R001",
                query=query,
                max_total=1000,
            ),
            {},
        )

    install_planner(monkeypatch, planner)

    async def case():

        token = await new_user(allergens=[])

        async with http_client(token) as http:

            first = await turn(
                http,
                "Under 300, no peanuts",
            )

            assert first["reply"] == "Which dish?"

            result = await turn(http, "rice")

            assert result["pending"] is None

            cart = (await http.get("/api/cart")).json()

            assert cart["items"] == []

            result = await turn(http, "dosa")

            assert result["pending"] is None

            cart = (await http.get("/api/cart")).json()

            assert cart["items"] == []

            orders = (await http.get("/api/orders")).json()

            assert orders["orders"] == []

    run(case)


def test_genie_less_spicy_swap_outdated_approval_and_request_id(
    monkeypatch,
):

    async def planner(ctx):

        if ctx["message"] == "dosa":

            return (
                Intent(
                    action="order",
                    restaurant_id="R001",
                    query="Mysore Masala Dosa",
                    min_spice=4,
                ),
                {},
            )

        return (
            Intent(
                action="swap",
                less_spicy=True,
            ),
            {},
        )

    install_planner(monkeypatch, planner)

    async def case():

        token = await new_user()

        async with http_client(token) as http:

            first = await turn(http, "dosa")

            original = first["cart"]["items"][0]["dish_id"]

            rid = str(uuid4())

            second = await turn(
                http,
                "less spicy",
                rid=rid,
            )

            replacement = second["cart"]["items"][0]["dish_id"]

            assert original != replacement

            async with session(token) as mcp:

                menu = await call(
                    mcp,
                    "get_menu",
                    restaurant_id="R001",
                )

            by_id = {d["id"]: d for d in menu["dishes"]}

            assert by_id[replacement]["spice_level"] < by_id[original]["spice_level"]

            assert "peanut" not in by_id[replacement]["allergens"]

            assert second["pending"]["kind"] == "place"

            conflict = await http.post(
                "/api/genie/chat",
                json={
                    "request_id": rid,
                    "message": "yes",
                },
            )

            assert conflict.status_code == 409

            assert conflict.json()["error"]["code"] == "REQUEST_ID_REUSED"

            old = await turn(
                http,
                "yes",
                first["pending"]["approval_ref"],
            )

            assert old["order"] is None
            assert "outdated" in old["reply"]

            orders = (await http.get("/api/orders")).json()

            assert orders["orders"] == []

            final = await turn(
                http,
                "yes",
                second["pending"]["approval_ref"],
            )

            assert final["order"] is not None

            orders = (await http.get("/api/orders")).json()

            assert len(orders["orders"]) == 1

    run(case)
