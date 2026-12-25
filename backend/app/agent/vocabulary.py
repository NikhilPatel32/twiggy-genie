"""Small, seed-grounded vocabulary for semantic interpretation.

This is not inventory or availability. The MCP search always checks the live
database, authentication, city, open status, diet, allergens and every cap.
"""
import json
import os
from functools import lru_cache
from pathlib import Path

from app.services.search_terms import base_dish_name, name_key


@lru_cache(maxsize=4)
def catalogue_vocabulary(data_dir: str, city: str):
    path = Path(data_dir)
    if not (path / "restaurants.json").is_file():
        path = path / "twiggy_genie_v1"
    restaurants = json.loads((path / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((path / "dishes.json").read_text(encoding="utf-8"))
    local = {r["id"]: r for r in restaurants if r["city"] == city}
    by_cuisine = {}
    for dish in dishes:
        if dish["restaurant_id"] in local:
            cuisine = local[dish["restaurant_id"]]["cuisine"]
            by_cuisine.setdefault(cuisine, set()).add(base_dish_name(dish["name"]))
    return {
        "dish_names_by_cuisine": {c: sorted(names) for c, names in sorted(by_cuisine.items())},
        "restaurant_names": sorted(r["name"] for r in local.values()),
    }


def vocabulary_for(city):
    root = Path(__file__).resolve().parents[3]
    return catalogue_vocabulary(os.getenv("DATA_DIR", str(root / "data")), city)


def ground_names(names, vocabulary):
    """Validate every proposed match, rather than dropping unknown names."""
    known = {name_key(n): n for group in vocabulary["dish_names_by_cuisine"].values() for n in group}
    result = []
    for name in names:
        canonical = known.get(name_key(name))
        if canonical is None:
            raise ValueError("Unknown semantic dish name")
        if canonical not in result:
            result.append(canonical)
    return result
