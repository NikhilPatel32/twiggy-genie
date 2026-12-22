import math
import logging
import httpx
from app.config import settings
from app.errors import CommerceError

logger = logging.getLogger(__name__)
# Deterministic approximate delivery locations for city-only test profiles.
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}

def resolve_address(city: str, address: str, *, evaluation: bool = False):
    if evaluation or not settings.GOOGLE_GEOCODING_ENABLED:
        return (*CITY_CENTRES[city], "city_centre")
    try:
        response = httpx.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params={"address": f"{address}, {city}, India", "key": settings.GOOGLE_MAPS_API_KEY,
                    "components": "country:IN"}, timeout=5,
        )
        response.raise_for_status()
        data = response.json()
        if data.get("status") != "OK":
            raise CommerceError("ADDRESS_NOT_RESOLVED", "Address could not be resolved; check it or try again.", 422)
        aliases = {"Bengaluru": {"bengaluru", "bangalore"}, "Delhi": {"delhi", "new delhi"}}
        for result in data.get("results", []):
            if result.get("partial_match"):
                continue
            components = result["address_components"]
            localities = {c["long_name"].lower() for c in components
                          if {"locality", "administrative_area_level_2", "administrative_area_level_1"} & set(c["types"])}
            if not (localities & aliases.get(city, {city.lower()})):
                continue
            geometry = result["geometry"]
            if geometry.get("location_type") == "APPROXIMATE":
                continue
            loc = geometry["location"]
            return float(loc["lat"]), float(loc["lng"]), "google_geocoding"
        raise CommerceError("ADDRESS_CITY_MISMATCH", "Enter a more specific address in your selected city.", 422)
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        # Never log the full HTTP request: its query contains the API key.
        raise CommerceError("GEOCODING_UNAVAILABLE", "Address lookup is unavailable. Try again.", 503) from None

def haversine_km(lat1, lng1, lat2, lng2):
    a, b = math.radians(lat1), math.radians(lat2)
    dlat, dlng = b - a, math.radians(lng2 - lng1)
    h = math.sin(dlat / 2)**2 + math.cos(a)*math.cos(b)*math.sin(dlng / 2)**2
    return 6371 * 2 * math.asin(math.sqrt(min(1.0, max(0.0, h))))

def travel_times(restaurants, profile):
    restaurants = list(restaurants)
    times = {r.id: (max(1, math.ceil(haversine_km(r.lat, r.lng, profile.lat, profile.lng)
                                   / settings.DEFAULT_DELIVERY_SPEED_KMPH * 60)), "haversine")
             for r in restaurants}
    # Test profiles and approximate addresses use deterministic offline ETA.
    if not restaurants or profile.location_source != "google_geocoding" or not settings.GOOGLE_ROUTES_ENABLED:
        return times
    def waypoint(lat, lng):
        return {"waypoint": {"location": {"latLng": {"latitude": lat, "longitude": lng}}}}
    try:
        response = httpx.post(
            "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix",
            headers={"X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY,
                     "X-Goog-FieldMask": "originIndex,destinationIndex,status,condition,duration"},
            json={"origins": [waypoint(r.lat, r.lng) for r in restaurants],
                  "destinations": [waypoint(profile.lat, profile.lng)],
                  "travelMode": "DRIVE", "routingPreference": "TRAFFIC_AWARE"},
            timeout=5,
        )
        response.raise_for_status()
        for entry in response.json():
            idx = entry.get("originIndex", 0)
            if (entry.get("condition") == "ROUTE_EXISTS" and entry.get("status", {}).get("code", 0) == 0
                and 0 <= idx < len(restaurants)):
                seconds = float(entry["duration"].removesuffix("s"))
                times[restaurants[idx].id] = (max(1, math.ceil(seconds / 60)), "google_routes")
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        logger.warning("Route matrix unavailable; using approximate distance estimates.")
    return times
