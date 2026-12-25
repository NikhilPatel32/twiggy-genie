from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas import Diet, DishName, normalize_allergens


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    message: str = Field(min_length=1, max_length=2000)
    approval_ref: UUID | None = None


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "search",
        "order",
        "choose",
        "quantity",
        "swap",
        "preview",
        "cart",
        "track",
        "cancel",
        "clear",
        "clarify",
        "help",
        "chat",
        "profile",
    ]
    # Independent requests reset search constraints; follow-ups retain them.
    task_scope: Literal["new", "followup"] | None = None
    # Catalogue-grounded semantic alternatives, not arbitrary search phrases.
    dish_names: list[DishName] = Field(default_factory=list, max_length=12)
    query: str | None = Field(default=None, max_length=100)
    cuisine: str | None = Field(default=None, max_length=100)
    restaurant_id: str | None = Field(default=None, pattern=r"^R\d{3}$")
    max_total: int | None = Field(default=None, gt=0, le=100000)
    max_eta: int | None = Field(default=None, gt=0, le=300)
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    diet: Diet | None = None
    veg_type: Literal["veg", "egg", "nonveg"] | None = None
    reply: str | None = Field(default=None, max_length=500)
    exclude_allergens: list[str] = Field(default_factory=list, max_length=30)
    quantity: int | None = Field(default=None, ge=0, le=100)
    choice: int | None = Field(default=None, ge=1, le=3)
    cart_dish_id: str | None = Field(default=None, pattern=r"^D\d{4}$")
    less_spicy: bool = False
    order_id: UUID | None = None
    question: str | None = Field(default=None, max_length=200)

    @field_validator("exclude_allergens")
    @classmethod
    def allergens(cls, value):
        return normalize_allergens(value)


class ProviderUnavailable(Exception):
    pass


class ToolFailure(Exception):
    pass
