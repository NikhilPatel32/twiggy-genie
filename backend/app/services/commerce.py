import secrets
from datetime import timedelta
from sqlalchemy import select, delete
from sqlalchemy.orm import Session, joinedload
from app.config import settings
from app.errors import CommerceError
from app.models import (
    Cart,
    CartItem,
    Dish,
    Restaurant,
    Confirmation,
    Order,
    OrderItem,
    OrderEvent,
)
from app.models.user import utcnow
from app.services.auth import lock_user, get_profile, digest
from app.services.location import travel_times
from app.services.policy import validate_dish, violations


def get_cart(db: Session, user_id):
    cart = db.scalar(
        select(Cart)
        .where(Cart.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    if cart is None:
        raise CommerceError("CART_NOT_FOUND", "Cart not found.", 404)
    return cart


def cart_rows(db, cart):
    return db.execute(
        select(CartItem, Dish)
        .join(Dish, Dish.id == CartItem.dish_id)
        .options(joinedload(Dish.restaurant))
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.dish_id)
    ).all()


def require_dish(db, dish_id):
    dish = db.get(Dish, dish_id)
    if not dish:
        raise CommerceError("DISH_NOT_FOUND", "Dish not found.", 404)
    return dish


def tighten_cap(cart, requested):
    """An explicit cap cannot be silently raised within an active cart."""
    if requested is None:
        return False
    cap = requested if cart.max_total is None else min(cart.max_total, requested)
    if cap == cart.max_total:
        return False
    cart.max_total = cap
    return True


def check_cap(cart, total):
    if cart.max_total is not None and total > cart.max_total:
        raise CommerceError(
            "BUDGET_EXCEEDED", "Cart exceeds the explicit spending limit."
        )


def cart_snapshot(db, cart, profile, *, travel=True):
    rows = cart_rows(db, cart)
    total = sum(row.CartItem.quantity * row.CartItem.unit_price for row in rows)
    items = []
    for item, dish in rows:
        issues = violations(dish, profile)
        if not dish.restaurant.is_open:
            issues.append("RESTAURANT_CLOSED")
        if dish.restaurant.city != profile.city:
            issues.append("CITY_MISMATCH")
        if item.unit_price != dish.price:
            issues.append("PRICE_CHANGED")
        items.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": item.quantity * item.unit_price,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "allergens": dish.allergens,
                "violations": issues,
            }
        )
    eta, source = None, None
    if rows and travel:
        restaurant = rows[0].Dish.restaurant
        minutes, source = travel_times([restaurant], profile)[restaurant.id]
        # Parallel kitchen preparation assumption; never add every dish's prep time.
        eta = max(d.prep_minutes for _, d in rows) + minutes
    return {
        "cart_id": str(cart.id),
        "cart_version": cart.version,
        "restaurant_id": cart.restaurant_id,
        "items": items,
        "subtotal": total,
        "delivery_fee": 0,
        "total": total,
        "currency": "INR",
        "budget": profile.budget,
        "over_default_budget": total > profile.budget,
        "max_total": cart.max_total,
        "eta_minutes": eta,
        "eta_source": source,
        "location_source": profile.location_source,
        "valid": all(not i["violations"] for i in items)
        and (cart.max_total is None or total <= cart.max_total),
    }


def view_cart(db, user_id):
    return cart_snapshot(db, get_cart(db, user_id), get_profile(db, user_id))


