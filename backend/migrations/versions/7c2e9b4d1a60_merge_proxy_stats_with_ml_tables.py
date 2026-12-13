"""merge the proxy stats on scrape runs with the ML tables

Revision ID: 7c2e9b4d1a60
Revises: e4c9a1f7b352, e5b1c7d93a20
Create Date: 2026-12-13

The proxy stats migration (e5b1c7d93a20) and the ML and session id line
(ending in e4c9a1f7b352) both branched from c3d7a9e215f4. Merging them
gives the history one head again, so ``alembic upgrade head`` works on a new
database and on one that already has either line. No table is changed.
"""

from typing import Sequence, Union


revision: str = "7c2e9b4d1a60"
down_revision: Union[str, Sequence[str], None] = ("e4c9a1f7b352", "e5b1c7d93a20")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
