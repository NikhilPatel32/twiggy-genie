import asyncio
import logging
from datetime import timedelta
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from app.config import settings
from app.db.database import SessionLocal
from app.models import Order, OrderEvent
from app.models.user import utcnow

logger = logging.getLogger(__name__)
NEXT = {"PLACED": "ACCEPTED", "ACCEPTED": "PREPARING",
        "PREPARING": "OUT_FOR_DELIVERY", "OUT_FOR_DELIVERY": "DELIVERED"}

def advance_due_orders(db, now=None):
    now = now or utcnow()
    orders = db.scalars(select(Order).where(Order.next_transition_at <= now)
                        .with_for_update(skip_locked=True).limit(100)).all()
    count = 0
    for order in orders:
        while order.next_transition_at is not None and order.next_transition_at <= now:
            due = order.next_transition_at
            next_status = NEXT.get(order.status)
            if next_status is None:
                order.next_transition_at = None
                break
            order.status, order.updated_at = next_status, due
            order.next_transition_at = (None if next_status == "DELIVERED"
                                        else due + timedelta(seconds=settings.ORDER_STEP_SECONDS))
            db.add(OrderEvent(order_id=order.id, status=next_status, occurred_at=due))
            count += 1
    db.commit()
    return count

def tick():
    with SessionLocal() as db:
        advance_due_orders(db)

async def run_simulator(stop: asyncio.Event):
    while not stop.is_set():
        try:
            await run_in_threadpool(tick)
        except Exception:
            logger.exception("Order simulator tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            pass