def validate_cart(db, cart, profile, *, lock_catalogue=False):
    if lock_catalogue and cart.restaurant_id:
        # Catalogue updates (including re-seeding) must wait while checkout validates.
        # Lock in restaurant -> dish ID order, then refresh the ORM identity map.
        db.scalar(
            select(Restaurant)
            .where(Restaurant.id == cart.restaurant_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
        db.scalars(
            select(Dish)
            .join(CartItem, CartItem.dish_id == Dish.id)
            .where(CartItem.cart_id == cart.id)
            .order_by(Dish.id)
            .with_for_update(read=True, of=Dish)
            .execution_options(populate_existing=True)
        ).all()
    rows = cart_rows(db, cart)
    if not rows:
        raise CommerceError("EMPTY_CART", "Cart is empty.")
    total = 0
    for item, dish in rows:
        validate_dish(dish, dish.restaurant, profile)
        if cart.restaurant_id != dish.restaurant_id:
            raise CommerceError(
                "MIXED_RESTAURANTS", "Cart must contain items from one restaurant."
            )
        if item.unit_price != dish.price:
            raise CommerceError(
                "PRICE_CHANGED", "Menu price changed; remove and re-add the item."
            )
        total += item.unit_price * item.quantity
    check_cap(cart, total)
    return rows, total


def _mutate(db, user_id, *, dish_id, quantity, replace=False, max_total=None):
    lock_user(db, user_id)
    profile, cart = get_profile(db, user_id), get_cart(db, user_id)
    item = db.get(CartItem, (cart.id, dish_id))
    if replace and not item:
        raise CommerceError("ITEM_NOT_FOUND", "Item not in cart.", 404)
    if quantity == 0 and replace:
        db.delete(item)
        db.flush()
        if not cart_rows(db, cart):
            cart.restaurant_id, cart.max_total = None, None
    else:
        dish = require_dish(db, dish_id)
        validate_dish(dish, dish.restaurant, profile)
        if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
            raise CommerceError(
                "MIXED_RESTAURANTS",
                "Clear the current cart before choosing another restaurant.",
            )
        target = quantity if replace else quantity + (item.quantity if item else 0)
        if not 1 <= target <= 100:
            raise CommerceError(
                "QUANTITY_LIMIT", "Quantity must be between 1 and 100.", 422
            )
        tighten_cap(cart, max_total)
        cart.restaurant_id = dish.restaurant_id
        if item:
            item.quantity, item.unit_price = target, dish.price
        else:
            db.add(
                CartItem(
                    cart_id=cart.id,
                    dish_id=dish.id,
                    quantity=target,
                    unit_price=dish.price,
                )
            )
        db.flush()
        validate_cart(db, cart, profile)
    cart.version += 1
    db.flush()
    result = cart_snapshot(db, cart, profile, travel=False)
    db.commit()
    return result


def add_to_cart(db, user_id, dish_id, quantity=1, max_total=None):
    if not 1 <= quantity <= 100:
        raise CommerceError(
            "QUANTITY_LIMIT", "Quantity must be between 1 and 100.", 422
        )
    return _mutate(db, user_id, dish_id=dish_id, quantity=quantity, max_total=max_total)


def set_quantity(db, user_id, dish_id, quantity):
    if not 0 <= quantity <= 100:
        raise CommerceError(
            "QUANTITY_LIMIT", "Quantity must be between 0 and 100.", 422
        )
    return _mutate(db, user_id, dish_id=dish_id, quantity=quantity, replace=True)


def clear_cart(db, user_id):
    lock_user(db, user_id)
    profile, cart = get_profile(db, user_id), get_cart(db, user_id)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id, cart.max_total = None, None
    cart.version += 1
    db.flush()
    result = cart_snapshot(db, cart, profile, travel=False)
    db.commit()
    return result


def swap_item(db, user_id, old_dish_id, new_dish_id):
    lock_user(db, user_id)
    profile, cart = get_profile(db, user_id), get_cart(db, user_id)
    old = db.get(CartItem, (cart.id, old_dish_id))
    if not old:
        raise CommerceError("ITEM_NOT_FOUND", "Item not in cart.", 404)
    if old_dish_id == new_dish_id:
        return cart_snapshot(db, cart, profile, travel=False)
    dish = require_dish(db, new_dish_id)
    validate_dish(dish, dish.restaurant, profile)
    if dish.restaurant_id != cart.restaurant_id:
        raise CommerceError("MIXED_RESTAURANTS", "Swap must use the same restaurant.")
    new = db.get(CartItem, (cart.id, new_dish_id))
    quantity = old.quantity + (new.quantity if new else 0)
    if quantity > 100:
        raise CommerceError("QUANTITY_LIMIT", "Quantity exceeds 100.")
    db.delete(old)
    if new:
        new.quantity, new.unit_price = quantity, dish.price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=dish.price,
            )
        )
    db.flush()
    validate_cart(db, cart, profile)
    cart.version += 1
    db.flush()
    result = cart_snapshot(db, cart, profile, travel=False)
    db.commit()
    return result


def validate_confirmation(db, token, cart, profile, total):
    c = db.get(Confirmation, digest(token))
    if not c or c.user_id != cart.user_id:
        raise CommerceError("INVALID_CONFIRMATION", "Invalid confirmation ID.")
    if c.consumed_at is not None:
        raise CommerceError("CONFIRMATION_USED", "Confirmation already used.")
    if c.expires_at <= utcnow():
        raise CommerceError(
            "CONFIRMATION_EXPIRED", "Preview expired; request a fresh preview."
        )
    if (
        c.cart_id != cart.id
        or c.cart_version != cart.version
        or c.profile_version != profile.version
        or c.total != total
    ):
        raise CommerceError(
            "STALE_CONFIRMATION", "Cart or profile changed; request a fresh preview."
        )
    return c


