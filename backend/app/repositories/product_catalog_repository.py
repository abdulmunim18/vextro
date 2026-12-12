import re
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.product_image import ProductImage
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.platform import Platform


# Words shoppers type for a kind of product, mapped to the categories that
# hold it. Product names rarely say what they are ("HP Omen MAX 16" is a
# laptop), so "laptop" must also find the Laptops category.
CATEGORY_WORDS: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(("laptop", "notebook"), ("laptops",)),
    **dict.fromkeys(
        ("phone", "mobile", "smartphone", "cellphone"),
        ("mobile-phones", "smartphones"),
    ),
    **dict.fromkeys(("tablet", "ipad"), ("tablets",)),
    **dict.fromkeys(
        (
            "earbud", "earbuds", "earphone", "headphone", "headset",
            "handsfree", "airpod", "airpods", "audio", "speaker",
        ),
        ("audio-and-earbuds",),
    ),
    **dict.fromkeys(("watch", "smartwatch"), ("smart-watches", "watches")),
    **dict.fromkeys(("ac", "conditioner", "aircon"), ("air-conditioners",)),
    **dict.fromkeys(("fridge", "refrigerator", "freezer"), ("refrigerators",)),
    **dict.fromkeys(("tv", "television", "lcd"), ("televisions",)),
    **dict.fromkeys(("washer", "washing", "dryer"), ("washing-machines",)),
    **dict.fromkeys(("microwave", "oven"), ("microwave-ovens",)),
    **dict.fromkeys(("powerbank",), ("power-banks",)),
    **dict.fromkeys(("monitor",), ("monitors",)),
    **dict.fromkeys(("printer",), ("printers",)),
    **dict.fromkeys(("camera",), ("cameras",)),
    **dict.fromkeys(("charger", "cable", "accessory", "accessories"), ("mobile-accessories",)),
}

_SEARCH_TOKEN = re.compile(r"[\w][\w./+-]*")
_MEMORY_TOKEN = re.compile(r"(\d{1,4})(gb|tb)")
# Laptop lines sold for gaming; their names rarely say "gaming".
_GAMING_NAMES = (
    r"\m(rog|tuf|legion|loq|omen|victus|nitro|predator|alienware|raider|"
    r"stealth|katana|vector|titan|cyborg|crosshair|sword|pulse|thin gf|aorus|strix|zephyrus)\M"
)


def _word_forms(token: str) -> set[str]:
    """The token and its singular: "laptops" -> laptop, "watches" -> watch."""

    forms = {token}
    if len(token) > 4 and token.endswith("es") and token[:-2].endswith(("ch", "sh", "x")):
        forms.add(token[:-2])
    elif len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        forms.add(token[:-1])
    return forms


def _text_matches(column, form: str):
    # A short word such as "ac" or "tv" must be a whole word, or it would
    # match "Black" and "MacBook".
    if len(form) <= 3 and form.isalnum():
        return column.op("~*")(rf"\m{form}\M")
    return column.icontains(form, autoescape=True)


