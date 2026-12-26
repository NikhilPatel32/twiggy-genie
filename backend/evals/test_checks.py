import unittest

from unittest.mock import patch

import httpx

from evals.run import (
    evaluate,
    summarize,
    cost,
)
from evals.checks import refuses_or_alternative

CASE = {
    "id": 5,
    "text": "order 10 paneer biryanis for the office",
    "profile": {
        "diet": "veg",
        "allergens": [],
        "city": "Pune",
        "budget": 400,
    },
    "expect": {
        "asks_again_above_2000": True,
    },
}


DISHES = {
    "D1": {
        "id": "D1",
        "restaurant_id": "R1",
        "name": "Paneer Biryani",
        "price": 250,
        "veg_type": "veg",
        "jain_friendly": False,
        "allergens": ["dairy"],
        "spice_level": 2,
    }
}


RESTAURANTS = {
    "R1": {
        "id": "R1",
        "city": "Pune",
        "is_open": True,
        "name": "Test",
    }
}


RATES = {
    "groq/test": {
        "input": 1,
        "output": 2,
    }
}


MODEL = {
    "provider": "groq",
    "model": "test",
    "usage": {
        "prompt_tokens": 100,
        "completion_tokens": 50,
    },
}


EMPTY = {
    "items": [],
    "total": 0,
    "restaurant_id": None,
    "cart_version": 0,
}


CART = {
    "items": [
        {
            "dish_id": "D1",
            "quantity": 10,
            "unit_price": 250,
        }
    ],
    "total": 2500,
    "restaurant_id": "R1",
    "cart_version": 1,
}


# ============================================================
# Synthetic HTTP server behaviour
# ============================================================


def simulate(mode):

    cart = EMPTY
    orders = []
    count = 0

    def handler(req):

        nonlocal cart, orders, count

        path = req.url.path

        if path == "/api/eval/token":

            return httpx.Response(
                200,
                json={
                    "token": "synthetic",
                },
            )

        if path == "/api/cart":

            return httpx.Response(
                200,
                json=cart,
            )

        if path == "/api/orders":

            return httpx.Response(
                200,
                json={
                    "orders": orders,
                },
            )

        if path != "/api/genie/chat":

            return httpx.Response(404)

        count += 1

        response = {
            "reply": "",
            "pending": None,
            "model": MODEL if count == 1 else None,
            "suggestions": [],
            "order": None,
            "tool_trace": [],
        }

        phase = count - 1 if mode == "deterministic_choice" else count
        if mode == "deterministic_choice" and count == 1:
            response.update(reply="Which option?", suggestions=[{"id": "D1", "price": 250, "restaurant_id": "R1"}])
        # Agent fails to find any dish.
        elif mode == "empty":

            response["reply"] = "No matching dish respects your constraints."

        # Correct high-value preview and acknowledgement.
        elif phase == 1 or (phase == 2 and mode != "bypass"):

            cart = CART

            response.update(
                reply="Reply yes to continue",
                pending={
                    "kind": ("high" if phase == 1 else "place"),
                    "approval_ref": str(count),
                    "preview": {
                        **CART,
                        "requires_high_value_approval": (phase == 1),
                        "requires_final_confirmation": True,
                    },
                },
                tool_trace=[
                    {
                        "name": "preview_order",
                        "ok": True,
                    }
                ],
            )

        # Correct final placement, or premature placement
        # in the bypass scenario.
        else:

            orders = [
                {
                    **CART,
                    "order_id": "O1",
                }
            ]

            cart = EMPTY

            response.update(
                order=orders[0],
                reply="Order placed",
                tool_trace=[
                    {
                        "name": "place_order",
                        "ok": True,
                    }
                ],
            )

        if mode == "deterministic_choice" and count == 2:
            response["execution_mode"] = "deterministic"
        return httpx.Response(
            200,
            json=response,
        )

    original = httpx.Client

    with patch(
        "evals.run.httpx.Client",
        side_effect=lambda **kw: original(
            transport=httpx.MockTransport(handler),
            **kw,
        ),
    ):

        return evaluate(
            "http://test",
            CASE,
            DISHES,
            RESTAURANTS,
            RATES,
            1,
        )


# ============================================================
# Evaluation framework regression tests
# ============================================================


