from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category


def test_list_platforms(
    client: TestClient,
) -> None:
    """Return the active VEXTRO marketplaces."""

    response = client.get(
        "/api/v1/platforms"
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 6

    assert [
        platform["code"]
        for platform in items
    ] == [
        "daraz",
        "priceoye",
        "shophive",
        "friendshome",
        "jalal",
        "telemart",
    ]

    assert all(
        platform["is_active"] is True
        for platform in items
    )


def test_list_categories_with_hierarchy(
    client: TestClient,
) -> None:
    """Return active categories with parent relationships."""

    response = client.get(
        "/api/v1/categories"
    )

    assert response.status_code == 200

    items = response.json()["items"]

    # Electronics and its eleven, Home Appliances and its five, plus
    # Fashion, Cosmetics, Shoes, Home & Living and their children.
    assert len(items) == 41

    categories_by_slug = {
        category["slug"]: category
        for category in items
    }

    electronics = categories_by_slug[
        "electronics"
    ]

    mobile_phones = categories_by_slug[
        "mobile-phones"
    ]

    assert electronics["parent_id"] is None

    assert (
        mobile_phones["parent_id"]
        == electronics["id"]
    )

    assert all(
        category["is_active"] is True
        for category in items
    )


def test_list_brands_in_alphabetical_order(
    client: TestClient,
) -> None:
    """Return active brands in alphabetical order."""

    response = client.get(
        "/api/v1/brands"
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 17

    brand_names = [
        brand["name"]
        for brand in items
    ]

    assert brand_names == sorted(
    brand_names,
    key=str.casefold,
)

    assert "Apple" in brand_names
    assert "Samsung" in brand_names
    assert "Xiaomi" in brand_names

    assert all(
        brand["is_active"] is True
        for brand in items
    )


def test_categories_report_how_many_products_they_hold(
    client: TestClient,
    database_session: Session,
) -> None:
    """Each category gives the count the product list returns for it.

    A parent counts the products of the categories under it, inactive
    products are not counted, and a category with none reports 0.
    """

    suffix = uuid4().hex[:10]
    parent = Category(name=f"Count Parent {suffix}", slug=f"count-parent-{suffix}")
    database_session.add(parent)
    database_session.flush()
    child = Category(name=f"Count Child {suffix}", slug=f"count-child-{suffix}", parent_id=parent.id)
    empty = Category(name=f"Count Empty {suffix}", slug=f"count-empty-{suffix}", parent_id=parent.id)
    brand = Brand(name=f"Count Brand {suffix}", slug=f"count-brand-{suffix}")
    database_session.add_all([child, empty, brand])
    database_session.flush()

    def product(category: Category, number: int, *, is_active: bool = True) -> CanonicalProduct:
        return CanonicalProduct(
            category_id=category.id,
            brand_id=brand.id,
            name=f"Count Product {number} {suffix}",
            slug=f"count-product-{number}-{suffix}",
            is_active=is_active,
        )

    products = [
        product(child, 1),
        product(child, 2),
        product(child, 3, is_active=False),
        product(parent, 4),
    ]
    database_session.add_all(products)
    database_session.commit()

    try:
        response = client.get("/api/v1/categories")

        assert response.status_code == 200
        counts = {
            category["slug"]: category["product_count"]
            for category in response.json()["items"]
        }
        assert counts[child.slug] == 2
        assert counts[empty.slug] == 0
        assert counts[parent.slug] == 3

        for category in (parent, child, empty):
            listed = client.get(
                "/api/v1/products",
                params={"category_slug": category.slug},
            )
            assert listed.json()["total"] == counts[category.slug]
    finally:
        # Products first, then children before their parent: the foreign
        # keys forbid any other order.
        for rows in (products, [child, empty], [parent, brand]):
            for row in rows:
                database_session.delete(row)
            database_session.flush()
        database_session.commit()