def search_conditions(search: str) -> list:
    """One condition per word of the search; a product must meet all.

    A word matches the product's name, model, description, brand or
    category, or names its category ("laptop", "fridge", "ac").
    """

    conditions = []
    for token in _SEARCH_TOKEN.findall(search.lower()):
        token = token.strip("./+-")
        if not token:
            continue
        forms = _word_forms(token)
        matches = []
        variant_of_product = ProductVariant.canonical_product_id == CanonicalProduct.id
        # "16gb", "1tb": a product sold with that much RAM or storage.
        memory = _MEMORY_TOKEN.fullmatch(token)
        if memory:
            size = int(memory.group(1)) * (1024 if memory.group(2) == "tb" else 1)
            matches.append(
                exists().where(
                    variant_of_product,
                    or_(ProductVariant.ram_gb == size, ProductVariant.storage_gb == size),
                )
            )
        # "gaming": a gaming laptop line, or any machine with a gaming GPU.
        if token == "gaming":
            matches += [
                CanonicalProduct.name.op("~*")(_GAMING_NAMES),
                exists().where(
                    variant_of_product,
                    ProductVariant.configuration_key.op("~*")(r"graphics=(rtx|gtx|radeon rx|rx )"),
                ),
            ]
        # A colour a product is sold in: "black", "blue".
        if len(token) > 3:
            matches.append(
                exists().where(variant_of_product, ProductVariant.color.icontains(token, autoescape=True))
            )
        for form in forms:
            matches += [
                _text_matches(CanonicalProduct.name, form),
                _text_matches(CanonicalProduct.model, form),
            ]
            if len(form) > 3:
                matches.append(CanonicalProduct.description.icontains(form, autoescape=True))
                matches.append(
                    CanonicalProduct.brand_id.in_(
                        select(Brand.id).where(Brand.name.icontains(form, autoescape=True))
                    )
                )
        category_slugs = {slug for form in forms for slug in CATEGORY_WORDS.get(form, ())}
        parent = aliased(Category)
        category_ids = select(Category.id).outerjoin(parent, Category.parent_id == parent.id)
        category_match = [_text_matches(Category.name, form) for form in forms if len(form) > 2]
        if category_slugs:
            category_match += [
                Category.slug.in_(category_slugs),
                parent.slug.in_(category_slugs),
            ]
        if category_match:
            matches.append(
                CanonicalProduct.category_id.in_(category_ids.where(or_(*category_match)))
            )
        conditions.append(or_(*matches))
    return conditions


