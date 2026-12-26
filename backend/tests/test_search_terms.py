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


def test_conservative_token_match_handles_order_and_punctuation():
    from app.services.search_terms import matches_name

    assert matches_name("chicken biryani", "Hyderabadi Biryani-Chicken (Regular)")
    assert matches_name("fried rice", "Egg Fried Rice")
    assert not matches_name("egg", "Veggie Bowl")
    assert not matches_name("butter chicken", "Chicken Tikka")
    assert not matches_name("%", "Paneer Tikka")


def test_grounded_names_match_variants_not_other_dishes():
    from app.services.search_terms import matches_grounded_dish

    assert matches_grounded_dish(["Masala Dosa"], "Masala Dosa (Large)")
    assert not matches_grounded_dish(["Masala Dosa"], "Mysore Masala Dosa")
    assert not matches_grounded_dish(["Fish Fry"], "Chicken Fry")


def test_allergy_descriptors_generalize_without_removing_named_food():
    profile = {"diet": "jain", "allergens": ["gluten", "egg"]}
    c = {"diets": ["jain"], "exclude_allergens": ["gluten", "egg"]}
    assert normalize_search_terms("Jain food, gluten-free", None, profile, c) == (
        None,
        None,
    )
    assert normalize_search_terms("gluten-free bread", None, profile, c) == (
        "gluten-free bread",
        None,
    )
    assert normalize_search_terms("Jain food, soy-free", None, profile, c) == (
        "Jain food, soy-free",
        None,
    )
