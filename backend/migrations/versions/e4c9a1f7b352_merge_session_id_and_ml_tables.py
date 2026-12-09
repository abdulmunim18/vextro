"""merge the refresh token session id with the ML tables

Revision ID: e4c9a1f7b352
Revises: b7e3d9a4c1f2, d5e1b7c3a208
Create Date: 2026-12-09

Both lines branched from c3d7a9e215f4. Merging them keeps a database that
already has ``refresh_tokens.session_id`` upgradeable with
``alembic upgrade head`` without rewriting either line.
"""

from typing import Sequence, Union


revision: str = "e4c9a1f7b352"
down_revision: Union[str, Sequence[str], None] = ("b7e3d9a4c1f2", "d5e1b7c3a208")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
