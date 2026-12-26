"""Offline semantic-contract tests; no provider credentials or DB required."""

from pathlib import Path
import pytest
from app.agent.vocabulary import catalogue_vocabulary, ground_names
from app.agent.graph import fresh_memory
from app.agent.schemas import Intent
from test_agent_conversation_regression import FakeCommerce, turn, OTHER


class SemanticCommerce(FakeCommerce):
    async def call(self, name, **args):
        if name != "search_restaurants" or not args.get("dish_names"):
            return await super().call(name, **args)
        self.trace.append({"name": name, "ok": True})
        self.arguments.append((name, args))
        return {"restaurants": [{"id": "R002", "name": "R002", "dishes": OTHER}]}


def test_real_seed_vocabulary_is_city_grounded_and_validates_names():
    root = Path(__file__).resolve().parents[2]
    vocabulary = catalogue_vocabulary(str(root / "data"), "Mumbai")
    assert "Dosa Express 2" in vocabulary["restaurant_names"]
    assert "Chaat Hub 1" not in vocabulary["restaurant_names"]
    assert ground_names(["masala dosa", "Masala Dosa"], vocabulary) == ["Masala Dosa"]
    with pytest.raises(ValueError):
        ground_names(["Completely Invented Dish"], vocabulary)


def test_semantic_craving_returns_only_grounded_choices_without_mutation():
    client = SemanticCommerce()
    plan = Intent(
        action="order",
        task_scope="new",
        dish_names=["Paneer Tikka", "Veg Fried Rice"],
        max_total=150,
    )
    _, response = turn(
        fresh_memory(), client, "Get me something filling under 150", plan
    )
    assert {d["name"] for d in response["suggestions"]} == {
        "Paneer Tikka",
        "Veg Fried Rice",
    }
    assert response["pending"] is None
    assert all(
        t["name"] in {"view_cart", "search_restaurants"} for t in response["tool_trace"]
    )
    assert client.arguments[-1][1]["max_price"] == 150


def test_semantic_candidates_cannot_override_saved_diet():
    client = SemanticCommerce(diet="veg")
    plan = Intent(action="search", task_scope="new", dish_names=["Chicken Biryani"])
    _, response = turn(fresh_memory(), client, "Something meaty", plan)
    assert not response["suggestions"]
    assert response["pending"] is None


def test_new_request_scope_resets_constraints_without_magic_phrase():
    m, _ = turn(
        fresh_memory(),
        FakeCommerce(),
        "Recommend veg under 150, no peanuts",
        Intent(action="search", diet="veg", max_total=150),
    )
    client = SemanticCommerce()
    _, response = turn(
        m,
        client,
        "Actually craving a chicken dish today",
        Intent(action="search", task_scope="new", dish_names=["Chicken Tikka"]),
    )
    assert [d["name"] for d in response["suggestions"]] == ["Chicken Tikka"]
    assert client.arguments[-1][1]["max_price"] is None
    assert client.arguments[-1][1]["exclude_allergens"] == ["peanut"]


def test_followup_scope_restores_context_even_when_legacy_regex_guesses_new():
    m, _ = turn(
        fresh_memory(),
        FakeCommerce(),
        "Recommend veg under 150",
        Intent(action="search", diet="veg", max_total=150),
    )
    client = SemanticCommerce()
    _, response = turn(
        m,
        client,
        "Show me cheaper dishes",
        Intent(action="search", task_scope="followup", dish_names=["Paneer Tikka"]),
    )
    assert response["suggestions"]
    assert client.arguments[-1][1]["max_price"] == 150
    assert client.arguments[-1][1]["diet"] == "veg"


def test_provider_receives_vocabulary_and_grounds_exact_named_requests(monkeypatch):
    import asyncio
    import json
    from app.agent import provider

    monkeypatch.setattr(
        provider,
        "providers",
        lambda: [("fake", "https://example.test", "fake", "fake")],
    )

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "action": "order",
                                    "query": "masala dosa",
                                    "task_scope": "new",
                                }
                            )
                        }
                    }
                ]
            }

    class HTTP:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, **kwargs):
            context = json.loads(kwargs["json"]["messages"][1]["content"])
            assert (
                "Masala Dosa"
                in context["catalogue_vocabulary"]["dish_names_by_cuisine"][
                    "South Indian"
                ]
            )
            return Response()

    monkeypatch.setattr(provider.httpx, "AsyncClient", HTTP)
    plan, _ = asyncio.run(
        provider.plan_intent(
            {"message": "order masala dosa", "profile": {"city": "Mumbai"}}
        )
    )
    assert plan.query == "masala dosa" and plan.dish_names == ["Masala Dosa"]


def test_semantic_alternatives_preserve_current_turn_allergy_exclusion(monkeypatch):
    client = SemanticCommerce()
    client.profile["allergens"] = ["dairy"]
    from test_agent_conversation_regression import dish
    import sys

    dairy_dish = {**dish("D0099", "Paneer Tikka", "R002"), "allergens": ["dairy"]}
    monkeypatch.setattr(
        sys.modules[__name__],
        "OTHER",
        [dairy_dish, *[d for d in OTHER if d["name"] != "Paneer Tikka"]],
    )
    _, response = turn(
        fresh_memory(),
        client,
        "Something filling, no dairy",
        Intent(
            action="search",
            task_scope="new",
            dish_names=["Paneer Tikka", "Veg Fried Rice"],
        ),
    )
    assert [d["name"] for d in response["suggestions"]] == ["Veg Fried Rice"]
