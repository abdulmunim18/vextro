"""merge the Member 3 ML tables into the main history

Revision ID: d9b2e6f4a1c7
Revises: c3d7a9e215f4, f8b5d241ab6c
Create Date: 2026-12-08

The Member 3 development database already has the review sentiment,
recommendation and demand forecast tables (revisions d4e8c91f2a73,
e7a2b35c9f81 and f8b5d241ab6c, branched from b3d7f20a6c81). Merging the two
lines lets `alembic upgrade head` bring both that database and a main database
up to date without dropping or rewriting anything.
"""

from typing import Sequence, Union


revision: str = "d9b2e6f4a1c7"
down_revision: Union[str, Sequence[str], None] = ("c3d7a9e215f4", "f8b5d241ab6c")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
