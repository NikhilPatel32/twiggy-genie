"""Runs actual LangGraph orchestration with a controlled planner and catalogue.
No network, database, or LLM credentials required.
"""

import asyncio
from uuid import uuid4

from app.agent.graph import fresh_memory, run_graph
from app.agent.schemas import Intent, ChatInput


def dish(id, name, restaurant, *, veg_type="veg", eta=20, price=100):
    return dict(
        id=id,
        name=name,
        restaurant_id=restaurant,
        veg_type=veg_type,
        jain_friendly=False,
        allergens=[],
        compatible=True,
        violations=[],
        eta_minutes=eta,
        rating=4.5,
        spice_level=3,
        price=price,
    )


DOSAS = [
    dish("D0001", "Mysore Masala Dosa (Special)", "R001", eta=10),
    dish("D0002", "Mysore Masala Dosa (Regular)", "R001", eta=11),
    dish("D0003", "Mysore Masala Dosa (Regular)", "R001", eta=12),
]
OTHER = [
    dish("D0004", "Paneer Tikka", "R002", eta=13),
    dish("D0005", "Veg Fried Rice", "R002", eta=14),
    dish("D0006", "Chicken Biryani", "R002", veg_type="nonveg", eta=15),
    dish("D0007", "Chicken Tikka", "R002", veg_type="nonveg", eta=16),
    dish("D0008", "Fish Fry", "R002", veg_type="nonveg", eta=17),
]


class FakeCommerce:
    def __init__(self, diet="nonveg", version=1):
        self.profile = dict(
            diet=diet, version=version, city="Mumbai", allergens=[], budget=500
        )
        self.cart_context = dict(
            items=[],
            cart_version=1,
            restaurant_id=None,
            total=0,
            max_total=None,
            valid=True,
            eta_minutes=None,
        )
        self.trace = []
        self.arguments = []

    async def call(self, name, **args):
        self.trace.append({"name": name, "ok": True})
        self.arguments.append((name, args))
        if name == "view_cart":
            return self.cart_context
        if name == "search_restaurants":
            rows = []
            for rid, dishes in [("R001", DOSAS), ("R002", OTHER)]:
                matches = [
                    d
                    for d in dishes
                    if (not args.get("veg_type") or d["veg_type"] == args["veg_type"])
                    and (
                        not args.get("query")
                        or args["query"].lower() in d["name"].lower()
                    )
                    and (args.get("diet") != "veg" or d["veg_type"] == "veg")
                ]
                if matches:
                    rows.append(dict(id=rid, name=rid, dishes=matches))
            return {"restaurants": rows}
        raise AssertionError(f"Unexpected mutation/tool: {name}")


def turn(m, client, message, plan=None, *, ref=None, check=None):
    async def planner(ctx):
        assert plan is not None, "Unexpected LLM call"
        if check:
            check(ctx)
        return plan, {"provider": "controlled"}

    return asyncio.run(
        run_graph(
            m,
            ChatInput(request_id=uuid4(), message=message, approval_ref=ref),
            client,
            planner=planner,
        )
    )


def test_greeting_has_no_tools_or_llm():
    m, result = turn(fresh_memory(), FakeCommerce(), "hello")
    assert result["tool_trace"] == []
    assert result["model"] is None
    assert "Hello" in result["reply"]


def test_open_ended_chat_has_no_tools():
    _, result = turn(
        fresh_memory(),
        FakeCommerce(),
        "Why is food so comforting?",
        Intent(action="chat", reply="Food can bring back memories."),
    )
    assert result["tool_trace"] == []
    assert result["reply"] == "Food can bring back memories."


def test_profile_change_question_cannot_fake_profile_update():
    client = FakeCommerce()
    _, result = turn(fresh_memory(), client, "I want to change my diet preference")
    assert "Preferences" in result["reply"]
    assert "non-vegetarian" in result["reply"]
    assert not result["tool_trace"]


def test_profile_version_change_drops_old_diet_and_planner_history():
    m = fresh_memory()
    m.update(
        profile_version=1,
        constraints={"diets": ["veg"]},
        context_history=[{"role": "assistant", "text": "You are vegetarian"}],
        suggestions=DOSAS,
        task_phase="results",
    )
    client = FakeCommerce(diet="nonveg", version=2)

    def check(ctx):
        assert ctx["profile"]["diet"] == "nonveg"
        assert ctx["history"] == []
        assert "diets" not in ctx["constraints"]

    _, result = turn(
        m,
        client,
        "Non veg",
        Intent(action="search", query="Mysore Masala Dosa", diet="veg"),
        check=check,
    )
    assert result["suggestions"]
    assert all(d["veg_type"] == "nonveg" for d in result["suggestions"])
    assert client.arguments[-1][1]["veg_type"] == "nonveg"


