from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class RestaurantResult(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class DishResult(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    travel_minutes: int
    eta_minutes: int
    eta_source: str
    compatible: bool
    violations: list[str]


class RestaurantMatch(RestaurantResult):
    dishes: list[DishResult]
    matching_dish_count: int


class SearchNoMatch(BaseModel):
    reason_codes: list[Literal[
        "NO_CATALOGUE_MATCH", "RESTAURANT_CLOSED", "DIET_VIOLATION",
        "ALLERGEN_VIOLATION", "BUDGET_EXCEEDED", "ETA_EXCEEDED",
        "SPICE_MISMATCH", "RATING_MISMATCH", "NO_COMPATIBLE_MATCH",
    ]]
    blocked_allergens: list[str]


class SearchResult(BaseModel):
    restaurants: list[RestaurantMatch]
    matching_restaurants: int
    location_source: str
    no_match: SearchNoMatch | None = None


class MenuResult(BaseModel):
    restaurant: RestaurantResult
    dishes: list[DishResult]
    location_source: str


class CartItemResult(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    violations: list[str]


class CartResult(BaseModel):
    cart_id: str
    cart_version: int
    restaurant_id: str | None
    items: list[CartItemResult]
    subtotal: int
    delivery_fee: int
    total: int
    currency: Literal["INR"]
    budget: int
    over_default_budget: bool
    max_total: int | None
    eta_minutes: int | None
    eta_source: str | None
    location_source: str
    valid: bool


class PreviewResult(CartResult):
    delivery_address: str
    confirmation_id: str
    expires_at: datetime
    requires_high_value_approval: bool
    requires_final_confirmation: bool


class OrderItemResult(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int


OrderStatus = Literal[
    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
]


class OrderEventResult(BaseModel):
    status: OrderStatus
    occurred_at: datetime
    reason: str | None


class OrderResult(BaseModel):
    order_id: str
    restaurant_id: str
    status: OrderStatus
    total: int
    currency: Literal["INR"]
    eta_minutes: int
    delivery_address: str
    created_at: datetime
    items: list[OrderItemResult]
    history: list[OrderEventResult]
