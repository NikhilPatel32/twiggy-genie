"""Exercise the real catalogue filtering with a city-scoped seed fixture."""
import json
from pathlib import Path
from types import SimpleNamespace

from app.schemas import SearchInput
from app.services import catalogue


def city_fixture(monkeypatch, city, diet, allergens):
    data = Path(__file__).resolve().parents[2] / "data" / "twiggy_genie_v1"
    restaurants = {r["id"]: SimpleNamespace(**r)
                   for r in json.loads((data / "restaurants.json").read_text())
                   if r["city"] == city}
    dishes = [SimpleNamespace(**d, restaurant=restaurants[d["restaurant_id"]])
              for d in json.loads((data / "dishes.json").read_text())
              if d["restaurant_id"] in restaurants]
    profile = SimpleNamespace(city=city, diet=diet, allergens=allergens,
                              budget=500, location_source="test")
    monkeypatch.setattr(catalogue, "get_profile", lambda *a: profile)
    monkeypatch.setattr(catalogue, "travel_times", lambda rows, p: {
        r.id: (10, "test") for r in rows
    })
    return SimpleNamespace(scalars=lambda stmt: SimpleNamespace(all=lambda: dishes))


def test_actual_catalogue_refusal_is_aggregate_only(monkeypatch):
    db = city_fixture(monkeypatch, "Chennai", "nonveg", ["shellfish"])
    result = catalogue.search_restaurants(db, "user", SearchInput(query="Prawn Curry"))
    assert result["restaurants"] == []
    assert result["no_match"]["reason_codes"] == ["ALLERGEN_VIOLATION"]
    assert result["no_match"]["blocked_allergens"] == ["shellfish"]


def test_closed_or_absent_food_does_not_invent_allergen_conflict(monkeypatch):
    db = city_fixture(monkeypatch, "Hyderabad", "veg", ["soy"])
    result = catalogue.search_restaurants(db, "user", SearchInput(cuisine="Chinese"))
    assert not result["restaurants"]
    assert set(result["no_match"]["reason_codes"]) <= {"NO_CATALOGUE_MATCH", "RESTAURANT_CLOSED"}
    assert not result["no_match"]["blocked_allergens"]


def test_pune_jain_gluten_free_retrieval_has_real_matches(monkeypatch):
    db = city_fixture(monkeypatch, "Pune", "jain", ["gluten"])
    result = catalogue.search_restaurants(db, "user", SearchInput(diet="jain", exclude_allergens=["gluten"]))
    assert result["restaurants"] and result["no_match"] is None
    assert all(d["jain_friendly"] and d["veg_type"] == "veg" and "gluten" not in d["allergens"]
               for r in result["restaurants"] for d in r["dishes"])
