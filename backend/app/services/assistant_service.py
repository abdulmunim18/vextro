"""Grounded, deterministic conversational shopping assistant."""

import logging
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.repositories.assistant_repository import (
    STOP_WORDS,
    AssistantRepository,
    extract_camera_evidence,
)
from app.schemas.assistant import (
    AssistantMessageCreate,
    AssistantMessageResponse,
    AssistantTurnResponse,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
)
from app.schemas.price_intelligence import PriceAlertCreate
from app.services.price_alert_service import (
    PriceAlertAlreadyExistsError,
    PriceAlertTargetNotFoundError,
    create_user_price_alert,
)
from app.services.price_intelligence_service import (
    get_personalized_buy_time_guidance_response,
    get_product_price_history_response,
)
from app.services.product_catalog_service import (
    get_product_listings_response,
)
from app.services.product_comparison_service import (
    get_product_comparison_response,
)
from app.services.assistant_catalog_service import (
    KNOWN_CATEGORY_ALIASES,
    allowed_attributes_for,
    build_category_options,
    extract_local_attribute_filters,
    normalize_attribute_name,
    resolve_category_option,
    validate_attribute_filters,
)
from app.services.assistant_language import (
    ENGLISH_WORDS,
    ROMAN_URDU_WORDS,
    age_in_days,
    detect_language,
    format_date,
    format_pkr,
    is_affirmative,
    is_negative,
    join_names,
    normalize_for_parsing,
    numbered_choices,
    render,
)
from app.services.assistant_nlu_service import AssistantNLUService, NLUCallReport
from app.repositories.review_repository import ReviewRepository
from app.services.recommendation_service import rank_candidates
from app.services.review_analysis_service import ReviewAnalysisService


logger = logging.getLogger("app.assistant")

CAPABILITIES = (
    "product_search",
    "product_details",
    "lowest_price",
    "comparison",
    "price_history",
    "recommendation",
    "buy_or_wait",
    "set_price_alert",
    "product_reviews",
)
PRODUCT_INTENTS = {
    "product_search",
    "product_details",
    "lowest_price",
    "price_history",
    "buy_or_wait",
    "product_reviews",
    "set_price_alert",
    "comparison",
}
# A price older than this is shown with a warning that it may have changed.
STALE_PRICE_DAYS = 3
SPECIFICATION_PRIORITY = {
    "ram": 0,
    "memory": 1,
    "storage": 1,
    "rom": 1,
    "processor": 2,
    "chipset": 2,
    "cpu": 2,
    "camera": 3,
    "battery": 4,
    "display": 5,
    "screen": 5,
}
# Words that ask about a product without naming one. A message made only of
# these ("price batao", "kya ye acha hai?") needs a product name, while an
# unknown word ("Bitcoin ki price") means the request is not about the catalog.
GENERIC_QUESTION_WORDS = frozenset(
    {
        "price", "prices", "cost", "rate", "qeemat", "batao", "bataen",
        "btao", "bata", "good", "kaisa", "kaisi", "kesa", "kesi", "worth",
        "sahi", "details", "detail", "specs", "spec", "specification",
        "specifications", "ram", "storage", "battery", "camera", "processor",
        "display", "screen", "now", "intezar", "about", "its", "plz",
        "review", "reviews", "rating", "ratings", "feedback", "kaise", "kaisay",
        "kitne", "rupay", "rupees", "khareedun", "lu", "le", "lein",
        "product", "products", "item", "cheez", "model", "phone", "mobile",
    }
)


INTENT_PATTERNS = (
    ("set_price_alert", r"\b(alert|notify|notification|yaad dilana)\b|bata dena"),
    (
        "comparison",
        r"\b(compare|comapre|comparison|versus|vs|difference|better)\b|"
        r"muqabla|farq",
    ),
    ("price_history", r"\b(history|historical|trend|ever)\b|pehle ki (price|qeemat)|price record"),
    (
        "buy_or_wait",
        r"buy now|should i buy|\bwait\b|best time|"
        r"\bbuy\b.*\b(?:or not|ya nahi|ya nhi)\b|"
        r"ab(?:hi)?\s+(?:le|kharid|khareed)|"
        r"\b(?:kharid|khareed|le|loon|lu)\w*\b.*\bya\s+n(?:ahi|hi)\b|"
        r"\b(?:lena|loon|lu|kharidna|khareedna|kharidon)\s+chahiye\b|"
        r"intezar",
    ),
    (
        "recommendation",
        r"\b(recommend|suggest|similar|alternative|best(?:\s+option)?)\b|"
        r"kons[ai]|kaunsa|kaunsi|"
        r"which (phone|mobile|laptop|product).*(buy|choose)|"
        r"\b(phone|mobile|laptop|tablet)s?\b.*"
        r"\b(under|below|within|budget|andar|ander|andr|chahiye|chaiye)\b|"
        r"\bbudget\b.*\b(phone|mobile|laptop|tablet)s?\b",
    ),
    (
        "product_reviews",
        r"\b(reviews?|ratings?|feedback|tajziy\w*)\b|"
        r"customers? (?:say|think)|log kya keh|logon ki ra[ae]y|\bra[ae]y\b",
    ),
    ("product_details", r"\b(spec|specification|ram|storage|battery|camera|processor|feature)s?\b|details?|kitni ram"),
    ("lowest_price", r"\b(lowest|cheapest|current price|price|cost|rate)\b|qeemat|kitne ka|kitni ki"),
    (
        "greeting",
        r"^(?:(?:hi|hello|hey|salam|assalam)(?:\s+(?:there|ji))?|help)[.!?]*$",
    ),
    ("acknowledgement", r"^(ok|okay|acha|achha|theek|thanks|thank you)(\s+(tell|batao|ji))?[.!?]*$"),
)

CATEGORY_TERMS = {
    "phone": "Mobile Phones",
    "phones": "Mobile Phones",
    "mobile": "Mobile Phones",
    "mobiles": "Mobile Phones",
    "smartphone": "Mobile Phones",
    "smart phone": "Mobile Phones",
    "laptop": "Laptops",
    "laptops": "Laptops",
    "tablet": "Tablets",
    "tablets": "Tablets",
    "watch": "Smart Watches",
    "smartwatch": "Smart Watches",
    "earbud": "Audio and Earbuds",
    "earbuds": "Audio and Earbuds",
    "headphones": "Audio and Earbuds",
    "power bank": "Power Banks",
    "powerbank": "Power Banks",
    "accessory": "Mobile Accessories",
    "accessories": "Mobile Accessories",
}

KNOWN_BRANDS = (
    "apple", "samsung", "xiaomi", "oppo", "vivo", "infinix",
    "tecno", "realme", "oneplus", "huawei", "honor", "nokia",
    "google", "motorola", "nothing", "sony", "zte", "itel", "qmobile",
    "vgotel", "lg", "sharp", "dcode", "balmuda", "sego", "villaon",
    "dell", "hp", "lenovo", "asus", "acer",
    # Brands shoppers name even when the catalog has none of their products.
    # Without them "JBL earbuds" silently became Sony and Apple.
    "jbl", "anker", "audionic", "haier", "dawlance", "gree", "orient",
    "pel", "kenwood", "tcl", "changhong", "hisense", "panasonic",
    "philips", "msi", "microsoft", "amazfit", "boat", "qcy", "soundpeats",
    "redmi", "poco",
)
# Product families that identify a brand.
BRAND_ALIASES = {
    "iphone": "Apple",
    "ipad": "Apple",
    "macbook": "Apple",
    "airpods": "Apple",
    "galaxy": "Samsung",
    "pixel": "Google",
}
# Brand names that are also ordinary words.
AMBIGUOUS_BRAND_WORDS = frozenset({"generic", "original", "other", "unknown", "no brand"})


OUT_OF_SCOPE_ACTION_PATTERNS = (
    r"\bignore\s+(?:all\s+)?(?:previous|above|system)\s+instructions?\b",
    r"\b(?:write|generate|create|compose|likho|banao)\b.{0,40}"
    r"\b(?:code|essay|poem|story|letter|email|application|script)\b",
    r"\b(?:code|essay|poem|story|letter|email|application|script)\b.{0,40}"
    r"\b(?:write|generate|create|compose|likho|banao)\b",
    r"\b(?:weather|mausam|breaking news|politics|president|prime minister|"
    r"cricket score|football score|recipe|joke|math equation|homework)\b",
)


def is_obviously_out_of_scope_action(message: str) -> bool:
    """Reject explicit non-shopping tasks even when they mention a product."""

    normalized = " ".join(message.lower().split())
    return any(
        re.search(pattern, normalized)
        for pattern in OUT_OF_SCOPE_ACTION_PATTERNS
    )


def detect_assistant_intent(message: str) -> str:
    """Classify one supported assistant intent without inventing data."""

    if is_obviously_out_of_scope_action(message):
        return "out_of_scope"
    return detect_catalog_intent(message)


def detect_catalog_intent(message: str) -> str:
    """The catalog intent of a message, ignoring any unrelated request in it."""

    normalized = message.strip().lower()

    # A budget plus a product category is a recommendation request even when
    # users say "dikhao" instead of the literal "recommend". This covers
    # natural Roman-Urdu word order such as "60k ke andar mobile dikhao".
    extracted = extract_assistant_entities(message)
    if extracted.get("category") and (
        extracted.get("budget_min") or extracted.get("budget_max")
    ):
        return "recommendation"

    # A request for a concrete field is a specification lookup, even when the
    # user naturally says "konsa" (for example, "iPhone 18 ka processor konsa
    # hai").  Previously the broad recommendation keyword won first and an
    # unknown model produced unrelated catalog recommendations.
    hardware_fields = {
        "ram", "storage", "camera", "battery", "processor", "display"
    }
    if (
        hardware_fields.intersection(extracted.get("requested_fields", []))
        and not re.search(
            r"\b(recommend|suggest|best|better|behtar|acha|achi|compare|"
            r"comparison|versus|vs)\b|muqabla|farq",
            normalized,
        )
    ):
        return "product_details"

    # Treat use-case questions as recommendations, even when the user does not
    # use the literal word "recommend". This is especially important for
    # follow-ups such as "camera quality achi chahiye" after a budget request.
    if re.search(
        r"\b(camera|photography|photo|selfie)\b.*"
        r"\b(best|better|acha|achi|chahiye|quality)\b|"
        r"\b(best|better|acha|achi|chahiye|quality)\b.*"
        r"\b(camera|photography|photo|selfie)\b",
        normalized,
    ):
        return "recommendation"

    for intent, pattern in INTENT_PATTERNS:
        if re.search(pattern, normalized):
            return intent

    # Unknown text must fail closed instead of being treated as a catalog
    # search. Known catalog language still gets a deterministic fallback when
    # Gemini is disabled or temporarily unavailable.
    shopping_scope_terms = (
        *CATEGORY_TERMS.keys(),
        *KNOWN_BRANDS,
        "product",
        "products",
        "catalog",
        "marketplace",
        "listing",
        "offer",
        "deal",
    )
    if any(
        re.search(rf"\b{re.escape(term)}\b", normalized)
        for term in shopping_scope_terms
    ):
        return "product_search"

    return "out_of_scope"


