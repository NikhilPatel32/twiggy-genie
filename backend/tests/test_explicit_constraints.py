import pytest

from app.agent.constraints import (
    explicit_budget,
    explicit_allergens,
    merge_text_constraints,
)


@pytest.mark.parametrize(
    "message,expected",
    [
        ("order under 300, no peanuts", 300),
        ("within ₹1,200 please", 1200),
        ("budget of Rs. 500", 500),
        ("under 30 minutes", None),
        ("under 300 calories", None),
        ("under ₹300 and within 20 minutes", 300),
        ("under 500, then under 300", 300),
    ],
)
def test_explicit_budget(message, expected):
    assert explicit_budget(message) == expected


@pytest.mark.parametrize(
    "message,expected",
    [
        ("no peanuts", ["peanut"]),
        ("without dairy", ["dairy"]),
        ("I am allergic to soy", ["soy"]),
        ("gluten-free food", ["gluten"]),
        ("no nuts", ["peanut", "tree_nut"]),
        ("without tree_nut", ["tree_nut"]),
        ("no preferences", []),
    ],
)
def test_explicit_allergens(message, expected):
    assert explicit_allergens(message) == expected


def test_constraints_can_only_tighten():
    memory = {
        "constraints": {},
    }

    merge_text_constraints(
        memory,
        "under 300, no peanuts",
    )

    merge_text_constraints(
        memory,
        "budget of 500, without dairy",
    )

    assert memory["constraints"] == {
        "max_total": 300,
        "exclude_allergens": ["dairy", "peanut"],
    }
