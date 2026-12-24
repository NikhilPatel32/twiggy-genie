from app.services.search_terms import (
    normalize_search_terms,
    dessert_category,
)


def test_broad_meal_keeps_hard_constraints():

    profile = {
        "diet": "veg",
        "allergens": ["dairy"],
    }

    constraints = {
        "max_total": 350,
    }

    assert normalize_search_terms(
        "vegetarian dinner without dairy",
        "vegetarian",
        profile,
        constraints,
    ) == (None, None)

    # Original budget must remain unchanged.
    assert constraints == {
        "max_total": 350,
    }


def test_do_not_remove_unenforced_diet():

    profile = {
        "diet": "nonveg",
        "allergens": [],
    }

    assert normalize_search_terms(
        "vegetarian dinner",
        None,
        profile,
        {},
    ) == ("vegetarian dinner", None)


def test_exact_dish_and_cuisine_preserved():

    profile = {
        "diet": "veg",
        "allergens": [],
    }

    assert normalize_search_terms(
        "paneer biryani",
        "Biryani",
        profile,
        {},
    ) == ("paneer biryani", "Biryani")


def test_dessert_category():

    assert dessert_category("Sweet dishes")

    assert not dessert_category("Chocolate Brownie")

    assert normalize_search_terms(
        "dessert",
        "dessert",
        {
            "diet": "veg",
            "allergens": [],
        },
        {},
    ) == ("dessert", "Desserts")
