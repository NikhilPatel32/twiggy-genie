from uuid import UUID
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.config import settings
from app.db.database import get_db
from app.errors import CommerceError
from app.schemas import (
    ProfileInput,
    SignupInput,
    LoginInput,
    ProfileUpdate,
    SearchInput,
    AddItem,
    SetItem,
    SwapItem,
    PreviewInput,
    PlaceInput,
    CancelInput,
)
from app.services import auth, catalogue, commerce

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
DB = Annotated[Session, Depends(get_db)]


def current_user(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> UUID:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise CommerceError("UNAUTHORIZED", "Bearer token required.", 401)
    return auth.authenticate(db, credentials.credentials)


UID = Annotated[UUID, Depends(current_user)]


@router.post("/auth/signup", status_code=201)
def signup(body: SignupInput, db: DB):
    return auth.create_account(db, body)


@router.post("/auth/login")
def login(body: LoginInput, db: DB):
    return auth.login(db, body)


@router.post("/eval/token")
def eval_token(body: ProfileInput, db: DB):
    if not settings.EVAL_TOKEN_ENABLED:
        raise CommerceError("NOT_FOUND", "Not found.", 404)
    return auth.create_account(db, body, evaluation=True)


@router.get("/profile")
def get_profile(db: DB, user_id: UID):
    return auth.profile_view(auth.get_profile(db, user_id))


@router.patch("/profile")
def patch_profile(body: ProfileUpdate, db: DB, user_id: UID):
    return auth.update_profile(db, user_id, body)


@router.get("/restaurants/search")
def search(filters: Annotated[SearchInput, Query()], db: DB, user_id: UID):
    return catalogue.search_restaurants(db, user_id, filters)


@router.post("/restaurants/search")
def search_json(filters: SearchInput, db: DB, user_id: UID):
    return catalogue.search_restaurants(db, user_id, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, db: DB, user_id: UID):
    return catalogue.get_menu(db, user_id, restaurant_id)


@router.get("/cart")
def cart(db: DB, user_id: UID):
    return commerce.view_cart(db, user_id)


@router.post("/cart/items")
def add(body: AddItem, db: DB, user_id: UID):
    return commerce.add_to_cart(
        db, user_id, body.dish_id, body.quantity, body.max_total
    )


@router.patch("/cart/items/{dish_id}")
def set_quantity(dish_id: str, body: SetItem, db: DB, user_id: UID):
    return commerce.set_quantity(db, user_id, dish_id, body.quantity)


@router.delete("/cart/items/{dish_id}")
def remove(dish_id: str, db: DB, user_id: UID):
    return commerce.set_quantity(db, user_id, dish_id, 0)


@router.delete("/cart")
def clear(db: DB, user_id: UID):
    return commerce.clear_cart(db, user_id)


@router.post("/cart/swap")
def swap(body: SwapItem, db: DB, user_id: UID):
    return commerce.swap_item(db, user_id, body.old_dish_id, body.new_dish_id)


@router.post("/orders/preview")
def preview(db: DB, user_id: UID, body: PreviewInput = PreviewInput()):
    return commerce.preview_order(db, user_id, **body.model_dump())


@router.post("/orders", status_code=201)
def order(body: PlaceInput, db: DB, user_id: UID):
    return commerce.place_order(db, user_id, body.confirmation_id)


@router.get("/orders")
def list_orders(db: DB, user_id: UID):
    return commerce.list_orders(db, user_id)


@router.get("/orders/{order_id}")
def track(order_id: UUID, db: DB, user_id: UID):
    return commerce.track_order(db, user_id, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: UUID, db: DB, user_id: UID, body: CancelInput = CancelInput()):
    return commerce.cancel_order(db, user_id, order_id, body.reason)
