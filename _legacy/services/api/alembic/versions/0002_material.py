"""add material tables (资料看板库)

Revision ID: 0002_material
Revises: 0001_init
Create Date: 2026-09-05

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_material"
down_revision: Union[str, None] = "0001_init"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "material_file",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("ext", sa.String(length=16), server_default=""),
        sa.Column("kind", sa.String(length=16), server_default="other"),
        sa.Column("size", sa.Integer(), server_default="0"),
        sa.Column("category", sa.String(length=32), server_default="其他"),
        sa.Column("stored_name", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "material_board",
        sa.Column("id", sa.String(length=40), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("client", sa.String(length=128), server_default=""),
        sa.Column("note", sa.String(length=255), server_default=""),
        sa.Column("material_ids", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("material_board")
    op.drop_table("material_file")
