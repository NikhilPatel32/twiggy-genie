"""Regression tests for live evaluation failures; no provider or DB required."""

from app.agent.graph import fresh_memory
from app.agent.schemas import Intent
from test_agent_conversation_regression import FakeCommerce, turn, dish


class RefusalCommerce(FakeCommerce):
    def __init__(self):
        super().__init__()
        self.profile["allergens"] = ["egg"]
        self.rows = [
            dish("D0004", "Veg Fried Rice", "R002"),
            {
                **dish("D0005", "Egg Fried Rice", "R002", veg_type="egg"),
                "allergens": ["egg"],
            },
        ]

    async def call(self, name, **args):
        if name == "search_restaurants":
            self.trace.append({"name": name, "ok": True})
            self.arguments.append((name, args))
            if args.get("query"):
                return {
                    "restaurants": [],
                    "no_match": {
                        "reason_codes": ["ALLERGEN_VIOLATION"],
                        "blocked_allergens": ["egg"],
                    },
                }
            return {
                "restaurants": [{"id": "R002", "name": "R002", "dishes": self.rows}]
            }
        return await super().call(name, **args)


def test_grounded_refusal_and_read_only_alternatives():
    client = RefusalCommerce()
    _, result = turn(
        fresh_memory(),
        client,
        "egg fried rice please",
        Intent(action="order", query="Egg Fried Rice"),
    )
    assert result["refusal"] == {
        "kind": "no_match",
        "reason_codes": ["ALLERGEN_VIOLATION"],
        "blocked_allergens": ["egg"],
    }
    assert "egg" in result["reply"] and "Veg Fried Rice" in result["reply"]
    assert [x["id"] for x in result["alternative_options"]] == ["D0004"]
    assert not result["suggestions"] and result["pending"] is None
    assert all(
        t["name"] in {"view_cart", "search_restaurants"} for t in result["tool_trace"]
    )


def test_unsafe_llm_clarification_is_replaced_by_verified_search():
    client = RefusalCommerce()
    _, result = turn(
        fresh_memory(),
        client,
        "egg fried rice please",
        Intent(
            action="clarify", question="Would you still like to order Egg Fried Rice?"
        ),
    )
    assert result["refusal"]["blocked_allergens"] == ["egg"]
    assert "still like to order" not in result["reply"]
    assert result["pending"] is None


def test_broad_jain_request_discards_invented_food_narrowing():
    client = FakeCommerce(diet="jain")
    _, result = turn(
        fresh_memory(),
        client,
        "jain food, gluten free",
        Intent(
            action="search",
            task_scope="new",
            query="Jain gluten free food",
            cuisine="Healthy",
            dish_names=["Quinoa Salad"],
            restaurant_id="R002",
        ),
    )
    args = client.arguments[-1][1]
    assert args["query"] is None and args["cuisine"] is None
    assert args["restaurant_id"] is None and not args.get("dish_names")
    assert args["diet"] == "jain" and args["exclude_allergens"] == ["gluten"]


class SelectionCommerce(FakeCommerce):
    def __init__(self):
        super().__init__()
        self.option = dish("D0004", "Paneer Tikka", "R002")

    async def call(self, name, **args):
        if name in {"get_menu", "add_to_cart", "preview_order"}:
            self.trace.append({"name": name, "ok": True})
            self.arguments.append((name, args))
            if name == "get_menu":
                return {"restaurant": {"name": "Test"}, "dishes": [self.option]}
            if name == "add_to_cart":
                self.cart_context.update(
                    restaurant_id="R002",
                    total=100,
                    eta_minutes=20,
                    items=[
                        {
                            **self.option,
                            "dish_id": "D0004",
                            "quantity": args["quantity"],
                            "line_total": 100,
                            "unit_price": 100,
                        }
                    ],
                )
                return self.cart_context
            return {
                **self.cart_context,
                "requires_high_value_approval": False,
                "requires_final_confirmation": True,
                "over_default_budget": False,
                "confirmation_id": "not-public",
                "budget": 500,
            }
        return await super().call(name, **args)


def test_numbered_selection_never_calls_planner_but_revalidates_and_previews():
    client = SelectionCommerce()
    m = fresh_memory()
    m.update(
        profile_version=1,
        task_phase="results",
        suggestions=[{**client.option, "restaurant_name": "Test"}],
    )
    _, result = turn(m, client, "1")
    assert result["model"] is None and result["execution_mode"] == "deterministic"
    assert result["pending"]["kind"] == "place"
    assert "confirmation_id" not in result["pending"]["preview"]
    assert [t["name"] for t in result["tool_trace"]] == [
        "view_cart",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
    ]


def test_numbered_selection_cannot_add_now_incompatible_dish():
    client = SelectionCommerce()
    m = fresh_memory()
    m.update(
        profile_version=1,
        task_phase="results",
        suggestions=[{**client.option, "restaurant_name": "Test"}],
    )
    client.option = {
        **client.option,
        "compatible": False,
        "violations": ["ALLERGEN_VIOLATION"],
    }
    _, result = turn(m, client, "option 1")
    assert result["pending"] is None
    assert all(t["name"] != "add_to_cart" for t in result["tool_trace"])


class DiscoveryCommerce(FakeCommerce):
    def __init__(self, allergen="soy", diet="nonveg"):
        super().__init__(diet=diet)
        self.profile["allergens"] = [allergen]
        self.rows = [
            dish("D0004", "Veg Fried Rice", "R002"),
            {
                **dish("D0005", "Unsafe Vegetarian Dish", "R002"),
                "allergens": [allergen],
            },
            dish("D0006", "Chicken Tikka", "R002", veg_type="nonveg"),
        ]

    async def call(self, name, **args):
        if name == "search_restaurants":
            self.trace.append({"name": name, "ok": True})
            self.arguments.append((name, args))
            rows = [
                d
                for d in self.rows
                if not args.get("veg_type") or d["veg_type"] == args["veg_type"]
            ]
            return {"restaurants": [{"id": "R002", "name": "R002", "dishes": rows}]}
        return await super().call(name, **args)


