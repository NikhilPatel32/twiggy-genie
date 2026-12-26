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


def test_explicit_meat_search_with_nonveg_profile():
    async def case():
        token = await new_user(diet="nonveg", allergens=[])
        async with session(token) as mcp:
            result = await call(mcp, "search_restaurants", veg_type="nonveg")
            assert result["restaurants"]
            assert all(d["veg_type"] == "nonveg" for r in result["restaurants"] for d in r["dishes"])
        async with session(await new_user(diet="veg")) as mcp:
            result = await call(mcp, "search_restaurants", veg_type="nonveg")
            assert result["restaurants"] == []
    run(case)


def test_existing_user_profile_change_and_chat_no_tools(monkeypatch):
    async def planner(ctx):
        if ctx["message"] == "Recommend veg food":
            return Intent(action="search", diet="veg"), {"provider": "controlled"}
        assert ctx["profile"]["diet"] == "nonveg"
        assert not ctx["history"], ctx["history"]
        assert "diets" not in ctx["constraints"]
        return Intent(action="search", query="Mysore Masala Dosa", diet="veg"), {"provider": "controlled"}

    install_planner(monkeypatch, planner)

    async def case():
        async with http_client(await new_user(diet="veg", allergens=[])) as http:
            before = await turn(http, "Recommend veg food")
            assert before["suggestions"]
            assert all(d["veg_type"] == "veg" for d in before["suggestions"])

            changed = await http.patch("/api/profile", json={"diet": "nonveg"})
            assert changed.status_code == 200
            assert changed.json()["diet"] == "nonveg"

            # State must not show old suggestions even before the next turn.
            assert (await http.get("/api/genie/state")).json()["suggestions"] == []
            greeting = await turn(http, "hello")
            assert greeting["tool_trace"] == []
            assert greeting["model"] is None

            after = await turn(http, "Non veg")
            assert after["suggestions"]
            assert all(d["veg_type"] == "nonveg" for d in after["suggestions"])
            assert not (await http.get("/api/orders")).json()["orders"]

    run(case)


def test_browse_sweets_and_reverse_diet_change_with_live_cart(monkeypatch):
    async def planner(ctx):
        if ctx["message"].startswith("Order dosa"):
            return Intent(action="order", query="Mysore Masala Dosa",
                          restaurant_id="R001", diet="veg", max_total=350,
                          min_spice=4), {}
        # Simulate an incorrect planner copying the active cart into a search.
        return Intent(action="clarify", question="You are Jain",
                      query="Mysore Masala Dosa", restaurant_id="R001",
                      diet="jain", min_spice=4, max_total=350), {}

    install_planner(monkeypatch, planner)

    async def case():
        async with http_client(await new_user(diet="nonveg", allergens=[])) as http:
            first = await turn(http, "Order dosa under 350")
            assert first["pending"]
            cart_before = (await http.get("/api/cart")).json()
            sweets = await turn(http, "I want some sweets")
            assert sweets["suggestions"]
            assert all(d["restaurant_id"] != cart_before["restaurant_id"] for d in sweets["suggestions"])
            assert (await http.get("/api/cart")).json()["items"] == cart_before["items"]
            # The old preview must not be usable after a new search.
            assert sweets["pending"] is None

            for diet in ("jain", "nonveg"):
                updated = await http.patch("/api/profile", json={"diet": diet})
                assert updated.status_code == 200
                assert (await http.get("/api/profile")).json()["diet"] == diet
                result = await turn(http, "I want spicy chicken dish")
                if diet == "jain":
                    assert not result["suggestions"]
                    assert "saved diet" in result["reply"]
                else:
                    assert result["suggestions"]
                    assert all(d["veg_type"] == "nonveg" and d["spice_level"] >= 3 for d in result["suggestions"])
            cart_after = (await http.get("/api/cart")).json()
            assert cart_after["items"] == cart_before["items"]
            assert cart_after["max_total"] == cart_before["max_total"]
            assert not (await http.get("/api/orders")).json()["orders"]

    run(case)


def test_grounded_semantic_search_through_mcp():
    async def case():
        async with session(await new_user(diet="veg", allergens=["peanut"])) as mcp:
            from app.services.search_terms import matches_grounded_dish
            names = ["Masala Dosa", "Mysore Masala Dosa", "Idli Sambar"]
            result = await call(mcp, "search_restaurants", dish_names=names, max_price=500)
            assert result["restaurants"]
            for r in result["restaurants"]:
                for d in r["dishes"]:
                    assert matches_grounded_dish(names, d["name"])
                    assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
                    assert d["price"] <= 500
            empty = await call(mcp, "search_restaurants", dish_names=["Invented Dish"])
            assert not empty["restaurants"]
    run(case)


def test_mcp_search_no_match_explains_allergen_without_leaking_dishes():
    async def case():
        async with session(await new_user(diet="nonveg", city="Chennai", allergens=["shellfish"])) as mcp:
            result = await call(mcp, "search_restaurants", query="Prawn Curry")
            assert not result["restaurants"]
            assert "ALLERGEN_VIOLATION" in result["no_match"]["reason_codes"]
            assert "shellfish" in result["no_match"]["blocked_allergens"]
    run(case)


def test_broad_discovery_and_soy_conflict_through_real_mcp(monkeypatch):
    """Reproduce the reported clarification loop against the seeded DB."""
    async def planner(ctx):
        # Intentionally pessimistic planner, as observed in the live chats.
        return Intent(action="clarify", question="Which dish?"), {"provider": "controlled"}

    install_planner(monkeypatch, planner)

    async def case():
        async with http_client(await new_user(diet="nonveg", allergens=["soy"])) as http:
            for message in (
                "suggest from available dishes",
                "suggest that to me",
                "can you suggest me some vegtarian dishes",
                "can I get some soy stuff",
                "any dish available suggest that",
                "suggest soy-free dishes",
            ):
                result = await turn(http, message)
                assert result["pending"] is None and result["order"] is None
                assert all(t["ok"] and t["name"] in {"view_cart", "search_restaurants"}
                           for t in result["tool_trace"])
                assert any(t["name"] == "search_restaurants" for t in result["tool_trace"])
                if message == "can I get some soy stuff":
                    assert result["refusal"]["blocked_allergens"] == ["soy"]
                    assert not result["suggestions"]
                    options = result["alternative_options"]
                else:
                    assert result["refusal"] is None
                    options = result["suggestions"]
                assert options, message
                assert all("soy" not in d["allergens"] and d["compatible"] for d in options)
                if "vegtarian" in message:
                    assert all(d["veg_type"] == "veg" for d in options)
            assert not (await http.get("/api/cart")).json()["items"]
            assert not (await http.get("/api/orders")).json()["orders"]

    run(case)
