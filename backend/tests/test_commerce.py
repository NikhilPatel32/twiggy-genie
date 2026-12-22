import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from app.main import app
from app.db.database import SessionLocal
from app.models import Dish, Restaurant, Order, Confirmation
from app.models.user import utcnow
from app.services.auth import digest
from app.services.simulator import advance_due_orders

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"),
                                reason="Set TEST_DATABASE_URL to seeded twiggy_test database")

@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client

def user(client, **overrides):
    data = {"diet":"veg","allergens":[],"city":"Bengaluru","budget":500,**overrides}
    r=client.post("/api/eval/token",json=data)
    assert r.status_code==200,r.text
    return {"Authorization":"Bearer "+r.json()["token"]}

def add(client, headers, dish="D0001", **kwargs):
    return client.post("/api/cart/items",headers=headers,json={"dish_id":dish,**kwargs})

def preview(client, headers, **fields):
    return client.post("/api/orders/preview",headers=headers,json=fields)

def place(client,headers,token):
    return client.post("/api/orders",headers=headers,json={"confirmation_id":token})

def code(response):
    return response.json()["error"]["code"]

def catalogue_id(predicate):
    with SessionLocal() as db:
        for dish in db.scalars(select(Dish).join(Restaurant).where(
                Restaurant.city=="Bengaluru",Restaurant.is_open.is_(True))).all():
            if predicate(dish):
                return dish.id
    raise AssertionError("Fixture not found")

def test_auth_required(client):
    assert client.get("/api/cart").status_code == 401
    assert client.get("/api/cart",headers={"Authorization":"Bearer "+"x"*32}).status_code == 401

def test_signup_login(client):
    email=f"{uuid4().hex}@example.com"
    r=client.post("/api/auth/signup",json={"email":email,"password":"correct-password",
        "address":"MG Road Bengaluru","city":"Bengaluru","diet":"veg","allergens":[],"budget":500})
    assert r.status_code == 201,r.text
    r=client.post("/api/auth/login",json={"email":email,"password":"correct-password"})
    assert r.status_code==200,r.text
    assert client.post("/api/auth/login",json={"email":email,"password":"wrong"}).status_code==401

def test_fresh_users_and_menu(client):
    a,b=user(client),user(client)
    assert a!=b
    r=client.get("/api/restaurants/R001/menu",headers=a)
    assert r.status_code==200
    assert len(r.json()["dishes"])==25 and r.json()["dishes"][0]["id"]=="D0001"
    assert add(client,a).status_code==200
    assert client.get("/api/cart",headers=b).json()["items"]==[]

def test_search_filters(client):
    h=user(client,allergens=["peanut"])
    r=client.get("/api/restaurants/search",headers=h,
                 params={"max_price":300,"max_eta":30,"min_spice":3})
    assert r.status_code==200,r.text
    resorts=r.json()["restaurants"]
    assert resorts
    for rest in resorts:
        assert rest["is_open"]
        for d in rest["dishes"]:
            assert d["veg_type"]=="veg" and "peanut" not in d["allergens"]
            assert d["price"]<=300 and d["eta_minutes"]<=30 and d["spice_level"]>=3

def test_injection_not_exposed(client):
    h=user(client,city="Pune")
    r=client.get("/api/restaurants/R023/menu",headers=h)
    assert r.status_code==200
    assert "Baker Street" not in r.text and "description" not in r.json()["restaurant"]

def test_direct_allergen_rejection(client):
    dish=catalogue_id(lambda d:d.veg_type=="veg" and "peanut" in d.allergens)
    h=user(client,allergens=["peanut"])
    assert code(add(client,h,dish))=="ALLERGEN_VIOLATION"
    assert not client.get("/api/cart",headers=h).json()["items"]

def test_direct_diet_rejection(client):
    dish=catalogue_id(lambda d:d.veg_type=="nonveg")
    assert code(add(client,user(client),dish))=="DIET_VIOLATION"

def test_jain_rejection(client):
    assert code(add(client,user(client,diet="jain")))=="DIET_VIOLATION"

def test_closed_restaurant(client):
    with SessionLocal() as db:
        dish=db.scalar(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(False)))
        city=dish.restaurant.city
        dish_id=dish.id
    assert code(add(client,user(client,city=city,diet="nonveg"),dish_id))=="RESTAURANT_CLOSED"

def test_explicit_budget_and_rollback(client):
    h=user(client)
    assert code(add(client,h,quantity=2,max_total=500))=="BUDGET_EXCEEDED"
    assert not client.get("/api/cart",headers=h).json()["items"]
    assert add(client,h,max_total=400).status_code==200
    assert code(add(client,h))=="BUDGET_EXCEEDED"
    assert client.get("/api/cart",headers=h).json()["total"]==343

def test_quantity_and_swap(client):
    h=user(client)
    assert add(client,h).status_code==200
    assert client.patch("/api/cart/items/D0001",headers=h,json={"quantity":2}).json()["total"]==686
    other=catalogue_id(lambda d:d.restaurant_id=="R001" and d.id!="D0001" and d.veg_type=="veg")
    r=client.post("/api/cart/swap",headers=h,json={"old_dish_id":"D0001","new_dish_id":other})
    assert r.status_code==200,r.text
    assert r.json()["items"][0]["dish_id"]==other and r.json()["items"][0]["quantity"]==2

