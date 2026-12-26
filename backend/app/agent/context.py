"""Conversation scope is separate from authenticated profile and cart state."""
import re
from app.services.search_terms import base_dish_name, name_key
from app.agent.constraints import PREFIX, SUFFIX


NEW_TASK = re.compile(
    r"^(?:(?:ok|okay|please)[, ]+)*(?:recommend|suggest|find|show\s+me|order|get\s+me|"
    r"i\s+want|i(?:'d| would)\s+like)\b", re.I
)
FOLLOW_UP = re.compile(
    r"\b(?:it|that|those|same|instead|another|again|more|less|"
    r"swap|replace|make|option|add)\b", re.I
)
RESET = {"start over", "new search", "reset conversation", "start a new search"}
SOCIAL = {
    "hi": "Hi! I’m Genie, your food assistant. What are you craving?",
    "hello": "Hello! How can I help you today?",
    "hey": "Hey! What would you like to eat?",
    "thanks": "You're welcome!",
    "thank you": "You're welcome!",
    "how are you": "I'm ready to help. How are you doing?",
}
PROFILE_REQUEST = re.compile(
    r"\b(?:change|update|set|edit|switch)\b.{0,45}"
    r"\b(?:diet|preferences?|profile|allerg(?:y|ies|ens)|address)\b"
    r"|\b(?:what is|what's|show|view)\b.{0,30}\b(?:my diet|my profile|my preferences)\b",
    re.I,
)


def reset_task(m, *, keep_exclusions=True):
    # Never discard an explicit allergy exclusion on an inferred new task.
    exclusions = m.get("constraints", {}).get("exclude_allergens", [])
    m.update(constraints={}, suggestions=[], pending=None,
             context_history=[], task_phase="idle", suggestion_quantity=1)
    if keep_exclusions and exclusions:
        m["constraints"]["exclude_allergens"] = list(exclusions)


def sync_context(m, profile, cart):
    version = profile.get("version")
    # Migrate old JSONB rows: preserve actual cart guardrails independently.
    if "cart_constraints" not in m:
        m["cart_constraints"] = dict(m.get("constraints", {})) if cart["items"] else {}
    if m.get("profile_version") != version or "context_history" not in m:
        # New profile is authoritative for browsing, even with an existing cart.
        reset_task(m)
        m["profile_version"] = version

    if not cart["items"]:
        if m.get("had_cart"):
            reset_task(m)
        m["cart_constraints"] = {}

    m["had_cart"] = bool(cart["items"])


def start_task_if_needed(m, message, cart):
    if (
        m.get("task_phase") in {"results", "failed", "cart", "idle"}
        and NEW_TASK.search(message.strip())
        and not FOLLOW_UP.search(message)
        and not any(
            re.sub(r"\s*\([^)]*\)\s*$", "", d["name"]).strip().casefold()
            in message.casefold()
            for d in m.get("suggestions", [])
        )
    ):
        reset_task(m)


# Conservative grounding for the broad category requests seen in live testing.
def broad_category_request(text):
    if not NEW_TASK.search(text.strip()):
        return None
    # Don't discard other constraints or negations from compound requests.
    if re.search(r"\b(?:no|not|without|avoid|except|instead|swap|replace)\b", text, re.I):
        return None
    food = re.sub(
        r"^(?:(?:ok|okay|please)[, ]+)*(?:recommend|suggest|find|show\s+me|order|get\s+me|i\s+want|i(?:'d| would)\s+like)\s+",
        "", text.strip().lower()
    ).strip(" .!?")
    food = re.sub(r"^(?:some|a|an|something)\s+", "", food)
    if food in {"sweet", "sweets", "sweet dish", "sweet dishes", "dessert", "desserts"}:
        return {"query": "dessert", "veg_type": None}
    if re.fullmatch(r"(?:spicy\s+)?chicken(?:\s+(?:related\s+sabji|dish|dishes|food|meal))?", food):
        result = {"query": "chicken", "veg_type": "nonveg"}
        if food.startswith("spicy "):
            result["min_spice"] = 3
        return result
    return None


def general_discovery_request(text, *, allow_reference=False):
    """Recognize explicit delegation of dish choice, not arbitrary food text.

    The planner is still responsible for semantic interpretation. This narrow
    full-phrase backstop recovers unambiguous browse requests from a bad plan
    without stripping named dishes, quantities, negations or other constraints.
    """
    # Only remove syntactically recognized exclusions for classification;
    # merge_text_constraints independently enforces them from the raw text.
    value = name_key(SUFFIX.sub(" ", PREFIX.sub(" ", text)))
    value = re.sub(r"\s+please$", "", value)
    prefix = r"(?:(?:can|could|would) you )?(?:please )?(?:recommend|suggest|find|show)(?: me)? "
    if allow_reference and re.fullmatch(prefix + r"(?:that|anything|something)(?: to me)?", value):
        return {"diet": None, "veg_type": None, "followup": True}
    # An explicit request for any available dish after an unsuccessful search.
    if re.fullmatch(r"any (?:dish(?:es)?|food|meals?|options?) available(?: suggest (?:that|one)(?: to me)?)?", value):
        return {"diet": None, "veg_type": None, "followup": True}
    match = re.fullmatch(
        prefix + r"(?:(?:from|some|any|a|an|the) )?(?:available )?"
        r"(?:(?P<diet>vegetarian|vegtarian|veg|non veg|nonveg|jain) )?"
        r"(?:nice |good )?(?:dish(?:es)?|food|meals?|options?|something|anything)(?: available)?",
        value,
    )
    if not match:
        return None
    diet = match["diet"]
    if diet in {"non veg", "nonveg"}:
        return {"diet": None, "veg_type": "nonveg", "followup": False}
    if diet:
        return {"diet": "jain" if diet == "jain" else "veg", "veg_type": "veg", "followup": False}
    return {"diet": None, "veg_type": None, "followup": False}