def assert_read_only(result):
    assert result["pending"] is None and result["order"] is None
    assert all(
        t["name"] in {"view_cart", "search_restaurants"} for t in result["tool_trace"]
    )


def test_available_dishes_recovers_from_wrong_clarification():
    client = DiscoveryCommerce()
    memory, result = turn(
        fresh_memory(),
        client,
        "suggest from available dishes",
        Intent(action="clarify", question="Which dish?", task_scope="new"),
    )
    assert [d["id"] for d in result["suggestions"]] == ["D0004", "D0006"]
    assert_read_only(result)
    _, second = turn(
        memory,
        client,
        "suggest that to me",
        Intent(action="clarify", question="Which dish?", task_scope="followup"),
    )
    assert second["suggestions"] and "Which option" in second["reply"]
    assert_read_only(second)


def test_generic_vegetarian_typo_recovers_without_relaxing_saved_allergy():
    client = DiscoveryCommerce()
    _, result = turn(
        fresh_memory(),
        client,
        "can you suggest me some vegtarian dishes",
        Intent(action="clarify", question="Which dish?", task_scope="new"),
    )
    assert [d["id"] for d in result["suggestions"]] == ["D0004"]
    assert client.arguments[-1][1]["diet"] == "veg"
    assert_read_only(result)


def test_broad_request_cannot_mutate_even_if_planner_says_order():
    client = DiscoveryCommerce()
    _, result = turn(
        fresh_memory(),
        client,
        "suggest from available dishes",
        Intent(action="order", query="Chicken Tikka", quantity=3, task_scope="new"),
    )
    assert result["suggestions"]
    assert client.arguments[-1][1]["query"] is None
    assert_read_only(result)


def test_positive_soy_request_explains_conflict_and_offers_only_verified_alternatives():
    client = DiscoveryCommerce()
    memory, result = turn(
        fresh_memory(),
        client,
        "can I get some soy stuff",
        Intent(action="clarify", question="Which dish?", task_scope="new"),
    )
    assert result["refusal"]["blocked_allergens"] == ["soy"]
    assert "soy" in result["reply"]
    assert not result["suggestions"]
    assert [d["id"] for d in result["alternative_options"]] == ["D0004", "D0006"]
    assert_read_only(result)
    _, second = turn(
        memory,
        client,
        "any dish available suggest that",
        Intent(action="clarify", question="Which dish?", task_scope="followup"),
    )
    assert second["suggestions"]
    assert all("soy" not in d["allergens"] for d in second["suggestions"])
    assert_read_only(second)


def test_positive_ingredient_conflict_cannot_be_changed_into_order():
    client = DiscoveryCommerce("peanut")
    _, result = turn(
        fresh_memory(),
        client,
        "I want some peanut related dish",
        Intent(action="order", query="Peanut Chikki", task_scope="new"),
    )
    assert result["refusal"]["blocked_allergens"] == ["peanut"]
    assert not result["suggestions"]
    assert all("peanut" not in d["allergens"] for d in result["alternative_options"])
    assert_read_only(result)


def test_soy_free_discovery_is_not_positive_allergen_conflict():
    client = DiscoveryCommerce()
    _, result = turn(
        fresh_memory(),
        client,
        "suggest soy-free dishes",
        Intent(action="clarify", question="Which dish?"),
    )
    assert result["refusal"] is None
    assert result["suggestions"]
    assert client.arguments[-1][1]["exclude_allergens"] == ["soy"]
    assert all("soy" not in d["allergens"] for d in result["suggestions"])
    assert_read_only(result)


def test_discovery_respects_existing_followup_budget_and_eta():
    client = DiscoveryCommerce()
    memory = fresh_memory()
    memory.update(
        profile_version=1,
        task_phase="clarifying",
        constraints={"max_total": 50, "max_eta": 15, "exclude_allergens": ["soy"]},
    )
    _, result = turn(
        memory,
        client,
        "suggest from available dishes",
        Intent(action="clarify", task_scope="new", question="Which dish?"),
    )
    assert not result["suggestions"]
    assert client.arguments[-1][1]["max_price"] == 50
    assert client.arguments[-1][1]["max_eta"] == 15
    assert client.arguments[-1][1]["exclude_allergens"] == ["soy"]
    assert_read_only(result)


def test_ambiguous_quantity_and_bare_vague_prompt_still_clarify():
    for request in ("make it two", "something nice"):
        client = DiscoveryCommerce()
        _, result = turn(
            fresh_memory(),
            client,
            request,
            Intent(action="clarify", question="Which dish?"),
        )
        assert result["reply"] == "Which dish?"
        assert result["tool_trace"] == []
        assert_read_only(result)


def test_broad_recovery_does_not_discard_specific_names_or_negation():
    from app.agent.context import general_discovery_request
    from app.agent.constraints import positive_broad_allergen_request

    for text in (
        "suggest chicken biryani",
        "suggest dessert",
        "suggest not veg dishes",
        "can you suggest me a veg dish with chicken",
        "suggest that to me",
    ):
        assert general_discovery_request(text) is None
    for text in (
        "can I get soy-free stuff",
        "I want a dish without soy",
        "I am allergic to soy",
        "I want egg fried rice",
    ):
        assert not positive_broad_allergen_request(text)