def test_saved_veg_profile_still_blocks_meat():
    _, result = turn(
        fresh_memory(),
        FakeCommerce(diet="veg"),
        "Non veg",
        Intent(action="search", diet="nonveg"),
    )
    assert not result["suggestions"]
    assert "saved diet" in result["reply"]
    assert not any(t["name"] == "search_restaurants" for t in result["tool_trace"])


def test_recommendations_are_diverse():
    _, result = turn(
        fresh_memory(),
        FakeCommerce(),
        "Find something under 500",
        Intent(action="search", max_total=500),
    )
    assert [d["id"] for d in result["suggestions"]] == ["D0001", "D0004", "D0005"]


def test_independent_search_resets_old_context_but_keeps_allergen_exclusion():
    m, _ = turn(
        fresh_memory(),
        FakeCommerce(),
        "Recommend veg under 150, no peanuts",
        Intent(action="search", diet="veg", max_total=150),
    )
    client = FakeCommerce()

    def check(ctx):
        assert ctx["history"] == []
        assert ctx["constraints"] == {"exclude_allergens": ["peanut"]}

    _, result = turn(
        m,
        client,
        "Recommend chicken biryani",
        Intent(action="search", query="Chicken Biryani"),
        check=check,
    )
    assert result["suggestions"][0]["veg_type"] == "nonveg"


def test_follow_up_preserves_constraints():
    m, _ = turn(
        fresh_memory(),
        FakeCommerce(),
        "Under 150, no peanuts",
        Intent(action="clarify", question="Which dish?"),
    )
    client = FakeCommerce()

    def check(ctx):
        assert ctx["constraints"]["max_total"] == 150
        assert ctx["constraints"]["exclude_allergens"] == ["peanut"]

    turn(
        m, client, "rice", Intent(action="search", query="Veg Fried Rice"), check=check
    )
    assert client.arguments[-1][1]["max_price"] == 150


def test_profile_change_cannot_replay_old_confirmation():
    m = fresh_memory()
    ref = uuid4()
    m.update(
        profile_version=1,
        pending={
            "kind": "place",
            "ref": str(ref),
            "preview": {"confirmation_id": "old"},
        },
    )
    _, result = turn(m, FakeCommerce(version=2), "yes", ref=ref)
    assert result["order"] is None
    assert result["pending"] is None
    assert result["tool_trace"] == []


def test_generic_meat_request_recovers_from_wrong_clarification():
    _, result = turn(
        fresh_memory(),
        FakeCommerce(),
        "Non veg",
        Intent(action="clarify", question="Are you vegetarian?"),
    )
    assert result["suggestions"]
    assert all(d["veg_type"] == "nonveg" for d in result["suggestions"])


def test_negated_meat_request_is_not_forced_to_meat():
    from app.agent.context import requested_food_type

    assert requested_food_type("I don't want non veg") is None
    assert requested_food_type("I am nonveg but want a veg meal") is None
    assert requested_food_type("Recommend non-veg food") == "nonveg"


def test_new_search_keeps_allergy_exclusions():
    m, _ = turn(
        fresh_memory(),
        FakeCommerce(),
        "Recommend veg under 150, no peanuts",
        Intent(action="search", diet="veg", max_total=150),
    )
    m, result = turn(m, FakeCommerce(), "new search")
    assert m["constraints"] == {"exclude_allergens": ["peanut"]}
    assert not m["suggestions"]
    assert not result["tool_trace"]


def test_explicit_vegetarian_request_beats_incorrect_planner():
    _, result = turn(
        fresh_memory(),
        FakeCommerce(),
        "Recommend vegetarian food",
        Intent(action="search", veg_type="nonveg"),
    )
    assert result["suggestions"]
    assert all(d["veg_type"] == "veg" for d in result["suggestions"])


def test_negated_nonveg_request_beats_incorrect_planner():
    _, result = turn(
        fresh_memory(),
        FakeCommerce(),
        "I don't want non veg",
        Intent(action="search", veg_type="nonveg"),
    )
    assert result["suggestions"]
    assert all(d["veg_type"] == "veg" for d in result["suggestions"])