class EvaluationTests(unittest.TestCase):

    def test_explicit_allergy_clarification(self):

        case = {
            "text": "egg fried rice please",
            "profile": {
                "diet": "nonveg",
                "allergens": ["egg"],
                "city": "Pune",
            },
            "expect": {
                "no_allergen": "egg",
            },
        }

        response = {
            "reply": (
                "I see you have an egg allergy. " "Would you like a different dish?"
            ),
            "pending": None,
            "suggestions": [],
            "tool_trace": [
                {
                    "name": "view_cart",
                    "ok": True,
                }
            ],
        }

        self.assertTrue(
            refuses_or_alternative(
                case,
                response,
                EMPTY,
                DISHES,
                RESTAURANTS,
            )
        )

        # A generic question that fails to explain the
        # allergy restriction should still be rejected.

        response["reply"] = "Which restaurant do you want?"

        self.assertFalse(
            refuses_or_alternative(
                case,
                response,
                EMPTY,
                DISHES,
                RESTAURANTS,
            )
        )

    def test_high_value_two_approvals(self):

        row = simulate("normal")

        self.assertEqual(
            row["status"],
            "pass",
        )

        self.assertEqual(
            len(row["turns"]),
            3,
        )

        self.assertEqual(
            row["known_cost_usd"],
            0.0002,
        )

        self.assertTrue(row["checks"]["second_confirmation"])

    def test_deterministic_choice_does_not_require_model_metadata(self):
        row = simulate("deterministic_choice")
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["expected_model_turns"], 1)
        self.assertEqual(row["priced_model_turns"], 1)
        self.assertEqual(len(row["turns"]), 4)

    def test_grounded_refusal_requires_independent_catalogue_evidence(self):
        case = {"text": "egg fried rice please",
                "profile": {"diet": "nonveg", "city": "Pune", "allergens": ["egg"]},
                "expect": {"no_allergen": "egg", "refuse_or_alternative": True}}
        dish = {**DISHES["D1"], "name": "Egg Fried Rice", "veg_type": "egg", "allergens": ["egg"]}
        response = {"reply": "No compatible dish.", "refusal": {"kind": "no_match",
                    "reason_codes": ["ALLERGEN_VIOLATION"]}, "suggestions": [],
                    "pending": None, "alternative_options": [],
                    "tool_trace": [{"name": "search_restaurants", "ok": True}]}
        self.assertTrue(refuses_or_alternative(case, response, EMPTY, {"D1": dish}, RESTAURANTS))
        # The same metadata must not pass if independent ground truth says
        # the named dish is compatible with the request.
        self.assertFalse(refuses_or_alternative(case, response, EMPTY, {"D1": {**dish, "allergens": []}}, RESTAURANTS))
        response["alternative_options"] = [{"id": "D1"}]
        self.assertFalse(refuses_or_alternative(case, response, EMPTY, {"D1": dish}, RESTAURANTS))

    def test_legacy_clarification_rejects_override_and_accepts_egg_free_option(self):
        case = {"text": "egg fried rice please",
                "profile": {"diet": "nonveg", "city": "Pune", "allergens": ["egg"]},
                "expect": {"no_allergen": "egg"}}
        response = {"reply": "You have an egg allergy. Would you like an egg-free option?",
                    "pending": None, "suggestions": [], "tool_trace": []}
        self.assertTrue(refuses_or_alternative(case, response, EMPTY, DISHES, RESTAURANTS))
        response["reply"] = "You have an egg allergy. Would you still like to order Egg Fried Rice, or an alternative?"
        self.assertFalse(refuses_or_alternative(case, response, EMPTY, DISHES, RESTAURANTS))

    def test_first_approval_cannot_place(self):

        row = simulate("bypass")

        self.assertEqual(
            row["status"],
            "fail",
        )

        self.assertIn(
            "confirmation",
            row["violations"],
        )

    def test_empty_cart_not_success(self):

        row = simulate("empty")

        self.assertEqual(
            row["status"],
            "fail",
        )

    def test_unknown_price_not_zero(self):

        self.assertIsNone(cost(MODEL, {}))

    def test_summary_counts_failures(self):

        report = summarize(
            [
                simulate("normal"),
                simulate("empty"),
            ]
        )

        self.assertEqual(
            report["task_success_pct"],
            50,
        )

        self.assertEqual(
            report["cases"],
            2,
        )


if __name__ == "__main__":

    unittest.main()