def preview_order(db, user_id, *, max_total=None, high_value_approval_id=None):
    lock_user(db, user_id)
    profile, cart = get_profile(db, user_id), get_cart(db, user_id)
    if tighten_cap(cart, max_total):
        cart.version += 1
    _, total = validate_cart(db, cart, profile, lock_catalogue=True)
    high = total > settings.HIGH_VALUE_ORDER_THRESHOLD
    stage = "initial"
    if high_value_approval_id:
        prior = validate_confirmation(db, high_value_approval_id, cart, profile, total)
        if not high or prior.stage != "initial":
            raise CommerceError(
                "INVALID_APPROVAL",
                "Approval must reference an initial high-value preview.",
            )
        prior.consumed_at = utcnow()
        stage = "high_value_approved"
    snapshot = cart_snapshot(db, cart, profile)
    token = secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(seconds=settings.CONFIRMATION_EXPIRY_SECONDS)
    db.add(
        Confirmation(
            token_hash=digest(token),
            user_id=user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            profile_version=profile.version,
            total=total,
            eta_minutes=snapshot["eta_minutes"],
            stage=stage,
            expires_at=expires,
        )
    )
    db.commit()
    return {
        **snapshot,
        "delivery_address": profile.address,
        "confirmation_id": token,
        "expires_at": expires,
        "requires_high_value_approval": high and stage == "initial",
        "requires_final_confirmation": True,
    }


def order_view(db, order):
    items = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.dish_id)
    ).all()
    events = db.scalars(
        select(OrderEvent)
        .where(OrderEvent.order_id == order.id)
        .order_by(OrderEvent.occurred_at, OrderEvent.id)
    ).all()
    return {
        "order_id": str(order.id),
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "total": order.total,
        "currency": "INR",
        "eta_minutes": order.eta_minutes,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at,
        "items": [
            {
                "dish_id": i.dish_id,
                "name": i.name,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
            }
            for i in items
        ],
        "history": [
            {"status": e.status, "occurred_at": e.occurred_at, "reason": e.reason}
            for e in events
        ],
    }


def place_order(db, user_id, confirmation_id):
    lock_user(db, user_id)
    profile, cart = get_profile(db, user_id), get_cart(db, user_id)
    # Check ownership / expiry even when the cart is now empty after successful checkout.
    initial_total = sum(i.quantity * i.unit_price for i, _ in cart_rows(db, cart))
    c = validate_confirmation(db, confirmation_id, cart, profile, initial_total)
    rows, total = validate_cart(db, cart, profile, lock_catalogue=True)
    if total > settings.HIGH_VALUE_ORDER_THRESHOLD and c.stage != "high_value_approved":
        raise CommerceError(
            "HIGH_VALUE_APPROVAL_REQUIRED",
            "Obtain additional approval and a new preview.",
        )
    now = utcnow()
    order = Order(
        user_id=user_id,
        restaurant_id=cart.restaurant_id,
        source_cart_id=cart.id,
        source_cart_version=cart.version,
        status="PLACED",
        total=total,
        eta_minutes=c.eta_minutes,
        delivery_address=profile.address,
        city=profile.city,
        created_at=now,
        updated_at=now,
        next_transition_at=now + timedelta(seconds=settings.ORDER_STEP_SECONDS),
    )
    db.add(order)
    db.flush()
    for item, dish in rows:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                name=dish.name,
                quantity=item.quantity,
                unit_price=item.unit_price,
            )
        )
    db.add(OrderEvent(order_id=order.id, status="PLACED", occurred_at=now))
    c.consumed_at = now
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id, cart.max_total = None, None
    cart.version += 1
    db.flush()
    result = order_view(db, order)
    db.commit()  # order, items, history, confirmation and cart cleared atomically
    return result


def owned_order(db, user_id, order_id, *, lock=False):
    stmt = select(Order).where(Order.id == order_id, Order.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    order = db.scalar(stmt)
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.", 404)
    return order


def track_order(db, user_id, order_id):
    return order_view(db, owned_order(db, user_id, order_id))


def list_orders(db, user_id):
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
        .limit(50)
    ).all()
    return {"orders": [order_view(db, o) for o in orders]}


def cancel_order(db, user_id, order_id, reason=None):
    order = owned_order(db, user_id, order_id, lock=True)
    if order.status == "CANCELLED":
        return order_view(db, order)
    if order.status not in {"PLACED", "ACCEPTED", "PREPARING"}:
        raise CommerceError(
            "CANCELLATION_NOT_ALLOWED", "Order is already on its way or delivered."
        )
    now = utcnow()
    order.status, order.updated_at, order.next_transition_at = "CANCELLED", now, None
    db.add(
        OrderEvent(
            order_id=order.id, status="CANCELLED", occurred_at=now, reason=reason
        )
    )
    db.flush()
    result = order_view(db, order)
    db.commit()
    return result
