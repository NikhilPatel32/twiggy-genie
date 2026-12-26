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
    rf"free\s+from)\s+(?:any\s+)?"
    rf"(?P<allergens>(?:{ALLERGEN})(?:\s*(?:,?\s*(?:and|or)\s+|,\s*|&\s*)"
    rf"(?:any\s+)?(?:{ALLERGEN}))*)\b",
    re.IGNORECASE,
)


SUFFIX = re.compile(
    rf"\b(?P<allergen>{ALLERGEN})[\s-]+free\b",
    re.IGNORECASE,
)


ETA_PATTERN = re.compile(
    r"\b(?:under|below|within|at\s+most|up\s+to|no\s+more\s+than|"
    r"arrives?\s+in|delivered\s+in)\s+(?P<minutes>\d+)\s*(?:minutes?|mins?)\b",
    re.IGNORECASE,
)


def explicit_eta(text: str) -> int | None:
    limits = [int(m["minutes"]) for m in ETA_PATTERN.finditer(text)
              if 0 < int(m["minutes"]) <= 300]
    return min(limits) if limits else None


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

    for match in PREFIX.finditer(text):
        for name in re.findall(rf"\b(?:{ALLERGEN})\b", match["allergens"], re.IGNORECASE):
            names.append(re.sub(r"[\s_-]+", " ", name.lower()))

    for match in SUFFIX.finditer(text):
        names.append(re.sub(r"[\s_-]+", " ", match["allergen"].lower()))

    return normalize_allergens(names)


def positive_broad_allergen_request(text: str) -> list[str]:
    """A positive request for an allergen category, not a named dish.

    Full-match only: "soy stuff" after a request verb is clear; questions
    about ingredients, explicit exclusions and mixed requests are not.
    """
    match = re.fullmatch(
        rf"\s*(?:(?:can|could|may) i (?:get|have)|i (?:also )?(?:want|would like)|"
        rf"(?:please )?(?:suggest|recommend)(?: me)?)\s+"
        rf"(?:(?:some|any|a|an)\s+)?(?P<allergen>{ALLERGEN})"
        rf"(?:\s+related)?(?:\s+(?:stuff|food|dish(?:es)?|meals?|options?))?"
        rf"(?:\s+please)?[\s.!?]*",
        text, re.IGNORECASE,
    )
    if not match:
        return []
    label = match["allergen"].lower()
    if re.fullmatch(r"tree[\s_-]*nuts?", label):
        label = "tree nut"
    return normalize_allergens([label])


def merge_text_constraints(memory: dict, text: str) -> None:
    constraints = memory["constraints"]

    cap = explicit_budget(text)

    if cap is not None:
        constraints["max_total"] = min(
            constraints.get("max_total", cap),
            cap,
        )

    eta = explicit_eta(text)
    if eta is not None:
        constraints["max_eta"] = min(constraints.get("max_eta", eta), eta)

    existing = set(
        constraints.get("exclude_allergens", [])
    )

    excluded = existing | set(explicit_allergens(text))

    if excluded:
        constraints["exclude_allergens"] = sorted(excluded)