def reconcile_assistant_intent(
    local_intent: str,
    ai_intent: str,
    context: dict[str, object] | None = None,
    *,
    has_catalog_match: bool = False,
) -> str:
    """Combine deterministic parsing with Gemini's scope decision safely."""

    # Scope is Gemini's primary responsibility. A keyword such as "price" in
    # an unrelated question (for example, cryptocurrency) must never override
    # its out-of-scope verdict. A product the catalog matched by name is
    # stronger evidence than the model, though.
    if ai_intent == "out_of_scope":
        if has_catalog_match and local_intent != "out_of_scope":
            return local_intent
        return "out_of_scope"

    # Creating an alert changes the shopper's account. The model may not
    # start that on its own reading of a message that does not ask for one.
    if ai_intent == "set_price_alert" and local_intent != "set_price_alert":
        return local_intent if local_intent != "out_of_scope" else "product_search"

    # Natural buy/no-buy wording often also contains "price". Gemini's
    # explicit buy_or_wait interpretation is more specific than the local
    # lowest-price keyword in that case.
    if ai_intent == "buy_or_wait":
        return "buy_or_wait"

    if (
        ai_intent == "comparison"
        and (context or {}).get("comparison_product_ids")
    ):
        return "comparison"

    high_confidence_local_intents = {
        "set_price_alert",
        "comparison",
        "price_history",
        "buy_or_wait",
        "product_details",
        "product_reviews",
        "lowest_price",
        "greeting",
        "acknowledgement",
    }
    if local_intent in high_confidence_local_intents:
        return local_intent
    return ai_intent


def is_named_product_comparison(
    message: str,
    product_count: int,
) -> bool:
    """Recognize a comparative question that explicitly names 2+ products."""

    if product_count < 2:
        return False
    normalized = message.lower()
    # "acha" (good) is not comparative: "acha phone 1000 mein" compared
    # three products that happened to match the number 1000.
    return bool(
        re.search(
            r"\b(compare|comparison|versus|vs|which|better|best|"
            r"behtar|stronger)\b|\bkon\s*sa\b|\bkaun\s*sa\b|"
            r"muqabla|farq|in\s+(?:dono|2)\s+(?:me|mein)",
            normalized,
        )
    )


def _parse_money_value(number: str, suffix: str | None) -> Decimal:
    value = Decimal(number.replace(",", ""))
    normalized_suffix = (suffix or "").lower()
    if normalized_suffix in {"k", "thousand", "hazar", "hazaar"}:
        # Users often type a redundant suffix after a complete amount, for
        # example "100000 k budget". Treating that as 100 million makes the
        # budget filter silently disappear in practice.
        if value < 10000:
            value *= 1000
    elif normalized_suffix in {"lac", "lakh"}:
        value *= 100000
    return value


def _money_candidates(message: str) -> list[Decimal]:
    matches = re.findall(
        r"(?:pkr|rs\.?)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*"
        r"(k|thousand|hazar|hazaar|lac|lakh)?\b",
        message.lower(),
    )
    return [_parse_money_value(number, suffix) for number, suffix in matches]


def budget_number_tokens(message: str) -> set[str]:
    """Number tokens that are prices or budgets, not parts of a model name."""

    normalized = message.lower()
    ignored: set[str] = set()

    def add(number: str) -> None:
        ignored.update(re.findall(r"[0-9]+", number))
        ignored.add(number.replace(",", ""))

    for match in re.finditer(
        r"(?<![a-z0-9])([0-9][0-9,]*(?:\.[0-9]+)?)\s*"
        r"(?:k|hazar|hazaar|thousand|lac|lakh)\b",
        normalized,
    ):
        add(match.group(1))
    for match in re.finditer(r"(?<![a-z0-9.])([0-9][0-9,]{3,})(?![a-z0-9])", normalized):
        number = match.group(1)
        try:
            value = Decimal(number.replace(",", ""))
        except InvalidOperation:
            continue
        if value < 1000:
            continue
        before = normalized[max(0, match.start() - 14):match.start()]
        after = normalized[match.end():match.end() + 10]
        if re.search(
            r"(?:under|below|within|upto|up to|rs\.?|pkr|at|around|budget|"
            r"to|price|than|above|over)\s*$",
            before,
        ) or re.match(
            r"\s*(?:k|ke|ka|ki|mein|main|tak|se|par|pe|andar|ander|rupay|"
            r"rupees|rs|pkr|budget|hazar)\b",
            after,
        ):
            add(number)
    return ignored


CLAIM_MARKERS = re.compile(
    r"\b(?:hai na|hai naa|hain na|right|correct|isn'?t it|is that right|"
    r"sahi hai|na)\s*\??\s*$"
)


def claimed_price(message: str) -> Decimal | None:
    """The price a shopper states as a fact to check ("5000 ka hai na?")."""

    normalized = message.lower().strip()
    if not CLAIM_MARKERS.search(normalized):
        return None
    if re.search(r"\b(alert|notify|under|below|andar|ander|budget|tak|se kam)\b", normalized):
        return None
    amounts = [
        amount
        for amount in _money_candidates(normalized)
        if amount >= 100
    ]
    priced = [
        amount
        for amount in amounts
        if str(int(amount)) in budget_number_tokens(normalized)
        or amount >= 1000
    ]
    return priced[-1] if priced else None


def unknown_content_words(
    message: str,
    *,
    brand_names: list[str] | None = None,
) -> set[str]:
    """Words that are neither question words nor known catalog vocabulary."""

    vocabulary = set(GENERIC_QUESTION_WORDS) | ROMAN_URDU_WORDS | ENGLISH_WORDS | STOP_WORDS
    for name in brand_names or []:
        vocabulary.update(re.findall(r"[a-z]+", name.lower()))
    vocabulary.update(KNOWN_BRANDS)
    vocabulary.update(BRAND_ALIASES)
    vocabulary.update(term for term in CATEGORY_TERMS)
    for aliases in KNOWN_CATEGORY_ALIASES.values():
        for alias in aliases:
            vocabulary.update(alias.split())
    return {
        token
        for token in re.findall(r"[a-z]+", message.lower())
        if len(token) >= 3 and token not in vocabulary
    }


def requested_matches_key(field: str, key: object) -> bool:
    normalized_key = normalize_attribute_name(key)
    normalized_field = normalize_attribute_name(field)
    return (
        normalized_field == normalized_key
        or normalized_field in normalized_key
        or normalized_key in normalized_field
        or (normalized_field == "camera" and "camera" in normalized_key)
    )


def _brand_spans(normalized: str, brand: str) -> list[tuple[int, int]]:
    return [
        match.span()
        for match in re.finditer(rf"\b{re.escape(brand)}\b", normalized)
    ]


def _negated(normalized: str, span: tuple[int, int]) -> bool:
    before = normalized[max(0, span[0] - 12):span[0]]
    after = normalized[span[1]:span[1] + 24]
    return bool(
        re.search(r"\b(?:no|not|without|except|siwa|bina|na)\s*$", before)
        or re.match(
            r"\s*(?:ke\s+(?:ilawa|siwa|bina)|nahi|nhi|nahin|na\s+chahiye|mat)\b",
            after,
        )
    )


def extract_assistant_entities(
    message: str,
    *,
    brand_names: list[str] | None = None,
) -> dict[str, object]:
    """Extract budget, category, variant and reference entities."""

    normalized = message.lower()
    entities: dict[str, object] = {}

    if re.search(r"\b(camera|photography|photo|photos|selfie)\b", normalized):
        entities["preference"] = "camera"

    requested_fields = []
    requested_field_patterns = {
        "ram": r"\bram\b",
        "storage": r"\b(storage|rom|memory)\b",
        "camera": r"\b(camera|photography|photo|selfie)\b",
        "battery": r"\bbattery\b",
        "processor": r"\b(processor|chipset|cpu)\b",
        "display": r"\b(display|screen)\b",
        "price": r"\b(price|cost|rate|qeemat)\b",
        "rating": r"\b(rating|review score)\b",
    }
    for field, pattern in requested_field_patterns.items():
        if re.search(pattern, normalized):
            requested_fields.append(field)
    if requested_fields:
        entities["requested_fields"] = requested_fields

    numeric_selection = re.search(
        r"\b([1-4])(?:st|nd|rd|th)?\s*"
        r"(?:and|aur|or|&|,|\s+)\s*"
        r"([1-4])(?:st|nd|rd|th)?\b",
        normalized,
    )
    if numeric_selection and numeric_selection.group(1) != numeric_selection.group(2):
        entities["selection_indices"] = [
            int(numeric_selection.group(1)),
            int(numeric_selection.group(2)),
        ]
    elif re.search(
        r"\b(first|1st|pehla|pehle)\b.*"
        r"\b(second|2nd|dusra|doosra|dusre)\b|"
        r"\b(second|2nd|dusra|doosra|dusre)\b.*"
        r"\b(first|1st|pehla|pehle)\b",
        normalized,
    ):
        entities["selection_indices"] = [1, 2]
    else:
        single_selection = re.fullmatch(
            r"\s*([1-4])(?:st|nd|rd|th)?"
            r"(?:\s*(?:wala|wali|ko|please))?\s*[.!]?\s*",
            normalized,
        )
        if single_selection:
            entities["selection_indices"] = [int(single_selection.group(1))]
    amounts = [amount for amount in _money_candidates(normalized) if amount >= 1000]
    under_phrase = re.search(
        r"(under|below|within|up to|less than|se kam|"
        r"(?:k|ke)?\s*(?:andar|ander|andr))",
        normalized,
    )
    amount_before_limit = re.search(
        r"(?:pkr|rs\.?)?\s*"
        r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*"
        r"(k|thousand|hazar|hazaar|lac|lakh)?\s*"
        r"(?:k|ke)?\s*(?:andar|ander|andr|se kam)\b",
        normalized,
    )
    amount_after_limit = re.search(
        r"(?:under|below|within|up to|less than)\s*"
        r"(?:pkr|rs\.?)?\s*"
        r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*"
        r"(k|thousand|hazar|hazaar|lac|lakh)?\b",
        normalized,
    )
    between_phrase = re.search(r"(between|darmiyan|se).*(and|aur|to|tak)", normalized)

    if len(amounts) >= 2 and between_phrase:
        entities["budget_min"] = str(min(amounts[0], amounts[1]))
        entities["budget_max"] = str(max(amounts[0], amounts[1]))
    elif amount_before_limit or amount_after_limit:
        limit_match = amount_before_limit or amount_after_limit
        entities["budget_max"] = str(
            _parse_money_value(limit_match.group(1), limit_match.group(2))
        )
    elif amounts and under_phrase:
        entities["budget_max"] = str(amounts[0])
    elif amounts and re.search(
        r"\b(budget|range|around|approximately|approx|taqreeban|tak)\b",
        normalized,
    ):
        entities["budget_max"] = str(amounts[0])

    # "80k se upar" / "above 80k" is a lower limit. Together with an upper
    # limit below it, the request contradicts itself and needs a question.
    above_match = re.search(
        r"(?:above|over|more than|at least|minimum)\s*(?:pkr|rs\.?)?\s*"
        r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(k|thousand|hazar|hazaar|lac|lakh)?\b"
        r"|([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(k|thousand|hazar|hazaar|lac|lakh)?\s*"
        r"(?:se|say)\s+(?:upar|uper|oopar|zyada|ziada|ziyada)\b",
        normalized,
    )
    if above_match and "budget_min" not in entities:
        number = above_match.group(1) or above_match.group(3)
        suffix = above_match.group(2) or above_match.group(4)
        entities["budget_min"] = str(_parse_money_value(number, suffix))

    for term, category in CATEGORY_TERMS.items():
        if re.search(rf"\b{re.escape(term)}s?\b", normalized):
            entities["category"] = category
            break

    brand_candidates = {
        name.lower(): name
        for name in (brand_names or [])
        if name and name.lower() not in AMBIGUOUS_BRAND_WORDS
    }
    for brand in KNOWN_BRANDS:
        brand_candidates.setdefault(
            brand, "HP" if brand == "hp" else "LG" if brand == "lg" else brand.title()
        )
    for brand_key in sorted(brand_candidates, key=len, reverse=True):
        spans = _brand_spans(normalized, brand_key)
        if not spans:
            continue
        name = brand_candidates[brand_key]
        negated = [span for span in spans if _negated(normalized, span)]
        if negated:
            entities["exclude_brand"] = name
            if len(negated) < len(spans):
                # "sirf Samsung dikhao lekin Samsung nahi chahiye"
                entities["brand_conflict"] = name
            break
        entities["brand"] = name
        break
    if "brand" not in entities and "exclude_brand" not in entities:
        for family, brand in BRAND_ALIASES.items():
            if re.search(rf"\b{family}\b", normalized):
                entities["brand"] = brand
                break

    ram_match = re.search(r"\b(\d{1,2})\s*gb\s*ram\b|\bram\s*(\d{1,2})\s*gb", normalized)
    if ram_match:
        entities["ram_gb"] = int(next(value for value in ram_match.groups() if value))
        if "ram" in entities.get("requested_fields", []):
            entities["requested_fields"].remove("ram")

    storage_match = re.search(
        r"\b(\d{2,4})\s*gb\s*(?:storage|rom)\b|\b(?:storage|rom)\s*(\d{2,4})\s*gb",
        normalized,
    )
    if storage_match:
        entities["storage_gb"] = int(
            next(value for value in storage_match.groups() if value)
        )
        if "storage" in entities.get("requested_fields", []):
            entities["requested_fields"].remove("storage")

    if not entities.get("requested_fields"):
        entities.pop("requested_fields", None)

    reference_patterns = (
        (
            "previous_two",
            r"\b(previous|last)\s+(?:two|2)\b|"
            r"\bpichl(?:e|i)\s+dono\b|\bpehlay\s+walay\s+dono\b",
        ),
        (
            "all",
            r"\b(sab|saray|saare|tamam)\b|"
            r"\ball\s+(?:of\s+them|those|these|products|phones|mobiles)\b",
        ),
        ("second", r"\b(second|2nd|dusra|doosra|dusre)\b"),
        ("first", r"\b(first|1st|pehla|pehle)\b"),
        (
            "current",
            r"\b(this|it|its|that|previous|last|pichla|pichle|"
            r"is ka|iski|iska|iss|uska|yeh|ye)\b",
        ),
    )
    if "selection_indices" not in entities:
        for reference, pattern in reference_patterns:
            if re.search(pattern, normalized):
                entities["reference"] = reference
                break

    return entities


