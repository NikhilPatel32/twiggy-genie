from types import SimpleNamespace
import pytest
from app.services.policy import diet_ok, violations
from app.services.location import haversine_km, CITY_CENTRES
from app.schemas import normalize_allergens

@pytest.mark.parametrize("diet,veg,jain,allowed", [
    ("veg","veg",False,True), ("veg","egg",False,False), ("veg","nonveg",False,False),
    ("jain","veg",True,True), ("jain","veg",False,False), ("jain","egg",True,False),
    ("eggetarian","egg",False,True), ("eggetarian","nonveg",False,False),
    ("nonveg","nonveg",False,True),
])
def test_diet_compatibility(diet,veg,jain,allowed):
    assert diet_ok(SimpleNamespace(veg_type=veg,jain_friendly=jain),diet) == allowed

def test_allergen_and_diet_intersection():
    dish = SimpleNamespace(veg_type="veg",jain_friendly=False,allergens=["peanut"])
    p = SimpleNamespace(diet="veg",allergens=["peanut"])
    assert "ALLERGEN_VIOLATION" in violations(dish,p)
    assert "DIET_VIOLATION" in violations(dish,p,diet="jain")

def test_normalization():
    assert normalize_allergens(["Peanuts","tree nuts","peanut"]) == ["peanut","tree_nut"]
    assert normalize_allergens(["nuts"]) == ["peanut","tree_nut"]
    with pytest.raises(ValueError):
        normalize_allergens(["unrecognized"])

def test_haversine():
    a,b = CITY_CENTRES["Bengaluru"], CITY_CENTRES["Chennai"]
    assert haversine_km(*a,*a) == 0
    assert 250 < haversine_km(*a,*b) < 350

def test_geocoding_and_route_matrix(monkeypatch):
    from app.services import location
    from app.config import settings
    monkeypatch.setattr(settings, "GOOGLE_GEOCODING_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_ROUTES_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "mock-key")
    class Response:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            pass
        def json(self):
            return self.payload
    monkeypatch.setattr(location.httpx, "get", lambda *args, **kwargs: Response({
        "status": "OK", "results": [{
           "address_components": [{"long_name":"Bengaluru","types":["locality"]}],
           "geometry":{"location_type":"ROOFTOP","location":{"lat":12.97,"lng":77.59}}
        }]}))
    lat,lng,source=location.resolve_address("Bengaluru","MG Road")
    assert (lat,lng,source)==(12.97,77.59,"google_geocoding")
    p=SimpleNamespace(lat=lat,lng=lng,location_source=source)
    r=SimpleNamespace(id="R001",lat=13.04,lng=77.61)
    monkeypatch.setattr(location.httpx,"post",lambda *args,**kwargs: Response([
        {"originIndex":0,"condition":"ROUTE_EXISTS","duration":"601s","status":{}}]))
    assert location.travel_times([r],p)=={"R001":(11,"google_routes")}

def test_routes_fallback(monkeypatch):
    import httpx
    from app.services import location
    from app.config import settings
    monkeypatch.setattr(settings,"GOOGLE_ROUTES_ENABLED",True)
    monkeypatch.setattr(settings,"GOOGLE_MAPS_API_KEY","mock-key")
    def offline(*args,**kwargs):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(location.httpx,"post",offline)
    p=SimpleNamespace(lat=12.97,lng=77.59,location_source="google_geocoding")
    r=SimpleNamespace(id="R001",lat=13.04,lng=77.61)
    minutes,source=location.travel_times([r],p)["R001"]
    assert minutes>0 and source=="haversine"
