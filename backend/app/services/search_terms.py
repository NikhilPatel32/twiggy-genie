"""Normalize supported broad food terms without dropping hard filters."""

import re

DESSERT_ALIASES = {
    "dessert",
    "desserts",
    "sweet",
    "sweets",
    "sweet dish",
    "sweet dishes",
}

MEALS = {
    "breakfast",
    "lunch",
    "dinner",
    "meal",
    "food",
}

GENERIC = MEALS | {
    "a",
    "some",
    "light",
    "veg",
    "vegetarian",
    "jain",
    "dairy",
    "free",
    "without",
    "no",
}


def normalize(value):

    return re.sub(
        r"[\s-]+",
        " ",
        (value or "").strip().lower(),
    )


def dessert_category(value):

    return normalize(value) in DESSERT_ALIASES


def normalize_search_terms(
    query,
    cuisine,
    profile,
    constraints,
):

    diets = {
        profile["diet"],
        *constraints.get("diets", []),
    }

    allergens = set(profile["allergens"]) | set(
        constraints.get("exclude_allergens", [])
    )

    def broad(value, *, is_cuisine=False):

        words = set(normalize(value).split())

        if not words or not words <= GENERIC:

            return False

        if not is_cuisine and not words & MEALS:

            return False

        # Only remove vegetarian descriptors when
        # vegetarian restrictions are already enforced.
        if words & {"veg", "vegetarian"} and not diets & {"veg", "jain"}:

            return False

        # Never discard an unenforced Jain restriction.
        if "jain" in words and "jain" not in diets:

            return False

        # Only remove dairy-free descriptions when
        # the actual allergen constraint exists.
        if "dairy" in words:

            if "dairy" not in allergens or not words & {"free", "no", "without"}:

                return False

        return True

    if broad(query):

        query = None

    if dessert_category(cuisine):

        cuisine = "Desserts"

    elif broad(cuisine, is_cuisine=True):

        cuisine = None

    return query, cuisine


# The competition catalogue uses parenthesized size/variant labels.
# A grounded base name matches all its variants, but not other dishes.
def base_dish_name(value: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", value).strip()


def name_key(value: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def matches_name(query: str, name: str) -> bool:
    """Require every complete query token, independent of word order.

    Keep this conservative: no partial-token matching, arbitrary synonyms,
    or fuzzy substitutions for specific named requests.
    """
    words = set(name_key(query).split())
    return bool(words) and words <= set(name_key(name).split())


def matches_grounded_dish(names: list[str], name: str) -> bool:
    if not names:
        return True
    keys = {name_key(n) for n in names}
    return name_key(name) in keys or name_key(base_dish_name(name)) in keys
