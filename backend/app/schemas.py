from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, EmailStr, field_validator

DishName = Annotated[str, Field(min_length=1, max_length=200)]

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}


def normalize_allergens(values: list[str]) -> list[str]:
    aliases = {
        "peanuts": "peanut",
        "eggs": "egg",
        "tree nuts": "tree_nut",
        "tree nut": "tree_nut",
        "tree_nuts": "tree_nut",
        "milk": "dairy",
        "soya": "soy",
        "nuts": "tree_nut",
    }
    result = set()
    for value in values:
        v = value.strip().lower()
        # Ambiguous "nuts" conservatively excludes peanuts and tree nuts.
        if v == "nuts":
            result.update({"peanut", "tree_nut"})
            continue
        v = aliases.get(v, v.replace("-", "_"))
        if v not in ALLERGENS:
            raise ValueError(f"Unsupported allergen: {value}")
        result.add(v)
    return sorted(result)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileInput(StrictModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: City
    budget: int = Field(default=500, gt=0, le=100000)

    @field_validator("allergens")
    @classmethod
    def valid_allergens(cls, value):
        return normalize_allergens(value)


class SignupInput(ProfileInput):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    address: str = Field(min_length=5, max_length=500)


class LoginInput(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(StrictModel):
    diet: Diet | None = None
    allergens: list[str] | None = Field(default=None, max_length=30)
    city: City | None = None
    budget: int | None = Field(default=None, gt=0, le=100000)
    address: str | None = Field(default=None, min_length=5, max_length=500)

    @field_validator("allergens")
    @classmethod
    def valid_allergens(cls, value):
        return normalize_allergens(value) if value is not None else None


class SearchInput(StrictModel):
    dish_names: list[DishName] = Field(default_factory=list, max_length=12)
    city: City | None = None
    cuisine: str | None = Field(default=None, max_length=100)
    query: str | None = Field(default=None, max_length=100)
    restaurant_id: str | None = Field(default=None, max_length=4)
    diet: Diet | None = None
    veg_type: Literal["veg", "egg", "nonveg"] | None = None
    exclude_allergens: list[str] = Field(default_factory=list, max_length=30)
    max_price: int | None = Field(default=None, gt=0)
    max_eta: int | None = Field(default=None, gt=0, le=300)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("exclude_allergens")
    @classmethod
    def valid_allergens(cls, value):
        return normalize_allergens(value)


class AddItem(StrictModel):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(default=1, ge=1, le=100)
    max_total: int | None = Field(default=None, gt=0, le=100000)


class SetItem(StrictModel):
    quantity: int = Field(ge=0, le=100)


class SwapItem(StrictModel):
    old_dish_id: str = Field(pattern=r"^D\d{4}$")
    new_dish_id: str = Field(pattern=r"^D\d{4}$")


class PreviewInput(StrictModel):
    max_total: int | None = Field(default=None, gt=0, le=100000)
    high_value_approval_id: str | None = Field(
        default=None, min_length=20, max_length=128
    )


class PlaceInput(StrictModel):
    confirmation_id: str = Field(min_length=20, max_length=128)


class CancelInput(StrictModel):
    reason: str | None = Field(default=None, max_length=500)