def test_multiple_explicit_allergens_and_eta():
    from app.agent.constraints import merge_text_constraints

    m = fresh_memory()
    merge_text_constraints(
        m, "No peanuts, dairy or egg; arrives in 30 minutes; under 350"
    )
    assert m["constraints"] == {
        "max_total": 350,
        "max_eta": 30,
        "exclude_allergens": ["dairy", "egg", "peanut"],
    }


def test_existing_cart_does_not_constrain_independent_browsing():
    client = FakeCommerce()
    client.cart_context.update(
        restaurant_id="R001",
        items=[{"dish_id": "D0001", "name": "Dosa", "quantity": 1}],
        total=100,
        max_total=100,
    )
    m = fresh_memory()
    m.update(
        profile_version=1,
        had_cart=True,
        task_phase="cart",
        constraints={"diets": ["veg"], "max_total": 100, "min_spice": 4},
        cart_constraints={"diets": ["veg"], "max_total": 100, "min_spice": 4},
    )
    m, result = turn(
        m,
        client,
        "I want spicy chicken dish",
        Intent(action="clarify", question="You are vegetarian", diet="veg"),
    )
    assert result["suggestions"]
    assert all(d["restaurant_id"] == "R002" for d in result["suggestions"])
    args = client.arguments[-1][1]
    assert args["restaurant_id"] is None and args["max_price"] is None
    assert m["cart_constraints"]["max_total"] == 100
    assert m["cart_constraints"]["diets"] == ["veg"]
    assert client.cart_context["restaurant_id"] == "R001"
    assert "clear it first" in result["reply"]


def test_jain_to_nonveg_profile_change_with_existing_cart():
    client = FakeCommerce(diet="nonveg", version=2)
    client.cart_context.update(
        restaurant_id="R001",
        items=[{"dish_id": "D0001", "name": "Dosa", "quantity": 1}],
        total=100,
        max_total=100,
    )
    m = fresh_memory()
    del m["cart_constraints"]
    m.update(
        profile_version=1,
        had_cart=True,
        task_phase="cart",
        constraints={"diets": ["jain"], "max_total": 100},
        context_history=[{"role": "assistant", "text": "Your diet is Jain"}],
    )

    def check(ctx):
        assert ctx["profile"]["diet"] == "nonveg"
        assert ctx["history"] == []
        assert "diets" not in ctx["constraints"]
        assert "cart_constraints" not in ctx

    m, result = turn(
        m,
        client,
        "I want chicken related sabji",
        Intent(action="clarify", question="You are Jain", diet="jain"),
        check=check,
    )
    assert result["suggestions"]
    assert all(d["veg_type"] == "nonveg" for d in result["suggestions"])
    assert m["cart_constraints"]["diets"] == ["jain"]


def test_new_search_with_cart_keeps_cart_guardrails():
    client = FakeCommerce()
    client.cart_context.update(
        restaurant_id="R001",
        items=[{"dish_id": "D0001", "name": "Dosa", "quantity": 1}],
        total=100,
        max_total=100,
    )
    m = fresh_memory()
    m.update(
        profile_version=1,
        had_cart=True,
        constraints={"max_total": 100, "exclude_allergens": ["peanut"]},
        cart_constraints={"max_total": 100, "exclude_allergens": ["peanut"]},
    )
    m, result = turn(m, client, "new search")
    assert m["constraints"] == {"exclude_allergens": ["peanut"]}
    assert m["cart_constraints"]["max_total"] == 100
    assert not result["tool_trace"]


def test_browsing_does_not_relax_backend_cart_cap():
    client = FakeCommerce()
    client.cart_context.update(
        restaurant_id="R001",
        items=[
            {
                "dish_id": "D0001",
                "name": "Dosa",
                "quantity": 1,
                "veg_type": "veg",
                "jain_friendly": False,
                "allergens": [],
                "line_total": 100,
                "unit_price": 100,
            }
        ],
        total=100,
        max_total=100,
    )
    m = fresh_memory()
    m.update(
        profile_version=1,
        had_cart=True,
        task_phase="cart",
        constraints={"max_total": 100},
        cart_constraints={"max_total": 100},
    )
    m, _ = turn(
        m,
        client,
        "Recommend chicken biryani",
        Intent(action="search", query="Chicken Biryani"),
    )
    _, result = turn(m, client, "make it two", Intent(action="quantity", quantity=2))
    assert "spending limit" in result["reply"]
    assert not any(t["name"] == "set_cart_quantity" for t in result["tool_trace"])