BUDGET_REFERENCE = re.compile(
    r"\b(?:is|iss|isi|this|same)\s+budget\b|\bbudget\s+(?:main|mein)\b"
)


def inherit_recommendation_context(
    entities: dict[str, object],
    context: dict[str, object],
    message: str | None = None,
) -> dict[str, object]:
    """Carry filters only from the immediately relevant recommendation turn."""

    refers_to_budget = bool(
        message
        and BUDGET_REFERENCE.search(message.lower())
        and (context.get("budget_max") or context.get("budget_min"))
    )
    if context.get("last_intent") != "recommendation" and not refers_to_budget:
        return entities

    current_category = entities.get("category_slug")
    previous_category = context.get("active_category_slug") or context.get(
        "category_slug"
    )
    if (
        current_category
        and previous_category
        and current_category != previous_category
    ):
        return entities

    merged = dict(entities)
    has_new_budget = "budget_min" in entities or "budget_max" in entities
    budget_only_reference = bool(
        message
        and re.search(
            r"\b(?:is|iss|this)\s+budget\b|\bbudget\s+(?:main|mein)\b",
            message.lower(),
        )
        and not any(
            key in entities
            for key in (
                "brand", "ram_gb", "storage_gb", "preference",
                "attribute_filters", "use_case",
            )
        )
        and not entities.get("requested_fields")
    )
    keys = (
        ("budget_min", "budget_max", "category", "category_slug")
        if budget_only_reference
        else ("category", "category_slug")
        if has_new_budget
        else (
            "budget_min", "budget_max", "category", "brand",
            "category_slug", "ram_gb", "storage_gb", "preference",
            "attribute_filters", "use_case",
        )
    )
    for key in keys:
        if key not in merged and key in context:
            merged[key] = context[key]
    return merged


def _extract_target_price(message: str) -> Decimal | None:
    """Extract an explicitly priced alert target, not a product model number."""

    normalized = message.lower()
    money_pattern = re.compile(
        r"(?P<currency>pkr|rs\.?)?\s*"
        r"(?P<number>[0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*"
        r"(?P<suffix>k|thousand|hazar|hazaar|lac|lakh)?\b",
    )
    ranked: list[tuple[int, int, Decimal]] = []
    for match in money_pattern.finditer(normalized):
        value = _parse_money_value(
            match.group("number"),
            match.group("suffix"),
        )
        if value <= 0:
            continue

        before = normalized[max(0, match.start() - 28):match.start()]
        after = normalized[match.end():match.end() + 18]
        score = 0
        if match.group("currency"):
            score += 5
        if match.group("suffix"):
            score += 4
        if re.search(
            r"(?:at|below|under|reaches?|drops?\s+to|target|price|"
            r"qeemat|tak|par)\s*$",
            before,
        ):
            score += 4
        if re.match(r"\s*(?:pkr|rs\.?|price|qeemat)\b", after):
            score += 3
        if value >= 1000:
            score += 2
        if re.search(
            r"(?:iphone|galaxy|pixel|note|redmi|vivo|oppo|infinix|"
            r"tecno|realme|oneplus|itel|model)\s*$",
            before,
        ):
            score -= 6

        # A bare one-digit selection ("1") is never an alert amount. Smaller
        # prices remain valid when the user marks them as PKR/Rs or uses a
        # target phrase such as "at 500".
        if score > 0 and not (value < 10 and score <= 2):
            ranked.append((score, match.start(), value))

    if not ranked:
        return None
    return max(ranked, key=lambda candidate: (candidate[0], -candidate[1]))[2]


def inherit_pending_entities(
    entities: dict[str, object],
    context: dict[str, object],
) -> dict[str, object]:
    """Restore validated entities saved before a numbered clarification."""

    pending = context.get("pending_entities")
    if not isinstance(pending, dict):
        return entities
    return {**pending, **entities}


def is_grounded_catalog_request(
    intent: str,
    *,
    local_entities: dict[str, object],
    context: dict[str, object],
    explicit_product_count: int,
) -> bool:
    """Fail closed unless a non-meta intent has catalog or turn evidence."""

    if intent in {"greeting", "acknowledgement", "out_of_scope"}:
        return True
    if local_entities.get("needs_clarification"):
        return True
    if explicit_product_count > 0:
        return True
    if local_entities.get("selection_indices") and context.get(
        "pending_product_ids",
    ):
        return True

    has_product_context = bool(
        context.get("selected_product_id")
        or context.get("pending_product_ids")
        or context.get("comparison_product_ids")
        or context.get("product_ids")
    )
    if has_product_context and (
        local_entities.get("reference")
        or intent in {
            "product_details",
            "lowest_price",
            "price_history",
            "buy_or_wait",
            "set_price_alert",
            "comparison",
            "product_reviews",
        }
    ):
        return True

    if intent == "recommendation":
        return bool(
            local_entities.get("category")
            or local_entities.get("brand")
            or local_entities.get("budget_min")
            or local_entities.get("budget_max")
            or context.get("last_intent") == "recommendation"
        )
    if intent == "product_search":
        return bool(
            local_entities.get("category")
            or local_entities.get("brand")
        )
    if intent == "lowest_price" and local_entities.get("category"):
        return True
    return False


def latest_grounding_timestamp(
    grounded_data: dict[str, object],
) -> datetime | None:
    """Return the newest real source-observation timestamp in grounded data."""

    timestamp_keys = {"last_seen_at", "captured_at", "last_captured_at"}
    candidates: list[datetime] = []

    def visit(value: object, key: str | None = None) -> None:
        if key in timestamp_keys:
            parsed = value
            if isinstance(parsed, str):
                try:
                    parsed = datetime.fromisoformat(
                        parsed.replace("Z", "+00:00")
                    )
                except ValueError:
                    parsed = None
            if isinstance(parsed, datetime):
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                candidates.append(parsed)
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                visit(child_value, str(child_key))
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(grounded_data)
    return max(candidates) if candidates else None