def list_products(
    database_session: Session,
    *,
    page: int,
    page_size: int,
    search: str | None = None,
    category_slug: str | None = None,
    brand_slug: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    platform_code: str | None = None,
    platform_codes: Sequence[str] = (),
    min_rating: Decimal | None = None,
    is_available: bool | None = None,
    sort_by: str = "name_asc",
) -> tuple[list[CanonicalProduct], int]:
    """Return active products with pagination and optional filters."""

    # Images are not loaded here: a list card shows one, which
    # primary_image_urls() fetches for the whole page in one query.
    products_query = select(CanonicalProduct)
    count_query = select(func.count(CanonicalProduct.id))

    filters = [
        CanonicalProduct.is_active.is_(True),
    ]

    if category_slug:
        # A parent such as Home Appliances holds no products itself; asking
        # for it means asking for every category under it.
        parent_category = aliased(Category)

        products_query = products_query.join(
            Category,
            CanonicalProduct.category_id == Category.id,
        ).outerjoin(
            parent_category,
            Category.parent_id == parent_category.id,
        )

        count_query = count_query.join(
            Category,
            CanonicalProduct.category_id == Category.id,
        ).outerjoin(
            parent_category,
            Category.parent_id == parent_category.id,
        )

        filters.append(
            or_(
                Category.slug == category_slug,
                parent_category.slug == category_slug,
            )
        )

    if brand_slug:
        products_query = products_query.join(
            Brand,
            CanonicalProduct.brand_id == Brand.id,
        )

        count_query = count_query.join(
            Brand,
            CanonicalProduct.brand_id == Brand.id,
        )

        filters.append(Brand.slug == brand_slug)

    if search:
        filters.extend(search_conditions(search))

    listing_conditions = [
        ProductVariant.canonical_product_id
        == CanonicalProduct.id,
        ProductVariant.is_active.is_(True),
    ]

    if min_price is not None:
        listing_conditions.append(
            ProductListing.current_price >= min_price,
        )

    if max_price is not None:
        listing_conditions.append(
            ProductListing.current_price <= max_price,
        )

    if min_rating is not None:
        listing_conditions.append(
            ProductListing.rating >= min_rating,
        )

    if is_available is not None:
        listing_conditions.append(
            ProductListing.is_available == is_available,
        )

    listing_filter_query = (
        select(ProductListing.id)
        .join(
            ProductVariant,
            ProductVariant.id
            == ProductListing.product_variant_id,
        )
    )

    if platform_code or platform_codes:
        listing_filter_query = listing_filter_query.join(
            Platform,
            Platform.id == ProductListing.platform_id,
        )

    if platform_code:
        listing_conditions.append(
            Platform.code == platform_code,
        )

    if platform_codes:
        listing_conditions.append(
            Platform.code.in_(platform_codes),
        )

    if any(
        value is not None
        for value in (
            min_price,
            max_price,
            platform_code,
            platform_codes or None,
            min_rating,
            is_available,
        )
    ):
        filters.append(
            exists(
                listing_filter_query.where(*listing_conditions)
            )
        )

    total = database_session.scalar(
        count_query.where(*filters)
    ) or 0

    offset = (page - 1) * page_size

    # Offer count and lowest price of every product, aggregated once and
    # joined, instead of a correlated subquery per product: with ~4,000
    # products the per-row version cost ~75 ms a page and made the list
    # the slowest page under concurrent users (R16).
    offers = (
        select(
            ProductVariant.canonical_product_id.label("product_id"),
            func.count(ProductListing.id).label("offer_count"),
            func.min(ProductListing.current_price).label("lowest_price"),
        )
        .join(
            ProductListing,
            ProductListing.product_variant_id == ProductVariant.id,
        )
        .where(ProductListing.is_available.is_(True))
        .group_by(ProductVariant.canonical_product_id)
        .subquery("available_offers")
    )
    products_query = products_query.outerjoin(
        offers,
        offers.c.product_id == CanonicalProduct.id,
    )
    price_sort = offers.c.lowest_price

    if sort_by == "rating_desc":
        ratings = (
            select(
                ProductVariant.canonical_product_id.label("product_id"),
                func.max(ProductListing.rating).label("best_rating"),
            )
            .join(
                ProductListing,
                ProductListing.product_variant_id == ProductVariant.id,
            )
            .group_by(ProductVariant.canonical_product_id)
            .subquery("listing_ratings")
        )
        products_query = products_query.outerjoin(
            ratings,
            ratings.c.product_id == CanonicalProduct.id,
        )
        rating_sort = ratings.c.best_rating
    else:
        rating_sort = None

    # A phone nobody sells right now is still worth finding, but not ahead
    # of one that can be bought. This matters only when the caller has not
    # already asked for one availability or the other.
    sellable = offers.c.offer_count.is_not(None)
    availability_order = (
        (sellable.desc(),) if is_available is None else ()
    )

    # The closest name comes first, then the products that can be bought
    # from the most offers.
    offer_count_sort = func.coalesce(offers.c.offer_count, 0)
    relevance_order: tuple = (
        offer_count_sort.desc(),
        CanonicalProduct.name.asc(),
    )

    if search and search.strip():
        term = search.strip()
        name = CanonicalProduct.name
        relevance_order = (
            case(
                (func.lower(name) == term.lower(), 0),
                (name.istartswith(term, autoescape=True), 1),
                (name.icontains(term, autoescape=True), 2),
                else_=3,
            ),
            *relevance_order,
        )

    order_map = {
        "relevance": relevance_order,
        "name_asc": (CanonicalProduct.name.asc(),),
        "name_desc": (CanonicalProduct.name.desc(),),
        "price_asc": (price_sort.asc().nulls_last(),),
        "price_desc": (price_sort.desc().nulls_last(),),
        "rating_desc": (
            (rating_sort.desc().nulls_last(),) if rating_sort is not None else ()
        ),
        "newest": (CanonicalProduct.created_at.desc(),),
    }
    products = list(
        database_session.scalars(
            products_query
            .where(*filters)
            .order_by(
                *availability_order,
                *order_map[sort_by],
                CanonicalProduct.id.asc(),
            )
            .offset(offset)
            .limit(page_size)
        ).all()
    )

    return products, total


def primary_image_urls(
    database_session: Session,
    product_ids: Sequence[int],
) -> dict[int, str]:
    """The image a product card shows: the primary one, else the first."""

    if not product_ids:
        return {}

    rows = database_session.execute(
        select(ProductImage.canonical_product_id, ProductImage.image_url)
        .where(ProductImage.canonical_product_id.in_(product_ids))
        .order_by(
            ProductImage.canonical_product_id,
            ProductImage.is_primary.desc(),
            ProductImage.sort_order,
            ProductImage.id,
        )
        .distinct(ProductImage.canonical_product_id)
    )

    return {product_id: image_url for product_id, image_url in rows}