def explicit_meal_diet(text):
    value = text.lower()
    if re.search(
        r"\b(?:no|not|without|avoid|don't want|do not want|not looking for)"
        r"\s+(?:any\s+)?non[\s-]?veg(?:etarian)?\b", value
    ):
        return "veg"
    # Do not interpret "non-veg food" as "veg food".
    if re.search(r"\bnon[\s-]?veg(?:etarian)?\b", value):
        return None
    if re.search(r"\b(?:not|no|without)\s+(?:jain|veg|vegetarian)\b", value):
        return None
    if re.search(r"\bjain\s+(?:food|meal|lunch|dinner|breakfast|dish)\b|"
                 r"\b(?:only|strictly)\s+jain\b", value):
        return "jain"
    if re.search(
        r"\b(?:only|strictly|just)\s+(?:veg|vegetarian)\b"
        r"|\b(?:veg|vegetarian)\s+(?:food|meal|lunch|dinner|breakfast|dishes?|options?)\b"
        r"|\b(?:i am|i'm)\s+(?:a\s+)?vegetarian\b", value
    ):
        return "veg"
    return None


def requested_food_type(text):
    # Positive explicit meat-only requests; saved nonveg is permissive.
    value = text.lower()
    if re.search(
        r"\b(?:no|not|without|avoid|don't want|do not want|not looking for)"
        r"\s+(?:any\s+)?non[\s-]?veg(?:etarian)?\b", value
    ) or re.search(r"\bnon[\s-]?veg(?:etarian)?\s+(?:nahi|nahin|not)\b", value):
        return None
    # A self-description is not a demand for meat in the current dish.
    if re.search(r"\b(?:i am|i'm|my diet is)\s+(?:a\s+)?non[\s-]?veg", value):
        return None
    if re.search(r"\bnon[\s-]?veg(?:etarian)?\b", value):
        return "nonveg"
    return None


def generic_nonveg_request(text):
    words = set(re.findall(r"[a-z]+", text.lower()))
    return bool(requested_food_type(text) and words <= {
        "non", "veg", "nonveg", "nonvegetarian", "vegetarian",
        "food", "dish", "dishes", "meal", "meals", "something",
        "please", "find", "recommend", "suggest", "show", "me",
        "i", "want", "order", "get", "some", "a", "for", "any",
        "options", "option", "have", "you", "do",
    })


def profile_reply(profile):
    labels = {"veg": "vegetarian", "nonveg": "non-vegetarian",
              "jain": "Jain", "eggetarian": "eggetarian"}
    return (
        f"Your saved diet is {labels[profile['diet']]}. "
        "To change your saved diet, allergies, address or budget, "
        "open Preferences and save the changes. I cannot edit your profile from chat."
    )


def diverse_candidates(restaurants, constraints, profile, *, old=None, quantity=1, query=None):
    candidates = [
        {**d, "restaurant_name": r["name"]}
        for r in restaurants for d in r["dishes"]
        if d["compatible"] and (old is None or d["id"] != old["dish_id"])
        and (not constraints.get("veg_type") or d["veg_type"] == constraints["veg_type"])
    ]
    candidates.sort(key=lambda d: (
        bool(query) and name_key(base_dish_name(d["name"])) != name_key(query),
        d["price"] * quantity > profile["budget"],
        d["eta_minutes"], -d["rating"], d["price"], d["id"],
    ))
    seen_names = set()
    distinct, duplicates = [], []
    for d in candidates:
        name = re.sub(r"\s*\([^)]*\)\s*$", "", d["name"]).strip().casefold()
        if name in seen_names:
            duplicates.append(d)
        else:
            distinct.append(d)
            seen_names.add(name)
    # If a named dish has no other dish names, prefer another restaurant
    # before presenting multiple variants from one restaurant.
    seen_restaurants = {d["restaurant_id"] for d in distinct}
    other_restaurants, variants = [], []
    for d in duplicates:
        if d["restaurant_id"] in seen_restaurants:
            variants.append(d)
        else:
            other_restaurants.append(d)
            seen_restaurants.add(d["restaurant_id"])
    return distinct + other_restaurants + variants
