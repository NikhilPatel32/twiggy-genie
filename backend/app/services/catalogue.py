from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from app.errors import CommerceError
from app.models import Restaurant, Dish
from app.schemas import SearchInput
from app.services.auth import get_profile
from app.services.location import travel_times
from app.services.policy import violations
from app.services.search_terms import (
    dessert_category,
    matches_name,
    matches_grounded_dish,
    name_key,
    base_dish_name,
)


def restaurant_view(r):
    return {
        key: getattr(r, key)
        for key in (
            "id",
            "name",
            "city",
            "cuisine",
            "rating",
            "open_hours",
            "is_open",
            "price_band",
        )
    }


def dish_view(d, profile, travel, *, diet=None, exclude_allergens=()):
    minutes, source = travel
    problems = violations(d, profile, diet=diet, exclude_allergens=exclude_allergens)
    if not d.restaurant.is_open:
        problems.append("RESTAURANT_CLOSED")
    if d.restaurant.city != profile.city:
        problems.append("CITY_MISMATCH")
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": d.allergens,
        "price": d.price,
        "prep_minutes": d.prep_minutes,
        "rating": d.rating,
        "travel_minutes": minutes,
        "eta_minutes": d.prep_minutes + minutes,
        "eta_source": source,
        "compatible": not problems,
        "violations": problems,
    }


def search_restaurants(db: Session, user_id, filters: SearchInput):
    p = get_profile(db, user_id)
    if filters.city and filters.city != p.city:
        raise CommerceError("CITY_MISMATCH", "Search must use your delivery city.")
    statement = (
        select(Dish)
        .join(Restaurant)
        .options(joinedload(Dish.restaurant))
        .where(Restaurant.city == p.city)
    )
    if filters.restaurant_id:
        statement = statement.where(Restaurant.id == filters.restaurant_id)
    matching = [
        d
        for d in db.scalars(statement).all()
        if (
            not filters.cuisine
            or name_key(d.restaurant.cuisine)
            == name_key(
                "Desserts" if dessert_category(filters.cuisine) else filters.cuisine
            )
        )
        and (
            not filters.query
            or (
                d.restaurant.cuisine == "Desserts"
                if dessert_category(filters.query)
                else (
                    matches_name(filters.query, d.name)
                    or matches_name(filters.query, d.restaurant.name)
                )
            )
        )
        and matches_grounded_dish(filters.dish_names, d.name)
    ]
    opened = [d for d in matching if d.restaurant.is_open]
    reasons = set()
    blocked_allergens = set()
    dishes = []
    excluded = set(p.allergens) | set(filters.exclude_allergens)
    if not matching:
        reasons.add("NO_CATALOGUE_MATCH")
    elif not opened:
        reasons.add("RESTAURANT_CLOSED")
    for d in opened:
        problems = set(
            violations(
                d, p, diet=filters.diet, exclude_allergens=filters.exclude_allergens
            )
        )
        if "ALLERGEN_VIOLATION" in problems:
            blocked_allergens.update(set(d.allergens) & excluded)
        if filters.veg_type is not None and d.veg_type != filters.veg_type:
            problems.add("DIET_VIOLATION")
        if filters.max_price is not None and d.price > filters.max_price:
            problems.add("BUDGET_EXCEEDED")
        if (
            filters.min_rating is not None
            and min(d.rating, d.restaurant.rating) < filters.min_rating
        ):
            problems.add("RATING_MISMATCH")
        if (filters.min_spice is not None and d.spice_level < filters.min_spice) or (
            filters.max_spice is not None and d.spice_level > filters.max_spice
        ):
            problems.add("SPICE_MISMATCH")
        if problems:
            reasons.update(problems)
        else:
            dishes.append(d)
    times = travel_times({d.restaurant_id: d.restaurant for d in dishes}.values(), p)
    groups = {}
    for d in dishes:
        v = dish_view(
            d,
            p,
            times[d.restaurant_id],
            diet=filters.diet,
            exclude_allergens=filters.exclude_allergens,
        )
        if filters.max_eta is not None and v["eta_minutes"] > filters.max_eta:
            reasons.add("ETA_EXCEEDED")
            continue
        group = groups.setdefault(
            d.restaurant_id, {**restaurant_view(d.restaurant), "dishes": []}
        )
        group["dishes"].append(v)

    def dish_key(v):
        return (
            bool(filters.query)
            and name_key(base_dish_name(v["name"])) != name_key(filters.query),
            v["price"] > p.budget,
            v["eta_minutes"],
            -v["rating"],
            v["price"],
            v["id"],
        )

    for g in groups.values():
        g["dishes"].sort(key=dish_key)
        g["matching_dish_count"] = len(g["dishes"])
        g["dishes"] = g["dishes"][:5]
    ranked = sorted(
        groups.values(), key=lambda g: (dish_key(g["dishes"][0]), -g["rating"], g["id"])
    )
    return {
        "restaurants": ranked[: filters.limit],
        "matching_restaurants": len(ranked),
        "location_source": p.location_source,
        "no_match": (
            None
            if ranked
            else {
                "reason_codes": sorted(reasons or {"NO_COMPATIBLE_MATCH"}),
                "blocked_allergens": sorted(blocked_allergens),
            }
        ),
    }


def get_menu(db: Session, user_id, restaurant_id: str):
    p = get_profile(db, user_id)
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Restaurant not found.", 404)
    travel = travel_times([r], p)[r.id]
    dishes = db.scalars(
        select(Dish)
        .options(joinedload(Dish.restaurant))
        .where(Dish.restaurant_id == r.id)
        .order_by(Dish.id)
    ).all()
    return {
        "restaurant": restaurant_view(r),
        "dishes": [dish_view(d, p, travel) for d in dishes],
        "location_source": p.location_source,
    }
