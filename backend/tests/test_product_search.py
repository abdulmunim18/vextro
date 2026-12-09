"""Product search finds products by what shoppers call them.

Each test scopes the search to a brand of its own, so other products in the
test database never change the answer.
"""

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.product_variant import ProductVariant
from app.repositories.product_catalog_repository import list_products


def category_with_slug(session: Session, slug: str, name: str) -> Category:
    category = session.scalar(select(Category).where(Category.slug == slug))
    if category is None:
        category = Category(name=name, slug=slug, is_active=True)
        session.add(category)
        session.flush()
    return category


def add_product(
    session: Session,
    brand: Brand,
    category: Category,
    name: str,
    *,
    ram_gb: int | None = None,
    storage_gb: int | None = None,
    color: str | None = None,
) -> CanonicalProduct:
    product = CanonicalProduct(
        category_id=category.id,
        brand_id=brand.id,
        name=name,
        slug=f"search-{uuid4().hex[:12]}",
        is_active=True,
    )
    session.add(product)
    session.flush()
    session.add(
        ProductVariant(
            canonical_product_id=product.id,
            ram_gb=ram_gb,
            storage_gb=storage_gb,
            color=color,
            condition="new",
            is_active=True,
        )
    )
    session.flush()
    return product


def new_brand(session: Session) -> Brand:
    token = uuid4().hex[:10]
    brand = Brand(name=f"Searchbrand {token}", slug=f"searchbrand-{token}", is_active=True)
    session.add(brand)
    session.flush()
    return brand


def found(session: Session, brand: Brand, search: str) -> set[str]:
    products, _total = list_products(
        session, page=1, page_size=50, search=search, brand_slug=brand.slug, sort_by="relevance"
    )
    return {product.name for product in products}


def test_a_category_word_finds_products_whose_names_do_not_say_it(
    database_session: Session,
) -> None:
    brand = new_brand(database_session)
    laptops = category_with_slug(database_session, "laptops", "Laptops")
    phones = category_with_slug(database_session, "mobile-phones", "Mobile Phones")
    add_product(database_session, brand, laptops, "Omen Max 16")
    add_product(database_session, brand, phones, "Galaxy Z9")

    assert found(database_session, brand, "laptop") == {"Omen Max 16"}
    assert found(database_session, brand, "Laptops") == {"Omen Max 16"}
    assert found(database_session, brand, "smartphone") == {"Galaxy Z9"}
    assert found(database_session, brand, "omen laptop") == {"Omen Max 16"}
    assert found(database_session, brand, "omen phone") == set()


def test_a_short_word_matches_whole_words_only(database_session: Session) -> None:
    brand = new_brand(database_session)
    acs = category_with_slug(database_session, "air-conditioners", "Air Conditioners")
    tvs = category_with_slug(database_session, "televisions", "Televisions")
    add_product(database_session, brand, acs, "Sharp 1.5 Ton Inverter")
    add_product(database_session, brand, tvs, "Blackline MacView 55 TV")

    assert found(database_session, brand, "ac") == {"Sharp 1.5 Ton Inverter"}
    assert found(database_session, brand, "air conditioner") == {"Sharp 1.5 Ton Inverter"}
    assert found(database_session, brand, "tv") == {"Blackline MacView 55 TV"}


def test_memory_gaming_and_colour_words(database_session: Session) -> None:
    brand = new_brand(database_session)
    laptops = category_with_slug(database_session, "laptops", "Laptops")
    add_product(database_session, brand, laptops, "Legion Pro 5", ram_gb=32, storage_gb=1024)
    add_product(database_session, brand, laptops, "IdeaPad Slim 3", ram_gb=8, storage_gb=512, color="Arctic Grey")

    assert found(database_session, brand, "gaming laptop") == {"Legion Pro 5"}
    assert found(database_session, brand, "32gb") == {"Legion Pro 5"}
    assert found(database_session, brand, "1tb laptop") == {"Legion Pro 5"}
    assert found(database_session, brand, "512gb") == {"IdeaPad Slim 3"}
    assert found(database_session, brand, "grey laptop") == {"IdeaPad Slim 3"}