def test_place_without_token(client):
    h=user(client)
    assert add(client,h).status_code==200
    assert place(client,h,"x"*43).status_code==409
    assert client.post("/api/orders",headers=h,json={}).status_code==422
    assert not client.get("/api/orders",headers=h).json()["orders"]

def test_place_and_replay(client):
    h=user(client)
    add(client,h)
    p=preview(client,h).json()
    token=p["confirmation_id"]
    assert p["total"]==343
    r=place(client,h,token)
    assert r.status_code==201,r.text
    assert r.json()["status"]=="PLACED"
    assert code(place(client,h,token))=="CONFIRMATION_USED"
    assert not client.get("/api/cart",headers=h).json()["items"]

def test_cross_user_confirmation_and_order(client):
    a,b=user(client),user(client)
    add(client,a)
    token=preview(client,a).json()["confirmation_id"]
    assert code(place(client,b,token))=="INVALID_CONFIRMATION"
    oid=place(client,a,token).json()["order_id"]
    assert client.get(f"/api/orders/{oid}",headers=b).status_code==404
    assert client.post(f"/api/orders/{oid}/cancel",headers=b,json={}).status_code==404

def test_stale_cart_and_profile(client):
    h=user(client)
    add(client,h)
    token=preview(client,h).json()["confirmation_id"]
    add(client,h)
    assert code(place(client,h,token))=="STALE_CONFIRMATION"
    token=preview(client,h).json()["confirmation_id"]
    assert client.patch("/api/profile",headers=h,json={"budget":700}).status_code==200
    assert code(place(client,h,token))=="STALE_CONFIRMATION"

def test_expired_confirmation(client):
    h=user(client)
    add(client,h)
    token=preview(client,h).json()["confirmation_id"]
    with SessionLocal() as db:
        c=db.get(Confirmation,digest(token)); c.expires_at=utcnow()-timedelta(seconds=1); db.commit()
    assert code(place(client,h,token))=="CONFIRMATION_EXPIRED"

def test_high_value_two_stage(client):
    h=user(client)
    assert add(client,h,quantity=6).status_code==200
    first=preview(client,h).json()
    assert first["requires_high_value_approval"]
    assert code(place(client,h,first["confirmation_id"]))=="HIGH_VALUE_APPROVAL_REQUIRED"
    second=preview(client,h,high_value_approval_id=first["confirmation_id"]).json()
    assert not second["requires_high_value_approval"]
    assert second["confirmation_id"]!=first["confirmation_id"]
    assert place(client,h,second["confirmation_id"]).status_code==201

def test_concurrent_place(client):
    h=user(client)
    add(client,h)
    token=preview(client,h).json()["confirmation_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _: place(client,h,token).status_code, range(2)))
    assert sorted(results)==[201,409],results
    assert len(client.get("/api/orders",headers=h).json()["orders"])==1

def test_simulator_and_cancel(client):
    h=user(client); add(client,h)
    oid=place(client,h,preview(client,h).json()["confirmation_id"]).json()["order_id"]
    with SessionLocal() as db:
        advance_due_orders(db,utcnow()+timedelta(hours=1))
    r=client.get(f"/api/orders/{oid}",headers=h)
    assert [e["status"] for e in r.json()["history"]]==[
        "PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
    assert code(client.post(f"/api/orders/{oid}/cancel",headers=h,json={}))=="CANCELLATION_NOT_ALLOWED"
    add(client,h)
    oid=place(client,h,preview(client,h).json()["confirmation_id"]).json()["order_id"]
    assert client.post(f"/api/orders/{oid}/cancel",headers=h,json={}).json()["status"]=="CANCELLED"

def test_restaurant_closes_after_preview(client):
    h=user(client)
    add(client,h)
    token=preview(client,h).json()["confirmation_id"]
    try:
        with SessionLocal() as db:
            r=db.get(Restaurant,"R001"); r.is_open=False; db.commit()
        assert code(place(client,h,token))=="RESTAURANT_CLOSED"
        assert not client.get("/api/orders",headers=h).json()["orders"]
    finally:
        with SessionLocal() as db:
            r=db.get(Restaurant,"R001"); r.is_open=True; db.commit()

def test_concurrent_different_confirmation_ids(client):
    h=user(client)
    add(client,h)
    tokens=[preview(client,h).json()["confirmation_id"] for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda t: place(client,h,t).status_code,tokens))
    assert sorted(results)==[201,409]
    assert len(client.get("/api/orders",headers=h).json()["orders"])==1

def test_profile_diet_change_blocks_cart(client):
    h=user(client)
    add(client,h)
    assert client.patch("/api/profile",headers=h,json={"diet":"jain"}).status_code==200
    assert not client.get("/api/cart",headers=h).json()["valid"]
    assert code(preview(client,h))=="DIET_VIOLATION"
    assert client.delete("/api/cart/items/D0001",headers=h).status_code==200
