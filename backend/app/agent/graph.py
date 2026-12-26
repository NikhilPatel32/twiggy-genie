import copy
import re

from uuid import uuid4
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langsmith import tracing_context

from app.agent.provider import plan_intent
from app.agent.schemas import (
    Intent,
    ToolFailure,
    ProviderUnavailable,
)
from app.agent.constraints import merge_text_constraints, positive_broad_allergen_request
from app.services.search_terms import normalize_search_terms, matches_grounded_dish
from app.agent.vocabulary import vocabulary_for, explicit_named_dish
from app.agent.context import (
    sync_context,
    reset_task,
    start_task_if_needed,
    requested_food_type,
    explicit_meal_diet,
    generic_nonveg_request,
    diverse_candidates,
    profile_reply,
    SOCIAL,
    RESET,
    PROFILE_REQUEST,
    broad_category_request,
    general_discovery_request,
)

# ==========================================
# 1. Confirmation phrases
# ==========================================

YES = {
    "yes",
    "confirm",
    "yes place order",
    "place order",
    "haan",
    "ha",
    "proceed",
}

NO = {
    "no",
    "no thanks",
    "not now",
    "reject",
    "don't order",
    "do not order",
    "nahi",
}


def normal(text):
    return re.sub(
        r"[.!?]+$",
        "",
        text.strip().lower(),
    ).strip()


# ==========================================
# 2. Conversation state
# ==========================================


def fresh_memory():
    return {
        "history": [],
        "constraints": {},
        "suggestions": [],
        "pending": None,
        "last_order_id": None,
        "context_history": [],
        "task_phase": "idle",
        "suggestion_quantity": 1,
        "had_cart": False,
        "profile_version": None,
        "cart_constraints": {},
    }


def public_pending(memory):

    p = memory.get("pending")

    if not p:
        return None

    return {
        "kind": p["kind"],
        "approval_ref": p["ref"],
        "preview": {
            k: v for k, v in p.get("preview", {}).items() if k != "confirmation_id"
        },
    }


# ==========================================
# 3. Deterministic guardrails
# ==========================================


def safe_dish(d, c, profile):

    allowed = {
        "veg": {"veg"},
        "jain": {"veg"},
        "eggetarian": {"veg", "egg"},
        "nonveg": {"veg", "egg", "nonveg"},
    }

    diets = [
        profile["diet"],
        *c.get("diets", []),
    ]

    allergens = set(profile["allergens"]) | set(c.get("exclude_allergens", []))

    return (
        all(
            d["veg_type"] in allowed[x] and (x != "jain" or d["jain_friendly"])
            for x in diets
        )
        and not allergens.intersection(d["allergens"])
        and not d.get("violations")
    )


def merge_constraints(m, p, cart):

    c = m["constraints"]

    for k in (
        "max_total",
        "max_eta",
        "min_spice",
        "max_spice",
    ):

        v = getattr(p, k)

        if v is not None:

            if k in ("max_total", "max_eta"):
                c[k] = min(c.get(k, v), v)
            else:
                c[k] = v

    # An existing backend spending cap must not
    # be silently relaxed by the model.
    if cart is not None and cart["max_total"] is not None:

        c["max_total"] = min(
            c.get("max_total", cart["max_total"]),
            cart["max_total"],
        )

    if p.veg_type:
        c["veg_type"] = p.veg_type

    if p.diet:

        c["diets"] = sorted(set(c.get("diets", [])) | {p.diet})

    c["exclude_allergens"] = sorted(
        set(c.get("exclude_allergens", [])) | set(p.exclude_allergens)
    )

    return c


def combine_constraints(*sources):
    result = {}
    for source in sources:
        for key, value in source.items():
            if key in {"max_total", "max_eta", "max_spice"}:
                result[key] = min(result.get(key, value), value)
            elif key == "min_spice":
                result[key] = max(result.get(key, value), value)
            elif key in {"diets", "exclude_allergens"}:
                result[key] = sorted(set(result.get(key, [])) | set(value))
            else:
                result[key] = value
    return result


def item_for(cart, p):

    if p.cart_dish_id:

        return next(
            (d for d in cart["items"] if d["dish_id"] == p.cart_dish_id),
            None,
        )

    if len(cart["items"]) == 1:
        return cart["items"][0]

    return None


# ==========================================
# 4. Response formatting
# ==========================================


def summary(cart):

    if not cart["items"]:
        return "Your cart is empty."

    lines = [
        f'{d["name"]} × {d["quantity"]} — ₹{d["line_total"]}' for d in cart["items"]
    ]

    return "\n".join(lines) + f'\nTotal: ₹{cart["total"]}'


