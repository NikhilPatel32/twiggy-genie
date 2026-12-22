from app.errors import CommerceError

def diet_ok(dish, diet: str) -> bool:
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    return dish.veg_type in {
        "veg": {"veg"}, "eggetarian": {"veg", "egg"}, "nonveg": {"veg", "egg", "nonveg"}
    }.get(diet, set())

def violations(dish, profile, *, diet=None, exclude_allergens=()):
    result = []
    if not diet_ok(dish, profile.diet) or (diet is not None and not diet_ok(dish, diet)):
        result.append("DIET_VIOLATION")
    if set(dish.allergens) & (set(profile.allergens) | set(exclude_allergens)):
        result.append("ALLERGEN_VIOLATION")
    return result

def validate_dish(dish, restaurant, profile):
    if restaurant.city != profile.city:
        raise CommerceError("CITY_MISMATCH", "Restaurant does not serve your selected city.")
    if not restaurant.is_open:
        raise CommerceError("RESTAURANT_CLOSED", "Restaurant is closed.")
    conflicts = violations(dish, profile)
    if "ALLERGEN_VIOLATION" in conflicts:
        raise CommerceError("ALLERGEN_VIOLATION", "Dish contains a declared profile allergen.")
    if conflicts:
        raise CommerceError("DIET_VIOLATION", "Dish is incompatible with the profile diet.")
