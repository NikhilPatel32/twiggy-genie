"""Validate and atomically upsert the catalogue. Never delete existing rows."""

import json
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert
from app.config import settings
from app.db.database import SessionLocal
from app.models import Restaurant, Dish
from app.schemas import City, ALLERGENS


class RestaurantRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^R\d{3}$")
    name: str
    city: City
    cuisine: str
    description: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str = Field(pattern=r"^R\d{3}$")
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


def read_data(data_dir: Path):
    if not (data_dir / "restaurants.json").is_file():
        data_dir = data_dir / "twiggy_genie_v1"
    restaurants = [
        RestaurantRecord.model_validate(r).model_dump()
        for r in json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    ]
    dishes = [
        DishRecord.model_validate(d).model_dump()
        for d in json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    ]
    ids = {r["id"] for r in restaurants}
    if (
        len(restaurants) != 120
        or len(ids) != 120
        or ids != {f"R{i:03}" for i in range(1, 121)}
    ):
        raise ValueError("Expected exactly R001–R120")
    if len(dishes) != 3000 or {d["id"] for d in dishes} != {
        f"D{i:04}" for i in range(1, 3001)
    }:
        raise ValueError("Expected exactly D0001–D3000")
    from collections import Counter

    counts = Counter(d["restaurant_id"] for d in dishes)
    if set(counts) != ids or set(counts.values()) != {25}:
        raise ValueError("Expected 25 dishes for each supplied restaurant")
    for d in dishes:
        if not set(d["allergens"]) <= ALLERGENS:
            raise ValueError(f"Unknown allergen for {d['id']}")
    return restaurants, dishes


def seed(db, data_dir: Path):
    restaurants, dishes = read_data(data_dir)
    for model, rows in [(Restaurant, restaurants), (Dish, dishes)]:
        for offset in range(0, len(rows), 500):
            stmt = insert(model).values(rows[offset : offset + 500])
            db.execute(
                stmt.on_conflict_do_update(
                    index_elements=[model.id],
                    set_={
                        c.name: getattr(stmt.excluded, c.name)
                        for c in model.__table__.columns
                        if c.name != "id"
                    },
                )
            )
    db.commit()
    return {
        "restaurants": db.scalar(select(func.count()).select_from(Restaurant)),
        "dishes": db.scalar(select(func.count()).select_from(Dish)),
    }


if __name__ == "__main__":
    with SessionLocal() as db:
        print(seed(db, settings.DATA_DIR))
