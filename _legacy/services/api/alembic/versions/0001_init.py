"""init schema

Revision ID: 0001_init
Revises:
Create Date: 2026-08-26

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # sys_group
    op.create_table(
        "sys_group",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("num", sa.String(length=8), nullable=False, comment='编号，如 "01"'),
        sa.Column("title", sa.String(length=64), nullable=False, comment="中文标题"),
        sa.Column("subtitle", sa.String(length=128), nullable=True, comment="英文副标题"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("num", name="uq_sys_group_num"),
    )

    # sys_item
    op.create_table(
        "sys_item",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False, comment="中文名称"),
        sa.Column(
            "icon",
            sa.String(length=64),
            nullable=False,
            server_default="fas fa-robot",
            comment="FontAwesome 图标 class",
        ),
        sa.Column("url", sa.String(length=512), nullable=True, comment="直达地址"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["group_id"], ["sys_group.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("group_id", "name", name="uq_sys_item_group_name"),
    )
    op.create_index("idx_sys_item_group_active", "sys_item", ["group_id", "is_active"])

    # task
    op.create_table(
        "task",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("owner", sa.String(length=64), nullable=True),
        sa.Column("track", sa.String(length=16), nullable=False, server_default="domestic"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("deadline", sa.String(length=16), nullable=True, comment='如 "2028-Q1"'),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1", comment="乐观锁版本"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("track IN ('domestic','overseas')", name="ck_task_track"),
        sa.CheckConstraint("status IN ('pending','progress','done','risk')", name="ck_task_status"),
    )
    op.create_index("idx_task_track_status", "task", ["track", "status"])

    # kpi_snapshot
    op.create_table(
        "kpi_snapshot",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=32), nullable=False, comment='如 "compute"'),
        sa.Column("label", sa.String(length=64), nullable=False, comment="中文标签"),
        sa.Column("value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("unit", sa.String(length=16), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_kpi_code_time", "kpi_snapshot", ["code", "captured_at"])

    # survey_submission
    op.create_table(
        "survey_submission",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("dept", sa.String(length=64), nullable=True),
        sa.Column("name", sa.String(length=64), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("submit_date", sa.Date(), nullable=True),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("submitter_ip", sa.String(length=45), nullable=True),
    )
    # 24 个业务字段（A1..F4）
    answer_fields = [
        "a1", "a2", "a3", "a4",
        "b1", "b2", "b3", "b4", "b5", "b6",
        "c1", "c2", "c3", "c4",
        "d1", "d2", "d3", "d4",
        "e1", "e2", "e3",
        "f1", "f2", "f3", "f4",
    ]
    for f in answer_fields:
        op.add_column("survey_submission", sa.Column(f, sa.Text(), nullable=True))

    # audit_log
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("actor", sa.String(length=64), nullable=False, server_default="admin"),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("resource", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=32), nullable=True),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("ua", sa.String(length=256), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_audit_resource", "audit_log", ["resource", "resource_id"])
    op.create_index("idx_audit_time", "audit_log", ["created_at"])


def downgrade() -> None:
    op.drop_index("idx_audit_time", table_name="audit_log")
    op.drop_index("idx_audit_resource", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("survey_submission")
    op.drop_index("idx_kpi_code_time", table_name="kpi_snapshot")
    op.drop_table("kpi_snapshot")
    op.drop_index("idx_task_track_status", table_name="task")
    op.drop_table("task")
    op.drop_index("idx_sys_item_group_active", table_name="sys_item")
    op.drop_table("sys_item")
    op.drop_table("sys_group")
