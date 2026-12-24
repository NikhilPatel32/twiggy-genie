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
from app.agent.provider import plan_intent
from app.agent.constraints import merge_text_constraints
from app.services.search_terms import normalize_search_terms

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
    if cart["max_total"] is not None:

        c["max_total"] = min(
            c.get("max_total", cart["max_total"]),
            cart["max_total"],
        )

    if p.diet:

        c["diets"] = sorted(set(c.get("diets", [])) | {p.diet})

    c["exclude_allergens"] = sorted(
        set(c.get("exclude_allergens", [])) | set(p.exclude_allergens)
    )

    return c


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


# ==========================================
# 6. Graph factory
# ==========================================


def build_graph(client, planner=plan_intent):

    profile = client.profile

    # --------------------------------------
    # NODE: Load current cart
    # --------------------------------------

    async def load(s):

        return {"cart": await client.call("view_cart")}

    # --------------------------------------
    # NODE: Determine execution path
    # --------------------------------------

    def route(s):

        if normal(s["message"]) in YES | NO:

            return {"route": "approval"}

        # A new instruction invalidates
        # the previous conversational approval.
        s["memory"]["pending"] = None

        return {
            "memory": s["memory"],
            "route": "interpret",
        }

    # --------------------------------------
    # NODE: LLM intent extraction
    # --------------------------------------

    async def interpret(s):

        m = s["memory"]
        # Capture common explicit safety constraints before the LLM,
        # including turns where the planner asks for clarification.
        merge_text_constraints(m, s["message"])

        context = {
            "message": s["message"],
            "history": m["history"][-8:],
            "constraints": m["constraints"],
            "profile": {
                k: profile[k]
                for k in (
                    "diet",
                    "allergens",
                    "city",
                    "budget",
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

        plan, usage = await planner(context)

        return {
            "plan": plan,
            "usage": usage,
        }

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

        c = m["constraints"]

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
            )

            return {
                "memory": m,
                "cart": await client.call("view_cart"),
                "reply": "Cart cleared.",
            }

        old = p["preview"]

        if cart["cart_version"] != old["cart_version"]:

            raise ToolFailure("STALE_CONFIRMATION")

        await verify_cart(cart, m["constraints"])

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

    async def find(p, c, cart, old=None):

        qty = old["quantity"] if old else (p.quantity or 1)

        cap = c.get("max_total")

        remaining = (
            None
            if cap is None
            else cap - cart["total"] + (old["line_total"] if old else 0)
        )

        if remaining is not None and remaining < qty:
            return []
        
        query, cuisine = normalize_search_terms(
        p.query,
        p.cuisine,
        profile,
        c,
        )

        args = {
            "query": query,
            "cuisine": cuisine,
            "restaurant_id": (cart["restaurant_id"] or p.restaurant_id),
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

        return [
            {
                **d,
                "restaurant_name": r["name"],
            }
            for r in result["restaurants"]
            for d in r["dishes"]
            if safe_dish(d, c, profile)
            and d["compatible"]
            and (not old or d["id"] != old["dish_id"])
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

        if a == "clarify":

            return {"reply": (p.question or "Which cuisine would you prefer?")}

        if a == "help":

            return {
                "reply": (
                    "I can find meals, edit your cart, "
                    "preview and track or cancel orders."
                )
            }

        if a == "cart":

            return {"reply": summary(cart)}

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

        c = merge_constraints(m, p, cart)

        if a == "preview":
            return await preview(m)

        if (
            p.restaurant_id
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

            if p.less_spicy:
                c.pop("min_spice", None)

            await client.call(
                "swap_cart_item",
                old_dish_id=d["dish_id"],
                new_dish_id=choices[0]["id"],
            )

            return await preview(m)

        # Select a previous suggestion.
        if a == "choose":

            if not p.choice or p.choice > len(m["suggestions"]):

                return {"reply": "Which numbered suggestion would you like?"}

            d = m["suggestions"][p.choice - 1]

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
            if not any(
                [
                    p.query,
                    p.cuisine,
                    p.restaurant_id,
                    c.get("max_total"),
                    c.get("max_eta"),
                    c.get("min_spice") is not None,
                    c.get("max_spice") is not None,
                    c.get("diets"),
                    c.get("exclude_allergens"),
                ]
            ):

                return {"reply": "What cuisine or type of food would you prefer?"}

            choices = await find(p, c, cart)

            m["suggestions"] = choices

        if not choices:

            return {
                "memory": m,
                "reply": (
                    "No matching dish respects your constraints. "
                    "Would you prefer another cuisine?"
                ),
            }

        # Search-only action does not mutate the cart.
        if a == "search":

            lines = [
                f'{i + 1}. {d["name"]} from '
                f'{d["restaurant_name"]} — ₹{d["price"]}, '
                f'{d["eta_minutes"]} min'
                for i, d in enumerate(choices)
            ]

            return {
                "memory": m,
                "reply": ("\n".join(lines) + "\nWhich option would you like?"),
            }

        if p.quantity == 0:

            return {"reply": "Choose a positive quantity."}

        d = choices[0]

        qty = p.quantity or 1

        if (
            not safe_dish(d, c, profile)
            or not d["compatible"]
            or (c.get("max_eta") and d["eta_minutes"] > c["max_eta"])
            or not (c.get("min_spice", 0) <= d["spice_level"] <= c.get("max_spice", 5))
        ):

            return {"reply": "That dish no longer meets your constraints."}

        if c.get("max_total") and cart["total"] + qty * d["price"] > c["max_total"]:

            return {"reply": "That selection exceeds your spending limit."}

        if cart["items"]:

            await verify_cart(cart, c)

        await client.call(
            "add_to_cart",
            dish_id=d["id"],
            quantity=qty,
            max_total=c.get("max_total"),
        )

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
        },
    )

    g.add_edge("interpret", "execute")

    g.add_edge("execute", END)

    g.add_edge("approval", END)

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
    }
