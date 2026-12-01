"""m8 async: file_index / alert

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-27

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MYSQL_TABLE_KWARGS = {
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


def upgrade() -> None:
    op.create_table(
        "file_index",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("file_id", sa.BigInteger(), nullable=False),
        sa.Column("space_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.BigInteger(), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_index")),
        sa.UniqueConstraint("file_id", name=op.f("uq_file_index_file_id")),
        **MYSQL_TABLE_KWARGS,
    )
    op.execute(
        "CREATE FULLTEXT INDEX ft_file_index_content ON file_index (content_text) WITH PARSER ngram"
    )
    op.create_table(
        "alert",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("detail", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert")),
        **MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_alert_status_created", "alert", ["status", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_alert_status_created", table_name="alert")
    op.drop_table("alert")
    op.execute("DROP INDEX ft_file_index_content ON file_index")
    op.drop_table("file_index")
