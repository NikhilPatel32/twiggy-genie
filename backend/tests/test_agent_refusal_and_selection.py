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
            {**dish("D0005", "Egg Fried Rice", "R002", veg_type="egg"), "allergens": ["egg"]},
        ]

    async def call(self, name, **args):
        if name == "search_restaurants":
            self.trace.append({"name": name, "ok": True})
            self.arguments.append((name, args))
            if args.get("query"):
                return {"restaurants": [], "no_match": {
                    "reason_codes": ["ALLERGEN_VIOLATION"], "blocked_allergens": ["egg"],
                }}
            # Deliberately return an incompatible option from the tool:
            # the graph must independently filter it.
            return {"restaurants": [{"id": "R002", "name": "R002", "dishes": self.rows}]}
        return await super().call(name, **args)


def test_grounded_refusal_and_read_only_alternatives():
    client = RefusalCommerce()
    _, result = turn(fresh_memory(), client, "egg fried rice please",
                     Intent(action="order", query="Egg Fried Rice"))
    assert result["refusal"] == {
        "kind": "no_match", "reason_codes": ["ALLERGEN_VIOLATION"],
        "blocked_allergens": ["egg"],
    }
    assert "egg" in result["reply"] and "Veg Fried Rice" in result["reply"]
    assert [x["id"] for x in result["alternative_options"]] == ["D0004"]
    assert not result["suggestions"] and result["pending"] is None
    assert all(t["name"] in {"view_cart", "search_restaurants"} for t in result["tool_trace"])


def test_unsafe_llm_clarification_is_replaced_by_verified_search():
    client = RefusalCommerce()
    _, result = turn(fresh_memory(), client, "egg fried rice please",
                     Intent(action="clarify", question="Would you still like to order Egg Fried Rice?"))
    assert result["refusal"]["blocked_allergens"] == ["egg"]
    assert "still like to order" not in result["reply"]
    assert result["pending"] is None


def test_broad_jain_request_discards_invented_food_narrowing():
    client = FakeCommerce(diet="jain")
    # FakeCommerce offers no Jain-compatible dishes; verify the actual
    # retrieval parameters, not merely whether there were results.
    _, result = turn(fresh_memory(), client, "jain food, gluten free",
                     Intent(action="search", task_scope="new", query="Jain gluten free food",
                            cuisine="Healthy", dish_names=["Quinoa Salad"], restaurant_id="R002"))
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
                self.cart_context.update(restaurant_id="R002", total=100,
                    eta_minutes=20, items=[{**self.option, "dish_id": "D0004",
                          "quantity": args["quantity"], "line_total": 100, "unit_price": 100}])
                return self.cart_context
            return {**self.cart_context, "requires_high_value_approval": False,
                    "requires_final_confirmation": True, "over_default_budget": False,
                    "confirmation_id": "not-public", "budget": 500}
        return await super().call(name, **args)


def test_numbered_selection_never_calls_planner_but_revalidates_and_previews():
    client = SelectionCommerce()
    m = fresh_memory()
    m.update(profile_version=1, task_phase="results",
             suggestions=[{**client.option, "restaurant_name": "Test"}])
    _, result = turn(m, client, "1")  # turn's planner raises if invoked
    assert result["model"] is None and result["execution_mode"] == "deterministic"
    assert result["pending"]["kind"] == "place"
    assert "confirmation_id" not in result["pending"]["preview"]
    assert [t["name"] for t in result["tool_trace"]] == [
        "view_cart", "get_menu", "add_to_cart", "view_cart", "preview_order"]


def test_numbered_selection_cannot_add_now_incompatible_dish():
    client = SelectionCommerce()
    m = fresh_memory()
    m.update(profile_version=1, task_phase="results",
             suggestions=[{**client.option, "restaurant_name": "Test"}])
    client.option = {**client.option, "compatible": False, "violations": ["ALLERGEN_VIOLATION"]}
    _, result = turn(m, client, "option 1")
    assert result["pending"] is None
    assert all(t["name"] != "add_to_cart" for t in result["tool_trace"])
