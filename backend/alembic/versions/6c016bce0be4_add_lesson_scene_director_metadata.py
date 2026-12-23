"""add lesson scene director metadata

Revision ID: 6c016bce0be4
Revises: a1b2c3d4e5f6
Create Date: 2026-12-23 15:32:19.782115

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "6c016bce0be4"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "lesson_scenes",
        sa.Column("director_metadata_json", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("lesson_scenes", "director_metadata_json")