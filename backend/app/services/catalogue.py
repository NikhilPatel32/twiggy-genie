from sqlalchemy import select, or_
from sqlalchemy.orm import Session, joinedload
from app.errors import CommerceError
from app.models import Restaurant, Dish
from app.schemas import SearchInput
from app.services.auth import get_profile
from app.services.location import travel_times
from app.services.policy import violations
from app.services.search_terms import dessert_category


def restaurant_view(r):
    # Deliberately do not expose the free-text source description to tools/LLMs.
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
        .where(Restaurant.city == p.city, Restaurant.is_open.is_(True))
    )
    if filters.cuisine:
        cuisine = "Desserts" if dessert_category(filters.cuisine) else filters.cuisine

        statement = statement.where(Restaurant.cuisine.ilike(cuisine))
    if filters.restaurant_id:
        statement = statement.where(Restaurant.id == filters.restaurant_id)
    if filters.query:
        # Resolve known semantic food categories through
        # structured catalogue metadata.
        if dessert_category(filters.query):

            statement = statement.where(Restaurant.cuisine == "Desserts")

        else:
            # Preserve existing lexical search for named
            # dishes and restaurants, with wildcard escaping.
            statement = statement.where(
                or_(
                    Dish.name.icontains(
                        filters.query,
                        autoescape=True,
                    ),
                    Restaurant.name.icontains(
                        filters.query,
                        autoescape=True,
                    ),
                )
            )
    if filters.veg_type is not None:
        statement = statement.where(Dish.veg_type == filters.veg_type)
    if filters.max_price is not None:
        statement = statement.where(Dish.price <= filters.max_price)
    if filters.min_rating is not None:
        statement = statement.where(
            Restaurant.rating >= filters.min_rating, Dish.rating >= filters.min_rating
        )
    if filters.min_spice is not None:
        statement = statement.where(Dish.spice_level >= filters.min_spice)
    if filters.max_spice is not None:
        statement = statement.where(Dish.spice_level <= filters.max_spice)
    dishes = [
        d
        for d in db.scalars(statement).all()
        if not violations(
            d, p, diet=filters.diet, exclude_allergens=filters.exclude_allergens
        )
    ]
    times = travel_times({d.restaurant_id: d.restaurant for d in dishes}.values(), p)
    groups = {}
    for d in dishes:
        v = dish_view(d, p, times[d.restaurant_id], diet=filters.diet,
                      exclude_allergens=filters.exclude_allergens)
        if filters.max_eta is not None and v["eta_minutes"] > filters.max_eta:
            continue
        group = groups.setdefault(
            d.restaurant_id, {**restaurant_view(d.restaurant), "dishes": []}
        )
        group["dishes"].append(v)

    # Prefer within-budget dishes, then quick delivery, higher ratings and lower price.
    def dish_key(v):
        return (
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