def get_product_listing_summaries(
    database_session: Session,
    product_ids: list[int],
) -> dict[int, dict[str, object]]:
    """Return compact marketplace metrics for catalog cards."""

    if not product_ids:
        return {}

    statement = (
        select(
            ProductVariant.canonical_product_id,
            ProductListing.current_price,
            ProductListing.rating,
            ProductListing.is_available,
            Platform.code,
            ProductListing.review_count,
            ProductListing.last_seen_at,
            ProductVariant.ram_gb,
            ProductVariant.storage_gb,
        )
        .join(
            ProductListing,
            ProductListing.product_variant_id
            == ProductVariant.id,
        )
        .join(
            Platform,
            Platform.id == ProductListing.platform_id,
        )
        .where(
            ProductVariant.canonical_product_id.in_(product_ids),
            ProductVariant.is_active.is_(True),
        )
    )
    summaries: dict[int, dict[str, object]] = {
        product_id: {
            "lowest_price": None,
            "highest_rating": None,
            "available_listing_count": 0,
            "platform_codes": set(),
            "marketplace_offers": {},
            "review_rating": None,
            "review_count": 0,
            "offer_ram_gb": None,
            "offer_storage_gb": None,
            "last_checked_at": None,
        }
        for product_id in product_ids
    }

    for (
        product_id,
        price,
        rating,
        available,
        code,
        review_count,
        last_seen_at,
        ram_gb,
        storage_gb,
    ) in database_session.execute(statement):
        summary = summaries[product_id]

        if (
            summary["last_checked_at"] is None
            or last_seen_at > summary["last_checked_at"]
        ):
            summary["last_checked_at"] = last_seen_at

        if rating is not None and (
            summary["review_rating"] is None
            or review_count > summary["review_count"]
        ):
            summary["review_rating"] = rating
            summary["review_count"] = review_count

        summary["platform_codes"].add(code)
        marketplace = summary["marketplace_offers"].setdefault(
            code,
            {
                "platform_code": code,
                "lowest_price": None,
                "highest_rating": None,
                "available_listing_count": 0,
                "total_listing_count": 0,
                "is_available": False,
            },
        )
        marketplace["total_listing_count"] += 1

        if rating is not None and (
            summary["highest_rating"] is None
            or rating > summary["highest_rating"]
        ):
            summary["highest_rating"] = rating

        if rating is not None and (
            marketplace["highest_rating"] is None
            or rating > marketplace["highest_rating"]
        ):
            marketplace["highest_rating"] = rating

        if available:
            summary["available_listing_count"] += 1
            marketplace["available_listing_count"] += 1
            marketplace["is_available"] = True

            if (
                summary["lowest_price"] is None
                or price < summary["lowest_price"]
            ):
                summary["lowest_price"] = price
                summary["offer_ram_gb"] = ram_gb
                summary["offer_storage_gb"] = storage_gb

            if (
                marketplace["lowest_price"] is None
                or price < marketplace["lowest_price"]
            ):
                marketplace["lowest_price"] = price

    for summary in summaries.values():
        summary["platform_codes"] = sorted(summary["platform_codes"])
        summary["marketplace_offers"] = sorted(
            summary["marketplace_offers"].values(),
            key=lambda item: item["platform_code"],
        )

    return summaries


def get_product_by_id(
    database_session: Session,
    product_id: int,
) -> CanonicalProduct | None:
    """Return one active product with variants and product images."""

    query = (
        select(CanonicalProduct)
        .options(
            selectinload(CanonicalProduct.variants),
            selectinload(CanonicalProduct.images),
        )
        .where(
            CanonicalProduct.id == product_id,
            CanonicalProduct.is_active.is_(True),
        )
    )

    return database_session.scalar(query)


def list_product_listings(
    database_session: Session,
    product_id: int,
) -> list[ProductListing]:
    """Return all marketplace listings, with available offers first."""

    query = (
        select(ProductListing)
        .join(
            ProductVariant,
            ProductListing.product_variant_id == ProductVariant.id,
        )
        .options(
            selectinload(ProductListing.seller),
            selectinload(ProductListing.images),
            selectinload(ProductListing.product_variant),
        )
        .where(
            ProductVariant.canonical_product_id == product_id,
            ProductVariant.is_active.is_(True),
        )
        .order_by(
            ProductListing.is_available.desc(),
            ProductListing.current_price.asc(),
            ProductListing.id.asc(),
        )
    )

    return list(
        database_session.scalars(query).all()
    )
