"""add fashion, cosmetics, shoes and the rest of the shop categories

Revision ID: c4d8e2a91f70
Revises: e8b4c2a6d913
Create Date: 2026-11-23

The catalogue had electronics and home appliances. This adds the rest of
the shopper-facing list so the site offers 40 categories: phones and the
other devices already present, plus watches, fashion, cosmetics, shoes
and home living.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4d8e2a91f70"
down_revision: Union[str, Sequence[str], None] = "e8b4c2a6d913"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Devices filed under the existing Electronics parent. That parent stays
# hidden in the shopper filter, so these appear beside Mobile Phones.
ELECTRONICS_CHILDREN = (
    ("Cameras", "cameras"),
    ("Gaming", "gaming"),
    ("Monitors", "monitors"),
    ("Printers", "printers"),
)

# Each group is a shown parent and the categories nested under it.
SHOP_GROUPS = (
    (
        "Fashion",
        "fashion",
        (
            ("Men's Clothing", "mens-clothing"),
            ("Women's Clothing", "womens-clothing"),
            ("Kids' Clothing", "kids-clothing"),
            ("Watches", "watches"),
            ("Bags & Luggage", "bags-and-luggage"),
            ("Jewellery", "jewellery"),
            ("Sunglasses", "sunglasses"),
        ),
    ),
    (
        "Cosmetics",
        "cosmetics",
        (
            ("Makeup", "makeup"),
            ("Skincare", "skincare"),
            ("Hair Care", "hair-care"),
            ("Fragrances", "fragrances"),
            ("Personal Care", "personal-care"),
        ),
    ),
    (
        "Shoes",
        "shoes",
        (
            ("Sneakers", "sneakers"),
            ("Sandals", "sandals"),
            ("Formal Shoes", "formal-shoes"),
            ("Kids' Shoes", "kids-shoes"),
        ),
    ),
    (
        "Home & Living",
        "home-and-living",
        (
            ("Furniture", "furniture"),
            ("Kitchen & Dining", "kitchen"),
            ("Bedding", "bedding"),
        ),
    ),
)

_INSERT_PARENT = sa.text(
    """
    INSERT INTO categories (name, slug, is_active)
    VALUES (:name, :slug, TRUE)
    ON CONFLICT (slug) DO UPDATE SET is_active = TRUE
    """
)
_INSERT_CHILD = sa.text(
    """
    INSERT INTO categories (parent_id, name, slug, is_active)
    SELECT parent.id, :name, :slug, TRUE
    FROM categories AS parent
    WHERE parent.slug = :parent_slug
    ON CONFLICT (slug) DO UPDATE SET is_active = TRUE
    """
)


def _new_slugs() -> tuple[str, ...]:
    slugs = [slug for _, slug in ELECTRONICS_CHILDREN]
    for _name, parent_slug, children in SHOP_GROUPS:
        slugs.append(parent_slug)
        slugs.extend(slug for _, slug in children)
    return tuple(slugs)


def upgrade() -> None:
    connection = op.get_bind()
    for name, slug in ELECTRONICS_CHILDREN:
        connection.execute(
            _INSERT_CHILD,
            {"name": name, "slug": slug, "parent_slug": "electronics"},
        )
    for name, slug, children in SHOP_GROUPS:
        connection.execute(_INSERT_PARENT, {"name": name, "slug": slug})
        for child_name, child_slug in children:
            connection.execute(
                _INSERT_CHILD,
                {"name": child_name, "slug": child_slug, "parent_slug": slug},
            )


def downgrade() -> None:
    # Products filed under these stay; the categories are only switched off.
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE categories SET is_active = false WHERE slug IN :slugs"
        ).bindparams(sa.bindparam("slugs", expanding=True)),
        {"slugs": list(_new_slugs())},
    )