class AssistantService:
    """Store conversations and answer only from VEXTRO data."""

    def __init__(
        self,
        repository: AssistantRepository | None = None,
        nlu_service: AssistantNLUService | None = None,
    ) -> None:
        self.repository = repository or AssistantRepository()
        self.nlu_service = nlu_service or AssistantNLUService()

    def create_conversation(
        self,
        database_session: Session,
        *,
        user_id: int,
        payload: ConversationCreate,
    ) -> ConversationResponse:
        conversation = self.repository.create_conversation(
            database_session,
            user_id=user_id,
            title=payload.title or "New shopping conversation",
        )
        database_session.commit()
        database_session.refresh(conversation)
        return ConversationResponse.model_validate(conversation)

    def list_conversations(
        self,
        database_session: Session,
        *,
        user_id: int,
        page: int = 1,
        page_size: int = 50,
    ) -> ConversationListResponse:
        total, conversations = self.repository.list_conversations(
            database_session,
            user_id=user_id,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        return ConversationListResponse(
            total=total,
            items=[
                ConversationResponse.model_validate(conversation)
                for conversation in conversations
            ],
            page=page,
            page_size=page_size,
        )

    def get_conversation(
        self,
        database_session: Session,
        *,
        conversation_id: int,
        user_id: int,
        message_limit: int = 100,
        before_message_id: int | None = None,
    ) -> ConversationDetailResponse:
        conversation = self.repository.get_conversation(
            database_session,
            conversation_id=conversation_id,
            user_id=user_id,
        )

        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested conversation was not found.",
            )

        messages = self.repository.list_messages(
            database_session,
            conversation_id=conversation.id,
            limit=message_limit,
            before_message_id=before_message_id,
        )
        older_than = messages[0].id if messages else before_message_id
        has_more_messages = bool(
            older_than
            and self.repository.count_messages(
                database_session,
                conversation_id=conversation.id,
                before_message_id=older_than,
            )
        )
        total = self.repository.count_messages(
            database_session,
            conversation_id=conversation.id,
        )
        base = ConversationResponse.model_validate(conversation)
        return ConversationDetailResponse(
            **base.model_dump(),
            messages=[
                AssistantMessageResponse.model_validate(message)
                for message in messages
            ],
            message_total=total,
            has_more_messages=has_more_messages,
        )

    def _resolve_products(
        self,
        database_session: Session,
        *,
        message: str,
        intent: str,
        entities: dict[str, object],
        context: dict[str, object],
        explicit_products=None,
    ):
        if explicit_products is None:
            explicit_products = self.repository.find_product_entities(
                database_session,
                message,
            )
        if intent == "recommendation" and entities.get("category"):
            normalized_message = message.lower()
            budget_number_tokens = set(
                re.findall(
                    r"\b([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*"
                    r"(?:k|thousand|lac|lakh)\b",
                    normalized_message,
                )
            )
            explicitly_modeled = []
            for product in explicit_products:
                model_terms = re.findall(
                    r"[a-z0-9]+", (product.model or "").lower()
                )
                generic_model_terms = {
                    "phone", "mobile", "smartphone", "laptop", "tablet",
                    "watch", "pro", "max", "plus", "5g", "4g",
                    "camera", "quality", "display", "battery", "ram",
                    "rom", "storage", "dual", "sim", "inches",
                }
                if (
                    product.name.lower() in normalized_message
                    or any(
                        len(term) >= 2
                        and term not in generic_model_terms
                        and term not in budget_number_tokens
                        and re.search(
                            rf"\b{re.escape(term)}\b", normalized_message
                        )
                        for term in model_terms
                    )
                ):
                    explicitly_modeled.append(product)
            explicit_products = explicitly_modeled
        selection_indices = entities.get("selection_indices", [])
        current_category_slug = entities.get("category_slug")
        previous_category_slug = context.get("active_category_slug") or context.get(
            "category_slug"
        )
        category_changed = bool(
            current_category_slug
            and previous_category_slug
            and current_category_slug != previous_category_slug
        )
        ordinal_reference = (
            isinstance(selection_indices, list) and bool(selection_indices)
        ) or entities.get("reference") in {"first", "second", "previous_two"}
        if category_changed:
            context_product_ids = []
        elif (
            isinstance(selection_indices, list)
            and selection_indices
            and context.get("pending_product_ids")
        ):
            context_product_ids = context.get("pending_product_ids", [])
        elif intent == "comparison" and context.get("comparison_product_ids"):
            context_product_ids = context.get("comparison_product_ids", [])
        elif ordinal_reference and context.get("shown_product_ids"):
            # "Dusra wala" is the second item of the list the last reply
            # showed, in that order.
            context_product_ids = context.get("shown_product_ids", [])
        else:
            context_product_ids = context.get("product_ids", [])
        context_ids = [
            int(product_id)
            for product_id in context_product_ids
            if str(product_id).isdigit()
        ]
        contextual_products = self.repository.get_products_by_ids(
            database_session, context_ids
        )

        # A brand explicitly typed in the current turn means the user is
        # naming a new product. If it did not match the catalog, never answer
        # with a stale product remembered from an earlier turn.
        mentions_brand = bool(entities.get("brand")) or any(
            re.search(rf"\b{re.escape(brand)}\b", message.lower())
            for brand in KNOWN_BRANDS
        )
        if (
            not explicit_products
            and mentions_brand
            and intent in {
                "product_details",
                "lowest_price",
                "price_history",
                "buy_or_wait",
                "set_price_alert",
                "product_reviews",
            }
        ):
            return []

        # A filtered recommendation follow-up (for example, adding a camera
        # preference to the previous 80k request) must re-rank the whole
        # eligible catalog. Previous recommendation cards are context, not
        # products to exclude from the new result set.
        if (
            intent == "recommendation"
            and entities.get("category")
            and not explicit_products
        ):
            return []

        # A product named in the current message always replaces stale
        # conversational selection. Previously, asking for "iPhone 17 Pro"
        # after discussing Samsung A57 returned the Samsung price because the
        # remembered selected_product_id was checked first.
        if explicit_products and intent != "comparison":
            return explicit_products

        if (
            not explicit_products
            and isinstance(selection_indices, list)
            and selection_indices
            and contextual_products
        ):
            selected = []
            for one_based_index in selection_indices:
                if not isinstance(one_based_index, int):
                    continue
                zero_based_index = one_based_index - 1
                if 0 <= zero_based_index < len(contextual_products):
                    product = contextual_products[zero_based_index]
                    if product not in selected:
                        selected.append(product)
            if selected:
                return selected

        reference = entities.get("reference")
        shown_ids = [
            int(product_id)
            for product_id in context.get("shown_product_ids", [])
            if str(product_id).isdigit()
        ]
        if (
            intent != "comparison"
            and reference == "current"
            and shown_ids
            and not category_changed
        ):
            # "Is ki price" means the product being discussed. After a list
            # of several, the shopper is asked which one instead of getting
            # the first one silently.
            selected_product_id = context.get("selected_product_id")
            if selected_product_id is not None:
                selected = self.repository.get_products_by_ids(
                    database_session, [int(selected_product_id)]
                )
                if selected:
                    return selected
            return self.repository.get_products_by_ids(database_session, shown_ids)
        if intent != "comparison" and contextual_products:
            if reference == "second" and len(contextual_products) >= 2:
                return [contextual_products[1]]
            if reference in {"first", "current"}:
                return [contextual_products[0]]
            selected_product_id = context.get("selected_product_id")
            if selected_product_id is not None:
                selected = next(
                    (
                        product for product in contextual_products
                        if product.id == selected_product_id
                    ),
                    None,
                )
                if selected is not None:
                    return [selected]

        if intent == "comparison" and explicit_products:
            # When the user names two or more products, those names are the
            # complete comparison target. Pulling an older recommendation from
            # context produced surprising third rows in otherwise explicit
            # two-product comparisons.
            if len(explicit_products) >= 2:
                return explicit_products[:4]
            if not entities.get("reference"):
                return explicit_products
            combined = list(explicit_products)
            existing_ids = {product.id for product in combined}
            for product in contextual_products:
                if product.id not in existing_ids:
                    combined.append(product)
            return combined[:3]

        if (
            intent == "comparison"
            and reference == "previous_two"
            and len(contextual_products) >= 2
        ):
            return contextual_products[:2]

        return contextual_products

    def _listings(self, database_session: Session, product_id: int):
        listings = get_product_listings_response(database_session, product_id)
        if listings is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested product was not found.",
            )
        return listings

    @staticmethod
    def _price_text(listings, *, name: str, entities, t) -> tuple[str, dict]:
        """Describe the lowest in-stock offer, or say that there is none.

        Out-of-stock listings keep their last price. Reporting that price as
        the "lowest offer" contradicted comparisons, which use only offers
        that can be bought.
        """

        available = [item for item in listings.items if item.is_available]
        if available:
            lowest = min(
                available,
                key=lambda item: (item.current_price, -item.last_seen_at.timestamp()),
            )
            text = t(
                "lowest_available",
                name=name,
                price=format_pkr(lowest.current_price),
                date=format_date(lowest.last_seen_at),
            )
            days = age_in_days(lowest.last_seen_at)
            if days is not None and days >= STALE_PRICE_DAYS:
                text += t("stale_price", days=days)
            claimed = entities.get("claimed_price")
            if claimed is not None:
                key = (
                    "claim_price_right"
                    if Decimal(str(claimed)) == lowest.current_price
                    else "claim_price_wrong"
                )
                text += t(
                    key,
                    claimed=format_pkr(claimed),
                    actual=format_pkr(lowest.current_price),
                )
            return text, {
                "availability": "in_stock",
                "lowest_listing": lowest.model_dump(mode="json"),
            }
        if listings.items:
            latest = max(listings.items, key=lambda item: item.last_seen_at)
            text = t(
                "out_of_stock",
                name=name,
                price=format_pkr(latest.current_price),
                date=format_date(latest.last_seen_at),
            )
            claimed = entities.get("claimed_price")
            if claimed is not None and Decimal(str(claimed)) != latest.current_price:
                text += t(
                    "claim_price_wrong",
                    claimed=format_pkr(claimed),
                    actual=format_pkr(latest.current_price),
                )
            return (
                text,
                {
                    "availability": "out_of_stock",
                    "last_listing": latest.model_dump(mode="json"),
                },
            )
        return t("no_offers", name=name), {"availability": "no_offers", "listings": []}

    def _suggestions(self, database_session, message: str) -> list:
        """Catalog products that share the shopper's model family words."""

        if database_session is None:
            return []
        terms = [
            token
            for token in re.findall(r"[a-z]+", message.lower())
            if len(token) >= 3
            and token not in STOP_WORDS
            and token not in GENERIC_QUESTION_WORDS
            and not token.isdigit()
        ][:3]
        return self.repository.suggest_products(database_session, terms)

    def _build_answer(
        self,
        database_session: Session,
        *,
        user_id: int,
        intent: str,
        message: str,
        products,
        entities: dict[str, object],
        language: str | None = None,
    ) -> tuple[str, dict[str, object]]:
        lang = language or detect_language(message) or "en"

        def t(key: str, **values: object) -> str:
            return render(key, lang, **values)

        answer, grounded = self._answer(
            database_session,
            user_id=user_id,
            intent=intent,
            message=message,
            products=products,
            entities=entities,
            t=t,
            lang=lang,
        )
        if entities.get("declined_part") and intent != "out_of_scope":
            answer += t("declined_part")
            grounded["declined_part"] = True
        return answer, grounded

    def _answer(
        self,
        database_session: Session,
        *,
        user_id: int,
        intent: str,
        message: str,
        products,
        entities: dict[str, object],
        t,
        lang: str,
    ) -> tuple[str, dict[str, object]]:
        if intent == "greeting":
            return t("greeting"), {"capabilities": list(CAPABILITIES)}

        if intent == "acknowledgement":
            return t("acknowledgement"), {"matched_products": []}

        if intent == "out_of_scope":
            return t("out_of_scope"), {
                "matched_products": [],
                "scope": "out_of_scope",
                "capabilities": list(CAPABILITIES),
            }

        clarification = {
            "matched_products": [],
            "needs_clarification": True,
            "scope": "ambiguous",
        }
        if entities.get("brand_conflict"):
            return (
                t("contradictory_brand", brand=entities["brand_conflict"]),
                clarification,
            )
        if entities.get("budget_conflict"):
            return (
                t(
                    "contradictory_budget",
                    min=format_pkr(entities["budget_min"]),
                    max=format_pkr(entities["budget_max"]),
                ),
                clarification,
            )
        if entities.get("needs_product") and not products:
            return t("clarify_product"), clarification
        if entities.get("needs_clarification") and not products:
            return t("clarify_scope"), clarification

        if intent == "recommendation":
            return self._answer_recommendation(
                database_session,
                user_id=user_id,
                products=products,
                entities=entities,
                t=t,
                lang=lang,
            )

        if not products:
            suggestions = self._suggestions(database_session, message)
            if suggestions:
                names = [product.name for product in suggestions[:4]]
                return (
                    t("not_found_suggestions", choices=numbered_choices(names)),
                    {
                        "matched_products": [],
                        "suggestions": [
                            {"id": product.id, "name": product.name}
                            for product in suggestions[:4]
                        ],
                        "needs_clarification": True,
                    },
                )
            requested_fields = [
                str(field)
                for field in entities.get("requested_fields", [])
                if field != "price"
            ]
            if intent == "product_details" and requested_fields:
                return (
                    t(
                        "spec_unavailable_no_product",
                        fields=", ".join(requested_fields),
                    ),
                    {
                        "matched_products": [],
                        "requested_fields": requested_fields,
                        "data_status": "requested specification unavailable",
                    },
                )
            return t("not_found"), {"matched_products": []}

        matched = [
            {"id": product.id, "name": product.name, "model": product.model}
            for product in products
        ]

        if intent == "comparison":
            return self._answer_comparison(
                database_session,
                products=products,
                entities=entities,
                matched=matched,
                t=t,
                lang=lang,
            )

        single_product_intents = {
            "product_details",
            "lowest_price",
            "price_history",
            "buy_or_wait",
            "set_price_alert",
            "product_reviews",
        }
        if intent in single_product_intents and len(products) > 1:
            return (
                t(
                    "which_product",
                    choices=numbered_choices([item.name for item in products[:4]]),
                ),
                {"matched_products": matched, "needs_clarification": True},
            )

        product = products[0]

        if intent == "price_history":
            history = get_product_price_history_response(
                database_session,
                product.id,
            )
            if history is None:
                return t("not_found"), {"matched_products": []}
            lows = [
                listing.summary.lowest_price
                for listing in history.listings
                if listing.summary.lowest_price is not None
            ]
            return (
                t(
                    "history",
                    name=product.name,
                    points=history.total_points,
                    listings=history.total_listings,
                    low=format_pkr(min(lows)) if lows else t("not_available"),
                ),
                history.model_dump(mode="json"),
            )

        if intent == "product_reviews":
            return self._answer_reviews(database_session, product=product, matched=matched, t=t)

        if intent == "buy_or_wait":
            guidance = get_personalized_buy_time_guidance_response(
                database_session,
                product.id,
                user_id=user_id,
            )
            if guidance is None:
                return t("not_found"), {"matched_products": []}
            return (
                t(
                    "buy_or_wait",
                    label=t(f"label_{guidance.suggestion}"),
                    name=product.name,
                    personal=t(
                        "personal_applied"
                        if guidance.is_personalized
                        else "personal_hint"
                    ),
                    confidence=guidance.confidence,
                    observations=guidance.observation_count,
                    days=guidance.coverage_days,
                    reason=guidance.reasons[0] if guidance.reasons else "",
                ).strip(),
                guidance.model_dump(mode="json"),
            )

        if intent == "set_price_alert":
            target_value = entities.get("target_price")
            target_price = (
                Decimal(str(target_value))
                if target_value is not None
                else _extract_target_price(message)
            )
            if target_price is None:
                return (
                    t("alert_need_target", name=product.name),
                    {
                        "matched_products": matched,
                        "awaiting": "price_alert_target",
                    },
                )
            # Creating an alert changes the shopper's account, so it waits
            # for an explicit "yes" instead of acting on an interpretation.
            return (
                t(
                    "alert_confirm",
                    name=product.name,
                    price=format_pkr(target_price),
                ),
                {
                    "matched_products": matched,
                    "pending_confirmation": {
                        "type": "create_price_alert",
                        "product_id": product.id,
                        "product_name": product.name,
                        "target_price": str(target_price),
                    },
                },
            )

        listings = self._listings(database_session, product.id)

        if intent == "lowest_price":
            text, price_data = self._price_text(
                listings, name=product.name, entities=entities, t=t
            )
            return text, {"matched_products": matched, **price_data}

        if intent == "product_details":
            return self._answer_details(
                product,
                listings=listings,
                entities=entities,
                matched=matched,
                t=t,
            )

        return (
            t("found_products", names=", ".join(item["name"] for item in matched)),
            {"matched_products": matched},
        )

    def _answer_details(self, product, *, listings, entities, matched, t):
        variants = [
            {
                "ram_gb": variant.ram_gb,
                "storage_gb": variant.storage_gb,
                "color": variant.color,
                "condition": variant.condition,
                "attributes": variant.variant_attributes,
            }
            for variant in product.variants
        ]
        if entities.get("preference") == "camera":
            camera_evidence = extract_camera_evidence(
                product.specifications or {},
                " || ".join(item.title for item in listings.items),
            )
            if camera_evidence is None:
                return (
                    t("camera_details_missing", name=product.name),
                    {
                        "matched_products": matched,
                        "camera_evidence": None,
                        "data_status": "camera specifications unavailable",
                    },
                )
            _, _, evidence_text = camera_evidence
            return (
                t("camera_details", name=product.name, evidence=evidence_text),
                {
                    "matched_products": matched,
                    "camera_evidence": evidence_text,
                    "specifications": product.specifications or {},
                },
            )

        requested_fields = set(entities.get("requested_fields", []))
        # A question such as "price aur RAM batao" asks for the price too;
        # price is an offer, not a specification.
        wants_price = "price" in requested_fields
        requested_fields.discard("price")
        claimed_ram = entities.get("ram_gb")
        if claimed_ram is not None:
            requested_fields.add("ram")

        specification_items = sorted(
            (product.specifications or {}).items(),
            key=lambda item: min(
                (
                    priority
                    for term, priority in SPECIFICATION_PRIORITY.items()
                    if term in str(item[0]).lower()
                ),
                default=50,
            ),
        )
        specification_parts = [
            f"{key}: {value}"
            for key, value in specification_items
            if value not in (None, "", [], {})
            and (
                not requested_fields
                or any(
                    requested_matches_key(field, key)
                    for field in requested_fields
                )
            )
        ][:6]
        available_requested_fields = {
            field
            for field in requested_fields
            if any(
                requested_matches_key(field, key)
                and value not in (None, "", [], {})
                for key, value in (product.specifications or {}).items()
            )
        }
        variant_parts = []
        listed_ram = []
        for variant in variants[:4]:
            values = []
            if variant["ram_gb"]:
                listed_ram.append(f"{variant['ram_gb']}GB")
            if variant["ram_gb"] and (
                not requested_fields or "ram" in requested_fields
            ):
                values.append(f"{variant['ram_gb']}GB RAM")
                available_requested_fields.add("ram")
            if variant["storage_gb"] and (
                not requested_fields or "storage" in requested_fields
            ):
                values.append(f"{variant['storage_gb']}GB ROM/storage")
                available_requested_fields.add("storage")
            if variant["color"] and not requested_fields:
                values.append(str(variant["color"]))
            identity = (variant.get("attributes") or {}).get("identity", {})
            if isinstance(identity, dict):
                for key, value in identity.items():
                    normalized_key = normalize_attribute_name(key)
                    if normalized_key in {"ram_gb", "storage_gb"}:
                        continue
                    matching_fields = {
                        field
                        for field in requested_fields
                        if requested_matches_key(field, key)
                    }
                    if requested_fields and not matching_fields:
                        continue
                    rendered = f"{str(key).replace('_', ' ').title()}: {value}"
                    if rendered not in values:
                        values.append(rendered)
                    available_requested_fields.update(matching_fields)
            if values:
                variant_parts.append(" / ".join(values))

        grounded = {
            "matched_products": matched,
            "specifications": product.specifications or {},
            "variants": variants,
        }
        price_text = ""
        if wants_price:
            available = [item for item in listings.items if item.is_available]
            if available:
                lowest = min(available, key=lambda item: item.current_price)
                price_text = t("details_price", price=format_pkr(lowest.current_price))
                grounded["lowest_listing"] = lowest.model_dump(mode="json")
            else:
                price_text = t("details_out_of_stock")

        claim_text = ""
        if claimed_ram is not None:
            spec_ram = [
                str(value)
                for key, value in (product.specifications or {}).items()
                if requested_matches_key("ram", key) and value not in (None, "")
            ]
            listed = list(dict.fromkeys(spec_ram + listed_ram))
            claim_text = (
                t(
                    "claim_ram_listed",
                    claimed=claimed_ram,
                    listed=", ".join(listed),
                    name=product.name,
                )
                if listed
                else t("claim_ram_missing", claimed=claimed_ram, name=product.name)
            )
            available_requested_fields.add("ram")

        detail_text = "; ".join(specification_parts + variant_parts)
        missing_requested_fields = sorted(requested_fields - available_requested_fields)
        grounded["missing_requested_fields"] = missing_requested_fields
        if not detail_text and missing_requested_fields and not price_text:
            grounded["data_status"] = "requested specification unavailable"
            return (
                t(
                    "spec_unavailable",
                    name=product.name,
                    fields=", ".join(missing_requested_fields),
                )
                + claim_text,
                grounded,
            )
        if not detail_text:
            detail_text = (
                "" if price_text or claim_text else t("no_specs")
            )
        missing_text = (
            t("spec_partly_missing", fields=", ".join(missing_requested_fields))
            if missing_requested_fields
            else ""
        )
        text = (
            t("details", name=product.name, details=detail_text)
            if detail_text
            else f"{product.name}:"
        )
        return text + price_text + missing_text + claim_text, grounded

    def _answer_comparison(self, database_session, *, products, entities, matched, t, lang):
        if len(products) < 2:
            return t("compare_one"), {"matched_products": matched}
        if len(products) > 3:
            return (
                t(
                    "compare_choose",
                    choices=numbered_choices([product.name for product in products[:4]]),
                ),
                {"matched_products": matched, "needs_clarification": True},
            )

        comparison = get_product_comparison_response(
            database_session,
            [product.id for product in products[:3]],
        )
        if comparison is None:
            return t("not_found"), {"matched_products": []}
        requested_fields = set(entities.get("requested_fields", []))
        if entities.get("preference") == "camera" or "camera" in requested_fields:
            camera_rows = []
            for item in comparison.items:
                evidence = extract_camera_evidence(
                    item.product.specifications or {},
                    " || ".join(listing.title for listing in item.listings.items),
                )
                camera_rows.append(
                    {
                        "product_id": item.product.id,
                        "product_name": item.product.name,
                        "rear_mp": evidence[0] if evidence else None,
                        "front_mp": evidence[1] if evidence else None,
                        "evidence": evidence[2] if evidence else None,
                    }
                )
            comparison_data = comparison.model_dump(mode="json")
            comparison_data["camera_comparison"] = camera_rows
            available = [row for row in camera_rows if row["rear_mp"] is not None]
            evidence_text = join_names(
                [
                    f"{row['product_name']}: "
                    + (row["evidence"] or t("not_listed"))
                    for row in camera_rows
                ],
                lang,
            )
            if len(available) != len(camera_rows):
                return t("camera_cannot_decide", evidence=evidence_text), comparison_data
            best_score = max((row["rear_mp"], row["front_mp"] or 0) for row in available)
            leaders = [
                row
                for row in available
                if (row["rear_mp"], row["front_mp"] or 0) == best_score
            ]
            verdict = (
                t("camera_leader", name=leaders[0]["product_name"])
                if len(leaders) == 1
                else t(
                    "camera_tied",
                    names=" & ".join(row["product_name"] for row in leaders),
                )
            )
            return (
                t("camera_verdict", verdict=verdict, evidence=evidence_text),
                comparison_data,
            )

        summary = comparison.summary
        comparison_data = comparison.model_dump(mode="json")
        if (
            summary.cheapest_product_name is None
            or summary.lowest_current_price is None
        ):
            text = t("compare_none_available", total=comparison.total)
        elif summary.price_gap is None:
            text = t(
                "compare_one_available",
                total=comparison.total,
                name=summary.cheapest_product_name,
                price=format_pkr(summary.lowest_current_price),
            )
        else:
            text = t(
                "compare_full",
                total=comparison.total,
                name=summary.cheapest_product_name,
                price=format_pkr(summary.lowest_current_price),
                gap=format_pkr(summary.price_gap),
            )

        # Answer the rest of a multi-part question ("... and which one has
        # the better battery?") with the stored values side by side.
        field_rows = {}
        for field in sorted(requested_fields - {"price", "rating", "camera"}):
            values = []
            for product in products[:3]:
                found = [
                    str(value)
                    for key, value in (product.specifications or {}).items()
                    if requested_matches_key(field, key) and value not in (None, "", [], {})
                ]
                values.append(
                    f"{product.name}: {found[0] if found else t('not_listed')}"
                )
            field_rows[field] = values
            text += t("compare_fields", field=field.title(), values=join_names(values, lang))
        if field_rows:
            comparison_data["requested_fields"] = field_rows
        return text, comparison_data

    def _answer_reviews(self, database_session, *, product, matched, t):
        """Summarise the stored marketplace reviews of one product.

        Everything comes from the database: the rating counts and, when the
        review checks have run, how many reviews they found suspicious.
        """

        average, distribution = ReviewRepository.get_product_rating_aggregates(
            database_session,
            product_id=product.id,
            listing_id=None,
        )
        total = sum(distribution.values())
        grounded: dict[str, object] = {
            "matched_products": matched,
            "review_count": total,
            "average_rating": average,
            "rating_distribution": {str(key): value for key, value in distribution.items()},
        }
        if total == 0:
            return t("reviews_none", name=product.name), grounded

        stars = ", ".join(
            f"{rating}★ {distribution[rating]}"
            for rating in range(5, 0, -1)
            if distribution.get(rating)
        )
        risk = ""
        try:
            checks = ReviewAnalysisService().product_summary(
                database_session,
                product_id=product.id,
                listing_id=None,
                page=1,
                page_size=1,
            )
        except Exception as error:  # the checks are extra detail, not required
            logger.warning("assistant_review_checks_unavailable error=%s", type(error).__name__)
            checks = None
        if checks is not None and checks.analyzed_reviews:
            flagged = checks.high + checks.medium
            risk = (
                t("reviews_flagged", flagged=flagged, checked=checks.analyzed_reviews, high=checks.high)
                if flagged
                else t("reviews_clean", checked=checks.analyzed_reviews)
            )
            grounded["review_checks"] = {
                "analyzed": checks.analyzed_reviews,
                "high": checks.high,
                "medium": checks.medium,
                "low": checks.low,
            }
        return (
            t(
                "reviews",
                name=product.name,
                count=total,
                average=f"{average:.1f}" if average is not None else t("not_available"),
                stars=stars,
                risk=risk,
            ),
            grounded,
        )

    def _shared_order(self, database_session, *, user_id, items, search_terms):
        """Order ``items`` with the Recommendations page's ranker.

        Returns the items unchanged (and False) if the ranker is unavailable,
        so a missing model never breaks the chat.
        """

        terms = [str(term) for term in search_terms if term]
        if len(items) < 2 or not terms:
            return items, False
        key = (lambda item: item["id"]) if isinstance(items[0], dict) else (lambda item: item.id)
        try:
            order = rank_candidates(
                user_id,
                database_session,
                [key(item) for item in items],
                search_terms=terms,
            )
        except Exception as error:  # the ranker is optional for the chat
            logger.warning("assistant_shared_ranker_unavailable error=%s", type(error).__name__)
            return items, False
        position = {product_id: index for index, product_id in enumerate(order)}
        return sorted(items, key=lambda item: position.get(key(item), len(position))), True

    def _answer_recommendation(self, database_session, *, user_id, products, entities, t, lang):
        seed = products[0] if products else None
        category = entities.get("category")
        budget_max = (
            Decimal(str(entities["budget_max"])) if entities.get("budget_max") else None
        )
        shared_ranker = False
        if category is None and seed is not None:
            similar = self.repository.find_similar_products(database_session, seed, limit=12)
            # "Similar to X" is the ranker's own question: text closest to X.
            similar, shared_ranker = self._shared_order(
                database_session,
                user_id=user_id,
                items=similar,
                search_terms=[seed.name, getattr(seed, "model", None)],
            )
            offers = self.repository.lowest_available_offers(
                database_session, [item.id for item in similar]
            )
            recommendations = []
            for item in similar:
                if item.id not in offers:
                    continue
                price, seen_at = offers[item.id]
                if budget_max is not None and price > budget_max:
                    continue
                recommendations.append(
                    {
                        "id": item.id,
                        "name": item.name,
                        "model": item.model,
                        "lowest_price": str(price),
                        "last_seen_at": seen_at.isoformat() if seen_at else None,
                    }
                )
            recommendations = recommendations[:4]
        else:
            # A stated use ("gaming", "study") or a named product to resemble
            # is ranked by the shared ranker; camera and processor requests
            # keep their evidence ranking.
            ranked_use_case = (
                bool(entities.get("use_case")) or seed is not None
            ) and entities.get("preference") != "camera" and "processor" not in set(
                entities.get("requested_fields", [])
            )
            recommendations = self.repository.recommend_products(
                database_session,
                category=str(category) if category else None,
                category_slug=(
                    str(entities["category_slug"])
                    if entities.get("category_slug")
                    else None
                ),
                brand=str(entities["brand"]) if entities.get("brand") else None,
                budget_min=(
                    Decimal(str(entities["budget_min"]))
                    if entities.get("budget_min")
                    else None
                ),
                budget_max=budget_max,
                ram_gb=int(entities["ram_gb"]) if entities.get("ram_gb") else None,
                storage_gb=(
                    int(entities["storage_gb"]) if entities.get("storage_gb") else None
                ),
                preference=(
                    str(entities["preference"]) if entities.get("preference") else None
                ),
                requested_fields=[
                    str(field) for field in entities.get("requested_fields", [])
                ],
                attribute_filters=[
                    item
                    for item in entities.get("attribute_filters", [])
                    if isinstance(item, dict)
                ],
                use_case=(
                    str(entities["use_case"]) if entities.get("use_case") else None
                ),
                exclude_ids=[product.id for product in products],
                exclude_brand=(
                    str(entities["exclude_brand"])
                    if entities.get("exclude_brand")
                    else None
                ),
                limit=12 if ranked_use_case else 4,
            )
            if ranked_use_case:
                recommendations, shared_ranker = self._shared_order(
                    database_session,
                    user_id=user_id,
                    items=recommendations,
                    search_terms=(
                        [entities.get("use_case"), entities.get("brand")]
                        if entities.get("use_case")
                        else [seed.name, getattr(seed, "model", None)]
                    ),
                )
                recommendations = recommendations[:4]

        matched_products = [
            {"id": product.id, "name": product.name} for product in products
        ]
        budget_text = (
            t("budget_within", price=format_pkr(entities["budget_max"]))
            if entities.get("budget_max")
            else ""
        )
        if not recommendations:
            grounded = {
                "matched_products": [],
                "recommendations": [],
                "filters": entities,
            }
            brand = entities.get("brand")
            if brand:
                category_text = (
                    t("brand_category", category=category) if category else ""
                )
                known = {
                    name.lower()
                    for name in (entities.get("_catalog_brands") or [])
                }
                key = (
                    "brand_not_in_catalog"
                    if known and str(brand).lower() not in known
                    else "brand_none_available"
                )
                return (
                    t(key, brand=brand, category=category_text, budget=budget_text),
                    grounded,
                )
            return t("recommend_none", budget=budget_text), grounded

        def price_of(item) -> str:
            return format_pkr(item["lowest_price"])

        grounded = {
            "matched_products": matched_products,
            "recommendations": recommendations,
            "filters": {
                key: value
                for key, value in entities.items()
                if not key.startswith("_")
            },
        }
        requested_fields = set(entities.get("requested_fields", []))
        if entities.get("preference") == "camera" and "processor" in requested_fields:
            names = [
                f"{item['name']} ({price_of(item)}; {item['preference_evidence']}; "
                f"processor: {item['processor_evidence']})"
                for item in recommendations[:4]
            ]
            grounded["method"] = (
                "camera evidence, processor presence, rating, and budget fit"
            )
            return t("recommend_camera_processor", names=join_names(names, lang)), grounded

        if entities.get("preference") == "camera":
            names = [
                f"{item['name']} ({price_of(item)}; {item['preference_evidence']})"
                for item in recommendations[:4]
            ]
            grounded["method"] = "catalog camera evidence, rating, and budget fit"
            return t("recommend_camera", names=join_names(names, lang)), grounded

        names = [
            f"{item['name']} ({price_of(item)}"
            + (
                "; "
                + ", ".join(
                    f"{key}: {'/'.join(values)}"
                    for key, values in item.get("matched_attributes", {}).items()
                )
                if item.get("matched_attributes")
                else ""
            )
            + ")"
            for item in recommendations[:4]
        ]
        text = t(
            "recommend_general",
            names=join_names(names, lang),
            reason=(
                t(
                    "reason_shared",
                    terms=(
                        entities.get("use_case")
                        if entities.get("use_case")
                        else seed.name
                    ),
                )
                if shared_ranker
                else t("reason_budget" if entities.get("budget_max") else "reason_rating")
            ),
            evidence=(
                t("evidence_note")
                if entities.get("attribute_filters") or entities.get("use_case")
                else ""
            ),
        )
        if not entities.get("budget_max") and not entities.get("budget_min"):
            text += t("budget_hint")
        grounded["method"] = (
            "validated catalog filters, then the shared recommendation engine"
            if shared_ranker
            else "validated catalog attributes, availability, price, and rating"
        )
        if shared_ranker:
            grounded["ranking"] = "hybrid_v1"
        return text, grounded

    # ------------------------------------------------------------------
    # One shopper message
    # ------------------------------------------------------------------

    def _confirm_price_alert(self, database_session, *, user_id, pending, t):
        product_id = pending.get("product_id")
        products = self.repository.get_products_by_ids(
            database_session,
            [int(product_id)] if str(product_id).isdigit() else [],
        )
        if not products:
            return [], t("not_found"), {"matched_products": []}
        product = products[0]
        matched = [{"id": product.id, "name": product.name, "model": product.model}]
        try:
            alert = create_user_price_alert(
                database_session,
                user_id=user_id,
                payload=PriceAlertCreate(
                    canonical_product_id=product.id,
                    target_price=Decimal(str(pending["target_price"])),
                    currency="PKR",
                ),
                commit_transaction=False,
            )
        except PriceAlertAlreadyExistsError:
            return products, t("alert_exists", name=product.name), {"matched_products": matched}
        except PriceAlertTargetNotFoundError:
            return [], t("not_found"), {"matched_products": []}
        except (HTTPException, ValueError) as error:
            # For example a target price the alert rules reject.
            detail = getattr(error, "detail", None) or str(error)
            return products, str(detail), {"matched_products": matched}
        return (
            products,
            t("alert_created", name=product.name, price=format_pkr(alert.target_price)),
            {"matched_products": matched, "price_alert": alert.model_dump(mode="json")},
        )

    def _pending_turn(
        self,
        database_session,
        *,
        user_id: int,
        context: dict[str, object],
        original: str,
        message: str,
        explicit_products,
        language: str,
    ):
        """Finish a step the previous reply asked for, if this message does.

        Returns ``(intent, products, entities, answer, grounded)`` or ``None``
        when the message starts something new.
        """

        pending = context.get("pending_action")
        if not isinstance(pending, dict):
            return None

        def t(key: str, **values: object) -> str:
            return render(key, language, **values)

        if pending.get("type") == "create_price_alert":
            if is_affirmative(original):
                products, answer, grounded = self._confirm_price_alert(
                    database_session, user_id=user_id, pending=pending, t=t
                )
                return "set_price_alert", products, {"confirmed": True}, answer, grounded
            if is_negative(original):
                return (
                    "set_price_alert",
                    [],
                    {"cancelled": True},
                    t("alert_cancelled"),
                    {"matched_products": []},
                )
            return None

        if pending.get("type") == "price_alert_target" and not explicit_products:
            target_price = _extract_target_price(message)
            if target_price is None:
                return None
            products = self.repository.get_products_by_ids(
                database_session,
                [int(pending["product_id"])] if str(pending.get("product_id")).isdigit() else [],
            )
            if not products:
                return None
            entities = {"target_price": str(target_price)}
            answer, grounded = self._build_answer(
                database_session,
                user_id=user_id,
                intent="set_price_alert",
                message=message,
                products=products,
                entities=entities,
                language=language,
            )
            return "set_price_alert", products, entities, answer, grounded
        return None

    def _interpret(
        self,
        database_session,
        *,
        conversation,
        message: str,
        category_options,
        brand_names: list[str],
    ):
        """Work out intent and entities from the parser and, if on, the model."""

        context = conversation.context
        local_intent = detect_assistant_intent(message)
        local_entities = extract_assistant_entities(message, brand_names=brand_names)
        resolved_category = resolve_category_option(message, category_options)
        if resolved_category is not None:
            local_entities["category"] = resolved_category.name
            local_entities["category_slug"] = resolved_category.slug

        local_filters, local_requested_fields, local_use_case = (
            extract_local_attribute_filters(
                message,
                category_slug=resolved_category.slug if resolved_category else None,
            )
        )
        requested_fields = list(
            dict.fromkeys(
                [*local_entities.get("requested_fields", []), *local_requested_fields]
            )
        )
        if requested_fields:
            local_entities["requested_fields"] = requested_fields
        if local_use_case:
            local_entities["use_case"] = local_use_case
        local_filters = validate_attribute_filters(
            local_filters,
            allowed_attributes=allowed_attributes_for(
                local_entities.get("category_slug"), category_options
            ),
        )
        if local_filters:
            local_entities["attribute_filters"] = local_filters

        if resolved_category is not None and local_intent in {"out_of_scope", "product_search"}:
            if (
                local_entities.get("budget_min") is not None
                or local_entities.get("budget_max") is not None
                or local_entities.get("attribute_filters")
                or local_entities.get("use_case")
                or local_entities.get("brand")
                or re.search(
                    r"\b(best|recommend|suggest|chahiye|chaiye|dikhao|option|acha|achha|achi)\b|kons[ai]",
                    message.lower(),
                )
            ):
                local_intent = "recommendation"
            elif local_entities.get("requested_fields"):
                local_intent = "product_details"
            else:
                local_intent = "product_search"

        entities = dict(local_entities)
        if local_intent == "set_price_alert":
            target_price = _extract_target_price(message)
            if target_price is not None:
                entities["target_price"] = str(target_price)

        explicit_products = self.repository.find_product_entities(
            database_session,
            message,
            ignore_tokens=budget_number_tokens(message),
        )
        if (
            not explicit_products
            and local_entities.get("category_slug")
            and local_intent == "lowest_price"
        ):
            # "TV price" names a category, not one product.
            local_intent = "recommendation"

        remembered = self.repository.get_products_by_ids(
            database_session,
            [int(i) for i in context.get("product_ids", []) if str(i).isdigit()],
        )
        remembered_comparison = self.repository.get_products_by_ids(
            database_session,
            [
                int(i)
                for i in context.get("comparison_product_ids", [])
                if str(i).isdigit()
            ],
        )
        ai_context = {
            **context,
            "product_names": [product.name for product in remembered],
            "comparison_product_names": [
                product.name for product in remembered_comparison
            ],
        }
        analyze = getattr(self.nlu_service, "analyze_with_report", None)
        if analyze is not None:
            ai_analysis, report = analyze(
                message,
                context=ai_context,
                categories=[option.prompt_value() for option in category_options],
            )
        else:
            ai_analysis = self.nlu_service.analyze(
                message,
                context=ai_context,
                categories=[option.prompt_value() for option in category_options],
            )
            report = NLUCallReport(provider="custom" if ai_analysis else None)
        return local_intent, local_entities, entities, explicit_products, ai_analysis, report

    def _merge_ai(self, *, intent, entities, local_intent, ai_analysis, context, explicit_products, category_options, brand_names):
        intent = reconcile_assistant_intent(
            local_intent,
            ai_analysis.intent,
            context,
            has_catalog_match=bool(explicit_products),
        )
        ai_entities = ai_analysis.extracted_entities()
        if ai_analysis.scope == "ambiguous":
            ai_entities["needs_clarification"] = True

        ai_category_hint = ai_entities.get("category_slug") or ai_entities.get("category")
        ai_category = (
            resolve_category_option(
                str(ai_category_hint), category_options, scan_message=False
            )
            if ai_category_hint
            else None
        )
        ai_entities.pop("category", None)
        ai_entities.pop("category_slug", None)
        if ai_category is not None:
            ai_entities["category"] = ai_category.name
            ai_entities["category_slug"] = ai_category.slug
        # A model can name any brand. Keep it only if the catalog has it.
        ai_brand = ai_entities.pop("brand", None)
        if ai_brand:
            catalog_brand = next(
                (
                    name
                    for name in brand_names
                    if name.lower() == str(ai_brand).strip().lower()
                ),
                None,
            )
            if catalog_brand:
                ai_entities["brand"] = catalog_brand
        requested_fields = list(
            dict.fromkeys(
                [
                    *ai_entities.pop("requested_fields", []),
                    *entities.pop("requested_fields", []),
                ]
            )
        )
        entities = {**ai_entities, **entities}
        if requested_fields:
            entities["requested_fields"] = requested_fields
        combined_filters = [
            *ai_entities.get("attribute_filters", []),
            *entities.get("attribute_filters", []),
        ]
        entities["attribute_filters"] = validate_attribute_filters(
            combined_filters,
            allowed_attributes=allowed_attributes_for(
                entities.get("category_slug"), category_options
            ),
        )
        if not entities["attribute_filters"]:
            entities.pop("attribute_filters", None)
        return intent, entities

    def _apply_turn_rules(self, *, intent, entities, local_intent, ai_analysis, context, message, explicit_products, brand_names=()):
        """Rules that hold whatever the parser or the model decided."""

        if ai_analysis is None and local_intent == "out_of_scope":
            # With the model off, an exact product match is enough evidence of
            # a catalog question. Everything else stays out of scope.
            if entities.get("selection_indices") and context.get("comparison_product_ids"):
                intent = "comparison"
            elif explicit_products:
                intent = "product_search"

        selection_indices = entities.get("selection_indices", [])
        if isinstance(selection_indices, list) and selection_indices:
            pending_intent = context.get("pending_intent")
            if pending_intent is None:
                remembered = context.get("shown_product_ids") or context.get("product_ids", [])
                if len(remembered) > 1:
                    pending_intent = context.get("last_intent")
            if pending_intent:
                intent = str(pending_intent)
                entities = inherit_pending_entities(entities, context)

        continues_existing_comparison = (
            bool(context.get("comparison_product_ids"))
            and entities.get("budget_min") is None
            and entities.get("budget_max") is None
            and entities.get("category") is None
            and is_named_product_comparison(message, 2)
        )
        if is_named_product_comparison(message, len(explicit_products)) or continues_existing_comparison:
            intent = "comparison"

        # "iPhone 17 Pro ki price batao. Also write a poem": answer the
        # catalog part and decline the rest, instead of refusing both.
        if is_obviously_out_of_scope_action(message):
            if explicit_products:
                catalog_intent = detect_catalog_intent(message)
                if catalog_intent in PRODUCT_INTENTS:
                    intent = catalog_intent
            if explicit_products and intent in PRODUCT_INTENTS:
                entities["declined_part"] = True
            else:
                intent = "out_of_scope"

        # "sirf Samsung dikhao lekin Samsung nahi chahiye" asks a question
        # back instead of being refused or half-answered.
        if entities.get("brand_conflict"):
            return "recommendation", entities

        # A claimed price ("A15 to 5000 ka hai na?") is a price question.
        claimed = claimed_price(message)
        if (
            claimed is not None
            and explicit_products
            and intent in {"product_search", "lowest_price"}
        ):
            intent = "lowest_price"
            entities["claimed_price"] = str(claimed)

        # An in-scope question without a product ("price batao", "kya ye
        # acha hai?") gets a question back, not a refusal. Unknown words
        # ("Bitcoin ki price") still mean the request is not about the
        # catalog, and so does an explicit out-of-scope verdict.
        only_question_words = not unknown_content_words(
            message, brand_names=list(brand_names)
        )
        has_context_products = bool(
            context.get("selected_product_id")
            or context.get("shown_product_ids")
            or context.get("product_ids")
        )
        model_refused = (
            ai_analysis is not None and ai_analysis.intent == "out_of_scope"
        )
        if intent == "out_of_scope":
            if (
                not model_refused
                and not is_obviously_out_of_scope_action(message)
                and entities.get("reference")
                and only_question_words
            ):
                intent = "product_details"
                if not has_context_products:
                    entities["needs_product"] = True
        elif not is_grounded_catalog_request(
            intent,
            local_entities=entities,
            context=context,
            explicit_product_count=len(explicit_products),
        ):
            if intent in PRODUCT_INTENTS and only_question_words:
                if not entities.get("brand"):
                    entities["needs_product"] = True
                # With a brand ("iPhone 20 ki price") the answer says the
                # model is not in the catalog and lists the ones that are.
            else:
                intent = "out_of_scope"

        last_intent = context.get("last_intent")
        refers_to_budget = bool(
            BUDGET_REFERENCE.search(message.lower())
            and (context.get("budget_max") or context.get("budget_min"))
        )
        if (
            intent in {"product_search", "product_details", "lowest_price"}
            and (last_intent == "recommendation" or refers_to_budget)
            and not explicit_products
            and (
                entities.get("budget_max") is not None
                or re.search(
                    r"\b(i said|maine kaha|main ne kaha|tum ne|galat|wrong|budget)\b",
                    message.lower(),
                )
                or any(
                    entities.get(key)
                    for key in ("ram_gb", "storage_gb", "brand", "attribute_filters", "use_case")
                )
            )
            and not entities.get("reference")
        ):
            # "is budget mein 8gb ram wala" narrows the last recommendation.
            intent = "recommendation"
        if (
            intent == "product_search"
            and entities.get("category")
            and not explicit_products
        ):
            # "acha phone batao" names a category: show options, ask budget.
            intent = "recommendation"
        if intent == "recommendation":
            entities = inherit_recommendation_context(entities, context, message)
            if (
                entities.get("budget_min") is not None
                and entities.get("budget_max") is not None
                and Decimal(str(entities["budget_min"])) > Decimal(str(entities["budget_max"]))
            ):
                entities["budget_conflict"] = True
        if intent == "out_of_scope":
            entities = {}
        return intent, entities

    def add_user_message(
        self,
        database_session: Session,
        *,
        conversation_id: int,
        user_id: int,
        payload: AssistantMessageCreate,
    ) -> AssistantTurnResponse:
        started = time.monotonic()
        conversation = self.repository.get_conversation(
            database_session,
            conversation_id=conversation_id,
            user_id=user_id,
        )
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested conversation was not found.",
            )

        original = payload.content
        # Urdu script and Urdu digits are rewritten for the parser and the
        # product search; the stored message stays as the shopper wrote it.
        message = normalize_for_parsing(original)
        language = (
            detect_language(original)
            or conversation.context.get("language")
            or "en"
        )
        category_options = build_category_options(
            self.repository.list_assistant_categories(database_session),
            stored_attribute_keys=self.repository.list_category_attribute_keys(
                database_session
            ),
        )
        brand_names = self.repository.list_brand_names(database_session)
        (
            local_intent,
            local_entities,
            entities,
            explicit_products,
            ai_analysis,
            report,
        ) = self._interpret(
            database_session,
            conversation=conversation,
            message=message,
            category_options=category_options,
            brand_names=brand_names,
        )

        # Lock only after the model call so a slow provider does not hold a
        # row lock. Re-read to use the latest committed context.
        conversation = self.repository.get_conversation(
            database_session,
            conversation_id=conversation_id,
            user_id=user_id,
            for_update=True,
        )
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested conversation was not found.",
            )
        context = conversation.context

        pending = self._pending_turn(
            database_session,
            user_id=user_id,
            context=context,
            original=original,
            message=message,
            explicit_products=explicit_products,
            language=language,
        )
        if pending is not None:
            intent, products, entities, answer, grounded_data = pending
        else:
            intent = local_intent
            if ai_analysis is not None:
                intent, entities = self._merge_ai(
                    intent=intent,
                    entities=entities,
                    local_intent=local_intent,
                    ai_analysis=ai_analysis,
                    context=context,
                    explicit_products=explicit_products,
                    category_options=category_options,
                    brand_names=brand_names,
                )
            intent, entities = self._apply_turn_rules(
                intent=intent,
                entities=entities,
                local_intent=local_intent,
                ai_analysis=ai_analysis,
                context=context,
                message=message,
                explicit_products=explicit_products,
                brand_names=brand_names,
            )
            if intent == "out_of_scope":
                products = []
            else:
                products = self._resolve_products(
                    database_session,
                    message=message,
                    intent=intent,
                    entities=entities,
                    context=context,
                    explicit_products=explicit_products,
                )
            answer_entities = dict(entities)
            answer_entities["_catalog_brands"] = brand_names
            answer, grounded_data = self._build_answer(
                database_session,
                user_id=user_id,
                intent=intent,
                message=message,
                products=products,
                entities=answer_entities,
                language=language,
            )

        entities = {
            key: value for key, value in entities.items() if not key.startswith("_")
        }
        entities.update(
            {
                "product_ids": [product.id for product in products],
                "product_names": [product.name for product in products],
                "language": language,
            }
        )
        try:
            user_message = self.repository.add_message(
                database_session,
                conversation_id=conversation.id,
                role="user",
                content=original,
                intent=intent,
                entities=entities,
            )
            assistant_message = self.repository.add_message(
                database_session,
                conversation_id=conversation.id,
                role="assistant",
                content=answer,
                intent=intent,
                entities=entities,
                grounded_data=grounded_data,
                data_timestamp=latest_grounding_timestamp(grounded_data),
            )
            new_context, generated_title = self._next_context(
                conversation,
                intent=intent,
                entities=entities,
                products=products,
                grounded_data=grounded_data,
                message=message,
                original=original,
                language=language,
            )
            self.repository.update_context(
                database_session,
                conversation,
                context=new_context,
                title=generated_title,
            )
            database_session.commit()
        except Exception:
            database_session.rollback()
            raise

        database_session.refresh(conversation)
        database_session.refresh(user_message)
        database_session.refresh(assistant_message)
        logger.info(
            "assistant_turn conversation=%s user=%s language=%s chars=%s "
            "local_intent=%s model=%s model_intent=%s model_attempts=%s "
            "model_failures=%s intent=%s products=%s pending=%s "
            "model_ms=%s total_ms=%s prompt_tokens=%s output_tokens=%s",
            conversation.id,
            user_id,
            language,
            len(original),
            local_intent,
            report.provider,
            ai_analysis.intent if ai_analysis is not None else None,
            ",".join(report.attempts) or None,
            ",".join(report.failures) or None,
            intent,
            len(products),
            pending is not None,
            report.latency_ms,
            int((time.monotonic() - started) * 1000),
            report.prompt_tokens,
            report.output_tokens,
        )
        return AssistantTurnResponse(
            conversation=ConversationResponse.model_validate(conversation),
            user_message=AssistantMessageResponse.model_validate(user_message),
            assistant_message=AssistantMessageResponse.model_validate(assistant_message),
        )

    def _next_context(
        self,
        conversation,
        *,
        intent: str,
        entities: dict[str, object],
        products,
        grounded_data: dict[str, object],
        message: str,
        original: str,
        language: str,
    ) -> tuple[dict[str, object], str | None]:
        previous = conversation.context
        recommendation_ids = [
            item.get("id")
            for item in grounded_data.get("recommendations", [])
            if isinstance(item, dict) and item.get("id") is not None
        ]
        suggestion_items = [
            item
            for item in grounded_data.get("suggestions", [])
            if isinstance(item, dict) and item.get("id") is not None
        ]
        current_category_slug = entities.get("category_slug")
        previous_category_slug = previous.get("active_category_slug") or previous.get(
            "category_slug"
        )
        category_changed = bool(
            current_category_slug
            and previous_category_slug
            and current_category_slug != previous_category_slug
        )
        remembered_ids = []
        for product_id in [
            *recommendation_ids,
            *entities["product_ids"],
            *([] if category_changed else previous.get("product_ids", [])),
        ]:
            if product_id not in remembered_ids:
                remembered_ids.append(product_id)
        current_product_names = [
            item.get("name")
            for item in grounded_data.get("recommendations", [])[:4]
            if isinstance(item, dict) and item.get("name")
        ] or [product.name for product in products[:4]]
        meta_turn = intent in {"greeting", "acknowledgement", "out_of_scope"}
        context = {
            **previous,
            "language": language,
            "product_ids": remembered_ids[:4],
            "product_names": current_product_names or previous.get("product_names", []),
            "last_intent": previous.get("last_intent") if intent in {"acknowledgement", "out_of_scope"} else intent,
        }
        # What this reply showed, in the order shown. "Dusra wala" means the
        # second item of this list, not of a mix of older products.
        shown = (
            [(item["id"], item.get("name")) for item in grounded_data.get("recommendations", [])[:4]]
            or [(item["id"], item.get("name")) for item in suggestion_items[:4]]
            or [(product.id, product.name) for product in products[:4]]
        )
        if shown:
            context["shown_product_ids"] = [item_id for item_id, _ in shown]
            context["shown_product_names"] = [name for _, name in shown]
        elif not meta_turn and not grounded_data.get("needs_clarification"):
            context.pop("shown_product_ids", None)
            context.pop("shown_product_names", None)

        if category_changed:
            for stale_key in (
                "budget_min", "budget_max", "category", "category_slug",
                "brand", "ram_gb", "storage_gb", "preference", "use_case",
                "attribute_filters", "selected_product_id",
                "comparison_product_ids", "comparison_product_names",
                "pending_intent", "pending_entities", "pending_product_ids",
                "pending_product_names",
            ):
                context.pop(stale_key, None)
        if current_category_slug:
            context["active_category_slug"] = current_category_slug
        if (
            intent == "recommendation"
            and re.search(
                r"\b(?:is|iss|this)\s+budget\b|\bbudget\s+(?:main|mein)\b",
                message.lower(),
            )
            and not entities.get("preference")
            and not entities.get("requested_fields")
        ):
            for stale_filter in (
                "preference", "brand", "ram_gb", "storage_gb",
                "attribute_filters", "use_case",
            ):
                if stale_filter not in entities:
                    context.pop(stale_filter, None)
        if len(products) == 1 and intent in {
            "product_search", "product_details", "lowest_price",
            "price_history", "buy_or_wait", "set_price_alert", "product_reviews",
        }:
            context["selected_product_id"] = products[0].id
        elif intent in {"recommendation", "comparison", "product_search"}:
            context.pop("selected_product_id", None)
        if intent == "comparison" and len(products) >= 2:
            context["comparison_product_ids"] = [product.id for product in products[:4]]
            context["comparison_product_names"] = [product.name for product in products[:4]]
        elif not meta_turn:
            context.pop("comparison_product_ids", None)
            context.pop("comparison_product_names", None)
        if grounded_data.get("needs_clarification") and (products or suggestion_items):
            context["pending_intent"] = intent
            context["pending_entities"] = {
                key: value
                for key, value in entities.items()
                if key not in {"product_ids", "product_names", "language"}
            }
            pending_items = (
                [(item["id"], item.get("name")) for item in suggestion_items[:4]]
                if suggestion_items
                else [(product.id, product.name) for product in products[:4]]
            )
            context["pending_product_ids"] = [item_id for item_id, _ in pending_items]
            context["pending_product_names"] = [name for _, name in pending_items]
        elif not meta_turn:
            for key in ("pending_intent", "pending_entities", "pending_product_ids", "pending_product_names"):
                context.pop(key, None)

        # A confirmation or a missing alert price waits for the next message
        # only; anything else cancels it.
        context.pop("pending_action", None)
        confirmation = grounded_data.get("pending_confirmation")
        if isinstance(confirmation, dict):
            context["pending_action"] = dict(confirmation)
        elif grounded_data.get("awaiting") == "price_alert_target" and products:
            context["pending_action"] = {
                "type": "price_alert_target",
                "product_id": products[0].id,
                "product_name": products[0].name,
            }

        for key in (
            "budget_min", "budget_max", "category", "category_slug",
            "brand", "ram_gb", "storage_gb", "preference", "use_case",
            "attribute_filters",
        ):
            if key in entities:
                context[key] = entities[key]

        generated_title = None
        if conversation.title == "New shopping conversation" and not meta_turn:
            if intent == "comparison" and len(products) >= 2:
                generated_title = (
                    f"{products[0].name} vs {products[1].name}"
                    + (f" +{len(products) - 2}" if len(products) > 2 else "")
                )[:180]
            else:
                generated_title = (products[0].name if products else original[:80])
        return context, generated_title
