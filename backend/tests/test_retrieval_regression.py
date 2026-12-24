import os

import pytest

from app.agent.schemas import Intent

from test_genie import (
    install_planner,
    turn,
)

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

# ============================================================
# Dessert search through actual MCP transport
# ============================================================


def test_dessert_category_mcp():

    async def case():

        token = await new_user(
            allergens=["tree_nut"],
        )

        async with session(token) as mcp:

            result = await call(
                mcp,
                "search_restaurants",
                query="dessert",
                max_price=150,
            )

            assert result["restaurants"]

            for restaurant in result["restaurants"]:

                assert restaurant["cuisine"] == "Desserts"

                for dish in restaurant["dishes"]:

                    assert dish["price"] <= 150

                    assert "tree_nut" not in dish["allergens"]

                    assert dish["veg_type"] == "veg"

    run(case)


# ============================================================
# Broad meal request despite imperfect planner output
# ============================================================


def test_generic_meal_with_explicit_constraints(
    monkeypatch,
):

    async def planner(ctx):

        # Deliberately simulate a planner that produces
        # unnecessary broad lexical search terms.

        return Intent(
            action="order",
            query="vegetarian dinner without dairy",
            cuisine="vegetarian",
            max_total=350,
        ), {
            "provider": "controlled",
        }

    install_planner(monkeypatch, planner)

    async def case():

        token = await new_user(
            allergens=["dairy"],
        )

        async with http_client(token) as http:

            result = await turn(
                http,
                "A vegetarian dinner without dairy under 350",
            )

            assert result["pending"]["kind"] == "place"

            cart = (await http.get("/api/cart")).json()

            assert cart["items"]

            assert cart["total"] <= 350

            assert all(
                "dairy" not in dish["allergens"] and dish["veg_type"] == "veg"
                for dish in cart["items"]
            )

            orders = (await http.get("/api/orders")).json()

            # Cart preview cannot place an order.
            assert not orders["orders"]

    run(case)
