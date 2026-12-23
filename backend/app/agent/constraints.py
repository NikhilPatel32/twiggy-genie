"""Conservative extraction of common explicit constraints before the LLM.

This is a backstop, not a general natural-language parser.
"""

import re

from app.schemas import normalize_allergens


BUDGET_PATTERN = re.compile(
    r"\b(?:under|below|within|up\s+to|at\s+most|"
    r"no\s+more\s+than|less\s+than|budget(?:\s+(?:of|is))?)"
    r"\s+(?:₹\s*|(?:rs\.?|inr)\s*)?"
    r"(?P<amount>\d+(?:,\d{2,3})*(?:\.\d{1,2})?)(?!\d)",
    re.IGNORECASE,
)


NON_MONEY_UNIT = re.compile(
    r"^\s*[- ]?\s*(?:minutes?|mins?|hours?|hrs?|seconds?|secs?|"
    r"calories?|kcal|grams?|kg|g|items?|dishes?|people|persons?)\b",
    re.IGNORECASE,
)


ALLERGEN = (
    r"tree[\s_-]*nuts?|peanuts?|shellfish|gluten|"
    r"dairy|milk|eggs?|soy(?:a)?|nuts?"
)


PREFIX = re.compile(
    rf"\b(?:no|without|avoid|allergic\s+to|allergy\s+to|"
    rf"free\s+from)\s+(?:any\s+)?(?P<allergen>{ALLERGEN})\b",
    re.IGNORECASE,
)


SUFFIX = re.compile(
    rf"\b(?P<allergen>{ALLERGEN})[\s-]+free\b",
    re.IGNORECASE,
)


def explicit_budget(text: str) -> int | None:
    caps = []

    for match in BUDGET_PATTERN.finditer(text):
        if NON_MONEY_UNIT.match(text[match.end():]):
            continue

        amount = int(
            match["amount"]
            .replace(",", "")
            .split(".")[0]
        )

        if 0 < amount <= 100_000:
            caps.append(amount)

    return min(caps) if caps else None


def explicit_allergens(text: str) -> list[str]:
    names = []

    for pattern in (PREFIX, SUFFIX):
        for match in pattern.finditer(text):
            name = re.sub(
                r"[\s_-]+",
                " ",
                match["allergen"].lower(),
            )

            names.append(name)

    return normalize_allergens(names)


def merge_text_constraints(memory: dict, text: str) -> None:
    constraints = memory["constraints"]

    cap = explicit_budget(text)

    if cap is not None:
        constraints["max_total"] = min(
            constraints.get("max_total", cap),
            cap,
        )

    existing = set(
        constraints.get("exclude_allergens", [])
    )

    excluded = existing | set(explicit_allergens(text))

    if excluded:
        constraints["exclude_allergens"] = sorted(excluded)