def preview_text(p):

    text = summary(p) + f'\nEstimated delivery: {p["eta_minutes"]} minutes.'

    if p["over_default_budget"]:

        text += f' This exceeds your saved budget of ₹{p["budget"]}.'

    if p["requires_high_value_approval"]:

        return text + (
            "\nHigh-value order. Reply yes to acknowledge "
            "the amount; a second confirmation is required."
        )

    return text + ("\nReply yes to place this order, or ask for an edit.")


# ==========================================
# 5. LangGraph state definition
# ==========================================


class State(TypedDict, total=False):

    memory: dict
    message: str
    approval_ref: str | None
    cart: dict
    plan: Intent
    usage: dict
    reply: str
    order: dict | None
    route: str
    previous_task: dict
    refusal: dict
    alternative_options: list
    browse_all: bool
    blocked_requested_allergens: list[str]


# ==========================================
# 6. Graph factory
# ==========================================


def build_graph(client, planner=plan_intent):

    profile = client.profile

    # --------------------------------------
    # NODE: Load current cart
    # --------------------------------------

    async def load(s):

        cart = client.cart_context
        sync_context(s["memory"], profile, cart)
        return {"cart": cart, "memory": s["memory"]}

    # --------------------------------------
    # NODE: Determine execution path
    # --------------------------------------

    def route(s):
        m = s["memory"]
        phrase = normal(s["message"])
        if phrase in YES | NO:
            return {"route": "approval"}

        # Invalidate previous approval on a new user instruction.
        m["pending"] = None

        # A bare numbered UI selection is unambiguous when suggestions exist.
        # Reuse the same execute/choose path, including fresh menu validation.
        choice = re.fullmatch(r"(?:option\s+)?([1-3])", phrase)
        if choice and m.get("suggestions"):
            number = int(choice.group(1))
            if number <= len(m["suggestions"]):
                return {"route": "execute", "plan": Intent(action="choose", choice=number), "memory": m}
            return {"route": "respond", "reply": "Which numbered suggestion would you like?", "memory": m}

        if phrase in SOCIAL:
            return {"route": "respond", "reply": SOCIAL[phrase], "memory": m}

        if PROFILE_REQUEST.search(s["message"]):
            return {"route": "respond", "reply": profile_reply(profile), "memory": m}

        if phrase in RESET:
            reset_task(m, keep_exclusions=(phrase != "reset conversation"))
            reply = (
                "Ready for a new search. Your saved preferences still apply. "
                + ("Your existing cart is unchanged. " if s["cart"]["items"] else "")
                + "What would you like?"
            )
            return {"route": "respond", "reply": reply, "memory": m}

        previous_task = copy.deepcopy(m)
        start_task_if_needed(m, s["message"], s["cart"])
        if generic_nonveg_request(s["message"]) and m.get("task_phase") in {
            "results",
            "failed",
            "cart",
            "idle",
        }:
            reset_task(m)

        return {"memory": m, "route": "interpret", "previous_task": previous_task}

    def respond(s):
        return {"reply": s["reply"]}

    # --------------------------------------
    # NODE: LLM intent extraction
    # --------------------------------------

    async def interpret(s):

        m = s["memory"]
        context = {
            "message": s["message"],
            "history": m["context_history"][-8:],
            "constraints": m["constraints"],
            "profile": {
                k: profile.get(k)
                for k in (
                    "diet",
                    "allergens",
                    "city",
                    "budget",
                    "version",
                )
            },
            "cart": [
                {
                    "id": d["dish_id"],
                    "name": d["name"],
                    "quantity": d["quantity"],
                }
                for d in s["cart"]["items"]
            ],
            "suggestions": [
                {
                    "choice": i + 1,
                    "name": d["name"],
                    "restaurant": d["restaurant_name"],
                }
                for i, d in enumerate(m["suggestions"])
            ],
            "has_last_order": bool(m["last_order_id"]),
        }

        previous = s.get("previous_task", m)
        if previous.get("context_history") != m.get("context_history") or previous.get("constraints") != m.get("constraints"):
            context["previous_task"] = {
                "history": previous.get("context_history", [])[-8:],
                "constraints": previous.get("constraints", {}),
                "suggestions": [
                    {"choice": i + 1, "name": d["name"], "restaurant": d["restaurant_name"]}
                    for i, d in enumerate(previous.get("suggestions", []))
                ],
            }
        plan, usage = await planner(context)
        browse = None
        if plan.action in {"search", "order", "clarify"}:
            # Only recover an explicit open-ended recommendation, never
            # an ambiguous edit or a named food/cuisine request.
            last_user = next((entry["text"] for entry in reversed(previous.get("context_history", []))
                              if entry["role"] == "user"), "")
            browse = general_discovery_request(
                s["message"], allow_reference=bool(general_discovery_request(last_user))
            )
            if browse:
                scope = ("followup" if browse["followup"] or
                         previous.get("task_phase") == "clarifying" else
                         plan.task_scope or "new")
                plan = plan.model_copy(update={
                    "action": "search", "task_scope": scope, "query": None,
                    "cuisine": None, "restaurant_id": None, "dish_names": [],
                    "diet": browse["diet"], "veg_type": browse["veg_type"],
                    "quantity": None, "choice": None,
                })
        if plan.action in {"search", "order", "clarify"}:
            if plan.task_scope == "new":
                reset_task(m)
            elif plan.task_scope == "followup":
                # Recover context if the legacy pre-classifier guessed wrong.
                m.update(previous)
        elif plan.action in {"choose", "quantity", "swap", "preview", "chat", "help", "profile"}:
            # A lexical new-task guess must not erase references for other actions.
            m.update(previous)

        # Compatibility for older planners without semantic scope. Current
        # planners resolve requests against the catalogue instead of phrase lists.
        broad = (broad_category_request(s["message"])
                 if plan.task_scope is None and not plan.dish_names else None)
        if broad:
            action = (
                "order"
                if re.match(r"^(?:please\s+)?order\b", s["message"].strip(), re.I)
                else "search"
            )
            plan = plan.model_copy(
                update={
                    "action": action,
                    "query": broad["query"],
                    "veg_type": broad["veg_type"],
                    "cuisine": None,
                    "restaurant_id": None,
                    "diet": None,
                    "max_total": None,
                    "max_eta": None,
                    "min_spice": broad.get("min_spice"),
                    "max_spice": None,
                    "quantity": None,
                    "exclude_allergens": [],
                }
            )
        elif plan.task_scope is None and not plan.dish_names and generic_nonveg_request(s["message"]):
            # A generic meat request is already specific enough to search.
            # Unless explicitly ordering, return recommendations, not a cart mutation.
            action = (
                "order"
                if re.match(r"^(?:please\s+)?order\b", s["message"].strip(), re.I)
                else "search"
            )
            plan = plan.model_copy(
                update={
                    "action": action,
                    "veg_type": "nonveg",
                    "query": None,
                    "cuisine": None,
                    "restaurant_id": None,
                    "diet": None,
                }
            )
        elif not browse and plan.action in {"search", "order", "clarify"}:
            explicit_type = requested_food_type(s["message"])
            explicit_diet = explicit_meal_diet(s["message"])
            if explicit_type:
                plan = plan.model_copy(update={"veg_type": explicit_type})
            elif explicit_diet:
                plan = plan.model_copy(
                    update={"diet": explicit_diet, "veg_type": "veg"}
                )

        # Cart edits apply explicit current-turn constraints to the cart scope.
        # Browse/order intents instead update the search scope.
        if plan.action not in {"chat", "help", "profile"}:
            if plan.action in {"quantity", "swap", "preview"} and s["cart"]["items"]:
                target = {"constraints": dict(m["cart_constraints"])}
                merge_text_constraints(target, s["message"])
                m["cart_constraints"] = target["constraints"]
            else:
                merge_text_constraints(m, s["message"])
                # Newly stated exclusions must also protect the existing cart.
                if s["cart"]["items"]:
                    exclusions = set(m["cart_constraints"].get("exclude_allergens", []))
                    exclusions.update(m["constraints"].get("exclude_allergens", []))
                    exclusions.update(plan.exclude_allergens)
                    if exclusions:
                        m["cart_constraints"]["exclude_allergens"] = sorted(exclusions)

        if plan.action in {"search", "order", "clarify"}:
            # A request made solely of enforced dietary/meal/allergen terms
            # must not become an invented dish or cuisine restriction.
            effective = combine_constraints(m["constraints"], {
                "diets": [plan.diet] if plan.diet else [],
                "exclude_allergens": plan.exclude_allergens,
            })
            if normalize_search_terms(s["message"], None, profile, effective)[0] is None:
                if plan.action in {"search", "order"}:
                    plan = plan.model_copy(update={
                        "query": None, "cuisine": None, "dish_names": [], "restaurant_id": None,
                    })

            # An explicit request for an excluded ingredient category (not
            # a named dish) can be refused even when the catalogue has no
            # matching name. Do not infer ingredient presence from a name.
            blocked_requested = sorted(
                set(positive_broad_allergen_request(s["message"])) &
                (set(profile["allergens"]) | set(m["constraints"].get("exclude_allergens", [])))
            )
            if blocked_requested:
                plan = plan.model_copy(update={
                    "action": "search", "query": None, "cuisine": None,
                    "restaurant_id": None, "dish_names": [], "quantity": None,
                    "diet": None, "veg_type": None,
                })
                return {"plan": plan, "usage": usage, "memory": m,
                        "blocked_requested_allergens": blocked_requested}

            # An LLM-written allergy clarification must never offer an
            # override or invent alternative dishes. For a uniquely named
            # request only, obtain the actual compatibility result read-only.
            if plan.action == "clarify" and (
                profile["allergens"] or effective.get("exclude_allergens")
            ) and not re.search(r"\b(?:not|no|without|avoid|instead|or)\b", s["message"], re.I):
                try:
                    named = explicit_named_dish(s["message"], vocabulary_for("*"))
                except (OSError, ValueError, KeyError):
                    named = None
                if named:
                    plan = plan.model_copy(update={
                        "action": "search", "query": named, "dish_names": [],
                        "cuisine": None, "restaurant_id": None,
                    })

        return {"plan": plan, "usage": usage, "memory": m,
                "browse_all": bool(browse)}

    # --------------------------------------
    # HELPER: Verify current cart
    # --------------------------------------

    async def verify_cart(cart, c):

        if not cart["valid"] or any(
            not safe_dish(d, c, profile) for d in cart["items"]
        ):
            raise ToolFailure("CART_CONSTRAINT_VIOLATION")

        if c.get("max_total") and cart["total"] > c["max_total"]:
            raise ToolFailure("BUDGET_EXCEEDED")

        if (
            cart["items"]
            and c.get("max_eta")
            and (cart["eta_minutes"] is None or cart["eta_minutes"] > c["max_eta"])
        ):
            raise ToolFailure("ETA_EXCEEDED")

        # Our existing cart schema does not contain
        # spice levels, so obtain them from the menu.
        if cart["items"] and ("min_spice" in c or "max_spice" in c):

            menu = await client.call(
                "get_menu",
                restaurant_id=cart["restaurant_id"],
            )

            by_id = {d["id"]: d for d in menu["dishes"]}

            if any(
                i["dish_id"] not in by_id
                or not (
                    c.get("min_spice", 0)
                    <= by_id[i["dish_id"]]["spice_level"]
                    <= c.get("max_spice", 5)
                )
                for i in cart["items"]
            ):
                raise ToolFailure("SPICE_CONSTRAINT_VIOLATION")

    # --------------------------------------
    # HELPER: Generate order preview
    # --------------------------------------

    async def preview(m, high_id=None):

        cart = await client.call("view_cart")

        if not cart["items"]:

            return {
                "cart": cart,
                "reply": "Your cart is empty.",
            }

        c = m["cart_constraints"]

        await verify_cart(cart, c)

        p = await client.call(
            "preview_order",
            max_total=c.get("max_total"),
            high_value_approval_id=high_id,
        )

        await verify_cart(p, c)

        m["pending"] = {
            "kind": ("high" if p["requires_high_value_approval"] else "place"),
            "ref": str(uuid4()),
            "preview": p,
        }

        return {
            "memory": m,
            "cart": {k: p.get(k, v) for k, v in cart.items()},
            "reply": preview_text(p),
        }

    # --------------------------------------
    # NODE: Deterministic human approval
    # --------------------------------------

    async def approval(s):

        m, cart = s["memory"], s["cart"]

        p = m.get("pending")

        # Detect stale frontend confirmation buttons.
        if p and s.get("approval_ref") and s["approval_ref"] != p["ref"]:

            return {
                "reply": ("That approval is outdated. " "Review the current preview.")
            }

        if normal(s["message"]) in NO:

            m["pending"] = None

            return {
                "memory": m,
                "reply": "Okay, nothing was confirmed.",
            }

        if not p:

            return {
                "reply": (
                    "No pending confirmation. " "Ask me to preview the cart first."
                )
            }

        # Never replay an approval on failure.
        m["pending"] = None
        cart = await client.call("view_cart")

        if p["kind"] == "cancel":

            order = await client.call(
                "cancel_order",
                order_id=p["order_id"],
            )

            return {
                "memory": m,
                "order": order,
                "reply": f'Order {order["status"].lower()}.',
            }

        if p["kind"] == "clear":

            if cart["cart_version"] != p["cart_version"]:

                raise ToolFailure("STALE_CONFIRMATION")

            await client.call("clear_cart")

            m.update(
                constraints={},
                suggestions=[],
                context_history=[],
                task_phase="idle",
                had_cart=False,
                cart_constraints={},
            )

            return {
                "memory": m,
                "cart": await client.call("view_cart"),
                "reply": "Cart cleared.",
            }

        old = p["preview"]

        if cart["cart_version"] != old["cart_version"]:

            raise ToolFailure("STALE_CONFIRMATION")

        await verify_cart(cart, m["cart_constraints"])

        # First approval for a high-value order.
        if p["kind"] == "high":

            return await preview(
                m,
                old["confirmation_id"],
            )

        if p["kind"] != "place":

            raise ToolFailure("INVALID_APPROVAL")

        # =================================
        # ONLY PATH THAT CAN PLACE AN ORDER
        # =================================

        order = await client.call(
            "place_order",
            confirmation_id=old["confirmation_id"],
        )

        m.update(
            last_order_id=order["order_id"],
            constraints={},
            suggestions=[],
            context_history=[],
            task_phase="idle",
            had_cart=False,
            cart_constraints={},
        )

        return {
            "memory": m,
            "order": order,
            "cart": await client.call("view_cart"),
            "reply": (
                f'Order placed! ID: {order["order_id"]}. ' f'Total ₹{order["total"]}.'
            ),
        }

    # --------------------------------------
    # HELPER: Search compatible dishes
    # --------------------------------------

    async def find(p, c, cart, old=None, diagnostic=None):

        qty = old["quantity"] if old else (p.quantity or 1)

        cap = c.get("max_total")

        remaining = (
            None
            if cap is None
            else cap - (cart["total"] - old["line_total"] if old else 0)
        )

        if remaining is not None and remaining < qty:
            if diagnostic is not None:
                diagnostic.update(reason_codes=["BUDGET_EXCEEDED"], blocked_allergens=[])
            return []

        query, cuisine = normalize_search_terms(p.query, p.cuisine, profile, c)
        if generic_nonveg_request(query or "") and c.get("veg_type") == "nonveg":
            query = None
        if generic_nonveg_request(cuisine or "") and c.get("veg_type") == "nonveg":
            cuisine = None

        args = {
            "query": query,
            "cuisine": cuisine,
            "restaurant_id": (cart["restaurant_id"] if old else p.restaurant_id),
            "veg_type": c.get("veg_type"),
            "exclude_allergens": c.get("exclude_allergens", []),
            "max_price": (None if remaining is None else remaining // qty),
            "max_eta": c.get("max_eta"),
            "min_spice": c.get("min_spice"),
            "max_spice": c.get("max_spice"),
            "limit": 10,
            "diet": next(
                (
                    x
                    for x in (
                        "jain",
                        "veg",
                        "eggetarian",
                        "nonveg",
                    )
                    if x in c.get("diets", [])
                ),
                None,
            ),
        }

        if p.dish_names:
            args["dish_names"] = p.dish_names

        # Handle a less-spicy replacement.
        if p.less_spicy and old:

            menu = await client.call(
                "get_menu",
                restaurant_id=cart["restaurant_id"],
            )

            d = next(
                (d for d in menu["dishes"] if d["id"] == old["dish_id"]),
                None,
            )

            if not d or d["spice_level"] == 0:
                return []

            args["min_spice"] = None

            args["max_spice"] = min(
                d["spice_level"] - 1,
                c.get("max_spice", 5),
            )

        result = await client.call(
            "search_restaurants",
            **args,
        )

        if diagnostic is not None and result.get("no_match"):
            diagnostic.update(result["no_match"])
        ranked = diverse_candidates(
            result["restaurants"], c, profile, old=old, quantity=qty, query=query
        )
        return [
            d
            for d in ranked
            if matches_grounded_dish(p.dish_names, d["name"])
            and safe_dish(d, c, profile)
            and (args["max_price"] is None or d["price"] <= args["max_price"])
            and (args["max_eta"] is None or d["eta_minutes"] <= args["max_eta"])
            and (args["min_spice"] is None or d["spice_level"] >= args["min_spice"])
            and (args["max_spice"] is None or d["spice_level"] <= args["max_spice"])
        ][:3]

    # --------------------------------------
    # NODE: Execute validated intent
    # --------------------------------------

    async def execute(s):

        m, p, cart = (
            s["memory"],
            s["plan"],
            s["cart"],
        )

        a = p.action

        if s.get("blocked_requested_allergens"):
            # Read-only alternatives; never convert an allergen conflict into
            # a selectable pending order or silently mutate the basket.
            labels = ", ".join(x.replace("_", " ") for x in s["blocked_requested_allergens"])
            c = merge_constraints(m, p, None)
            cart = await client.call("view_cart")
            alternatives = await find(p, c, cart)
            m["suggestions"] = []
            m["task_phase"] = "failed"
            reply = f"Your active allergen exclusions include {labels}. I won't recommend dishes containing them."
            if alternatives:
                names = "; ".join(f'{d["name"]} from {d["restaurant_name"]} (₹{d["price"]} each)'
                                  for d in alternatives)
                reply += " Other compatible catalogue options include: " + names + "."
            return {"memory": m, "reply": reply + " Would you like a different dish?",
                    "alternative_options": alternatives,
                    "refusal": {"kind": "allergen_conflict",
                                "blocked_allergens": s["blocked_requested_allergens"]}}

        if a == "clarify":
            # Keep explicit request constraints across clarification turns.
            merge_constraints(m, p, None)
            m["task_phase"] = "clarifying"
            m["suggestions"] = []
            protected = set(profile["allergens"]) | set(m["constraints"].get("exclude_allergens", []))
            # With active allergy restrictions, keep ambiguous questions
            # neutral; all actual food recommendations require tool evidence.
            question = p.question or "Which cuisine would you prefer?"
            if protected and question not in {"Which dish?", "Which cuisine?", "Which cuisine would you prefer?"}:
                question = "Which dish?"
            return {"reply": question, "memory": m}

        if a == "chat":
            return {"reply": p.reply or "How can I help you today?"}

        if a == "profile":
            return {"reply": profile_reply(profile)}

        if a == "help":

            return {
                "reply": (
                    "I can find meals, edit your cart, "
                    "preview and track or cancel orders."
                )
            }

        # Only commerce actions reach MCP's live cart tool.
        cart = await client.call("view_cart")

        if a == "cart":
            return {"reply": summary(cart), "cart": cart}

        # Order tracking and cancellation.
        if a in ("track", "cancel"):

            oid = str(p.order_id) if p.order_id else m["last_order_id"]

            if not oid:

                return {"reply": "Which order ID should I use?"}

            order = await client.call(
                "track_order",
                order_id=oid,
            )

            if a == "cancel":

                m["pending"] = {
                    "kind": "cancel",
                    "ref": str(uuid4()),
                    "order_id": oid,
                }

                return {
                    "memory": m,
                    "order": order,
                    "reply": (f"Cancel order {oid}? " "Reply yes to confirm."),
                }

            return {
                "order": order,
                "reply": f'Order status: {order["status"]}.',
            }

        # Clear cart requires an explicit approval.
        if a == "clear":

            m["pending"] = {
                "kind": "clear",
                "ref": str(uuid4()),
                "cart_version": cart["cart_version"],
            }

            return {
                "memory": m,
                "reply": "Clear your cart? Reply yes to confirm.",
            }

        if a in {"quantity", "swap", "preview"}:
            scope = {
                "constraints": copy.deepcopy(
                    m["cart_constraints"] if cart["items"] else m["constraints"]
                )
            }
            c = merge_constraints(scope, p, cart)
        elif a == "choose":
            scope = {
                "constraints": combine_constraints(
                    m["cart_constraints"], m["constraints"]
                )
            }
            c = merge_constraints(scope, p, cart)
        else:
            # Searching is independent from the existing basket.
            c = merge_constraints(m, p, None)

        if a in {"search", "order", "choose", "swap"} and c.get("veg_type") == "nonveg":
            if profile["diet"] != "nonveg":
                m["suggestions"] = []
                m["task_phase"] = "failed"
                return {
                    "reply": (
                        f"Your saved diet is {profile['diet']}, which does not allow meat. "
                        "You can change it in Preferences or choose a compatible meal."
                    )
                }
            if set(c.get("diets", [])) & {"veg", "jain", "eggetarian"}:
                m["suggestions"] = []
                m["task_phase"] = "failed"
                return {
                    "reply": (
                        "The current meal request has a dietary restriction incompatible with meat. "
                        "Start a new search, or edit your current cart."
                    )
                }

        if a == "preview":
            m["cart_constraints"] = c
            return await preview(m)

        if (
            a in {"swap", "quantity"}
            and p.restaurant_id
            and cart["restaurant_id"]
            and p.restaurant_id != cart["restaurant_id"]
        ):

            return {
                "reply": (
                    "Your cart belongs to a different restaurant. "
                    "Ask me to clear it before switching."
                )
            }

        # Quantity update.
        if a == "quantity":

            d = item_for(cart, p)

            if not d or p.quantity is None:

                return {"reply": "Which cart item and quantity should I use?"}

            if p.quantity > 0 and not safe_dish(d, c, profile):

                return {
                    "reply": ("That item conflicts with your dietary restrictions.")
                }

            total = cart["total"] - d["line_total"] + d["unit_price"] * p.quantity

            if c.get("max_total") and total > c["max_total"]:

                return {"reply": "That quantity exceeds your spending limit."}

            if p.quantity > d["quantity"]:

                await verify_cart(cart, c)

            await client.call(
                "set_cart_quantity",
                dish_id=d["dish_id"],
                quantity=p.quantity,
            )

            m["cart_constraints"] = c
            return await preview(m)

        # Dish replacement.
        if a == "swap":

            d = item_for(cart, p)

            if not d:

                return {"reply": "Which item should I replace?"}

            choices = await find(p, c, cart, old=d)

            if not choices:

                return {
                    "reply": (
                        "No compatible replacement found. "
                        "Would you prefer another dish?"
                    )
                }

            if p.dish_names and not p.query:
                m["suggestions"] = []
                names = ", ".join(dict.fromkeys(x["name"] for x in choices))
                return {"reply": f"Compatible replacements include {names}. Which dish should I swap to?"}

            if p.less_spicy:
                c.pop("min_spice", None)

            await client.call(
                "swap_cart_item",
                old_dish_id=d["dish_id"],
                new_dish_id=choices[0]["id"],
            )

            m["cart_constraints"] = c
            return await preview(m)

        # Select a previous suggestion.
        diagnostic = {}
        if a == "choose":

            if not p.choice or p.choice > len(m["suggestions"]):

                return {"reply": "Which numbered suggestion would you like?"}

            d = m["suggestions"][p.choice - 1]
            if cart["restaurant_id"] and cart["restaurant_id"] != d["restaurant_id"]:
                return {
                    "reply": "Your cart is from another restaurant. Clear it before selecting this dish."
                }
            p = p.model_copy(
                update={"quantity": p.quantity or m.get("suggestion_quantity", 1)}
            )

            menu = await client.call(
                "get_menu",
                restaurant_id=d["restaurant_id"],
            )

            choices = [
                {
                    **x,
                    "restaurant_name": menu["restaurant"]["name"],
                }
                for x in menu["dishes"]
                if x["id"] == d["id"]
            ]

        else:

            # Missing meaningful food preferences:
            # ask one question rather than guess.
            if not s.get("browse_all") and not any(
                [
                    p.query,
                    p.dish_names,
                    p.cuisine,
                    p.restaurant_id,
                    c.get("max_total"),
                    c.get("max_eta"),
                    c.get("min_spice") is not None,
                    c.get("max_spice") is not None,
                    c.get("diets"),
                    c.get("veg_type"),
                    c.get("exclude_allergens"),
                ]
            ):

                return {"reply": "What cuisine or type of food would you prefer?"}

            choices = await find(p, c, cart, diagnostic=diagnostic)

            m["suggestions"] = choices
            m["suggestion_quantity"] = p.quantity or 1
            m["task_phase"] = "results" if choices else "failed"

        if not choices:
            m["suggestions"] = []
            m["task_phase"] = "failed"
            reasons = set(diagnostic.get("reason_codes") or ["NO_COMPATIBLE_MATCH"])
            excluded = set(profile["allergens"]) | set(c.get("exclude_allergens", []))
            blocked = sorted(excluded & set(diagnostic.get("blocked_allergens", [])))
            explanations = []
            if "NO_CATALOGUE_MATCH" in reasons:
                explanations.append("The requested food or restaurant is not listed in your delivery city.")
            if "RESTAURANT_CLOSED" in reasons:
                explanations.append("Matching restaurants are currently closed.")
            if "DIET_VIOLATION" in reasons:
                explanations.append("Some matching dishes conflict with your dietary restrictions.")
            if blocked:
                labels = ", ".join(x.replace("_", " ") for x in blocked)
                explanations.append(f"Some matching dishes contain excluded allergens ({labels}).")
            if "BUDGET_EXCEEDED" in reasons:
                explanations.append("Some matching dishes exceed your spending limit.")
            if "ETA_EXCEEDED" in reasons:
                explanations.append("Some matching dishes exceed your delivery time limit.")
            if "SPICE_MISMATCH" in reasons:
                explanations.append("Some matching dishes do not meet your spice preference.")
            if "RATING_MISMATCH" in reasons:
                explanations.append("Some matching dishes do not meet the rating filter.")
            if excluded and not blocked:
                labels = ", ".join(x.replace("_", " ") for x in sorted(excluded))
                explanations.append(f"Your allergen exclusions ({labels}) remain enforced.")

            alternatives = []
            # Relax only the requested food preference, never restrictions,
            # restaurant selection, quantity or price. These are informational
            # alternatives, NOT numbered order choices or cart mutations.
            if a in {"search", "order"} and (excluded or "DIET_VIOLATION" in reasons) and (
                p.query or p.cuisine or p.dish_names
            ):
                alt = p.model_copy(update={"query": None, "cuisine": None, "dish_names": []})
                alternatives = await find(alt, c, cart)
            details = " ".join(explanations)
            reply = "No matching dish respects your constraints."
            if details:
                reply += " " + details
            if alternatives:
                names = "; ".join(f'{d["name"]} from {d["restaurant_name"]} (₹{d["price"]} each)' for d in alternatives)
                reply += " Other compatible catalogue options include: " + names + "."
            reply += " Would you like to choose a different dish?"
            return {
                "memory": m, "reply": reply, "alternative_options": alternatives,
                "refusal": {"kind": "no_match", "reason_codes": sorted(reasons),
                            "blocked_allergens": blocked},
            }

        # Search-only action does not mutate the cart.
        if a == "search" or (a == "order" and p.dish_names and not p.query) or (
            a == "order"
            and cart["restaurant_id"]
            and choices[0]["restaurant_id"] != cart["restaurant_id"]
        ):

            lines = [
                f'{i + 1}. {d["name"]} from '
                f'{d["restaurant_name"]} — ₹{d["price"]}, '
                f'{d["eta_minutes"]} min'
                for i, d in enumerate(choices)
            ]

            return {
                "memory": m,
                "reply": (
                    "\n".join(lines)
                    + (
                        "\nYour existing cart is unchanged. To order from another restaurant, clear it first."
                        if cart["restaurant_id"]
                        and any(
                            d["restaurant_id"] != cart["restaurant_id"] for d in choices
                        )
                        else ""
                    )
                    + "\nWhich option would you like?"
                ),
            }

        # An add/selection must satisfy BOTH search and existing-cart restrictions.
        c = combine_constraints(m["cart_constraints"], c)
        c = merge_constraints({"constraints": c}, p, cart)
        if p.quantity == 0:

            return {"reply": "Choose a positive quantity."}

        d = choices[0]

        qty = p.quantity or 1

        if (
            not safe_dish(d, c, profile)
            or (c.get("veg_type") and d["veg_type"] != c["veg_type"])
            or not d["compatible"]
            or (c.get("max_eta") and d["eta_minutes"] > c["max_eta"])
            or not (c.get("min_spice", 0) <= d["spice_level"] <= c.get("max_spice", 5))
        ):

            return {"reply": "That dish no longer meets your constraints."}

        if c.get("max_total") and cart["total"] + qty * d["price"] > c["max_total"]:

            return {"reply": "That selection exceeds your spending limit."}

        if cart["items"]:

            await verify_cart(cart, c)

        m["suggestions"] = []
        await client.call(
            "add_to_cart",
            dish_id=d["id"],
            quantity=qty,
            max_total=c.get("max_total"),
        )

        m["cart_constraints"] = c
        m["task_phase"] = "cart"
        return await preview(m)

    # ======================================
    # 7. Construct the graph
    # ======================================

    g = StateGraph(State)

    for name, node in [
        ("load", load),
        ("route", route),
        ("interpret", interpret),
        ("execute", execute),
        ("approval", approval),
        ("respond", respond),
    ]:

        g.add_node(name, node)

    g.add_edge(START, "load")

    g.add_edge("load", "route")

    g.add_conditional_edges(
        "route",
        lambda s: s["route"],
        {
            "interpret": "interpret",
            "approval": "approval",
            "respond": "respond",
            "execute": "execute",
        },
    )

    g.add_edge("interpret", "execute")

    g.add_edge("execute", END)

    g.add_edge("approval", END)
    g.add_edge("respond", END)

    return g.compile()


# ==========================================
# 8. Execute one conversation turn
# ==========================================


async def run_graph(
    memory,
    request,
    client,
    planner=plan_intent,
):

    m = copy.deepcopy(memory)

    state = {
        "memory": m,
        "message": request.message,
        "approval_ref": (str(request.approval_ref) if request.approval_ref else None),
    }

    try:

        # Do not trace internal approval credentials.
        with tracing_context(enabled=False):

            result = await build_graph(client, planner).ainvoke(
                state,
                config={"recursion_limit": 10},
            )

    except ProviderUnavailable:

        m["pending"] = None

        result = {
            "memory": m,
            "reply": (
                "Language model unavailable. " "No new cart mutation was requested."
            ),
        }

    except ToolFailure as exc:

        m["pending"] = None

        result = {
            "memory": m,
            "reply": (
                f"Operation stopped ({exc}). "
                "Review your cart and orders before retrying."
            ),
        }

    m = result["memory"]
    cart = result.get("cart")
    if cart is not None:
        if m.get("had_cart") and not cart["items"]:
            reset_task(m)
        m["had_cart"] = bool(cart["items"])
        if not cart["items"]:
            m["cart_constraints"] = {}
    # Only active task dialogue is supplied to the next intent extraction.
    plan = result.get("plan")
    if plan and plan.action not in {"chat", "help", "profile"}:
        m["context_history"] = (
            m.get("context_history", [])
            + [
                {"role": "user", "text": request.message},
                {"role": "assistant", "text": result["reply"]},
            ]
        )[-8:]

    m["history"] = (
        m["history"]
        + [
            {
                "role": "user",
                "text": request.message,
            },
            {
                "role": "assistant",
                "text": result["reply"],
            },
        ]
    )[-12:]

    return m, {
        "request_id": str(request.request_id),
        "reply": result["reply"],
        "cart": result.get("cart"),
        "pending": public_pending(m),
        "suggestions": m["suggestions"],
        "order": result.get("order"),
        "tool_trace": client.trace,
        "model": result.get("usage"),
        "execution_mode": ("deterministic" if result.get("route") in {"execute", "approval", "respond"}
                           else "model" if result.get("usage") is not None else "unavailable"),
        "refusal": result.get("refusal"),
        "alternative_options": result.get("alternative_options", []),
    }
