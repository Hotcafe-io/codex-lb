"""add discord account alert settings and alert state table

Revision ID: 20260706_000000_add_discord_account_alerts
Revises: 20260607_000000_merge_weekly_monthly_useragent_heads
Create Date: 2026-07-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

# revision identifiers, used by Alembic.
revision = "20260706_000000_add_discord_account_alerts"
down_revision = "20260607_000000_merge_weekly_monthly_useragent_heads"
branch_labels = None
depends_on = None


def _table_exists(connection: Connection, table_name: str) -> bool:
    inspector = sa.inspect(connection)
    return inspector.has_table(table_name)


def _columns(connection: Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(connection)
    if not inspector.has_table(table_name):
        return set()
    return {str(column["name"]) for column in inspector.get_columns(table_name) if column.get("name") is not None}


def _add_column(table: str, column: sa.Column, existing: set[str]) -> None:
    if column.name in existing:
        return
    with op.batch_alter_table(table) as batch_op:
        batch_op.add_column(column)


def upgrade() -> None:
    bind = op.get_bind()

    if _table_exists(bind, "dashboard_settings"):
        columns = _columns(bind, "dashboard_settings")
        _add_column(
            "dashboard_settings",
            sa.Column(
                "discord_alerts_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            columns,
        )
        _add_column(
            "dashboard_settings",
            sa.Column("discord_webhook_url", sa.Text(), nullable=True),
            columns,
        )
        _add_column(
            "dashboard_settings",
            sa.Column(
                "discord_alert_usage_threshold_pct",
                sa.Float(),
                nullable=False,
                server_default=sa.text("95.0"),
            ),
            columns,
        )
        _add_column(
            "dashboard_settings",
            sa.Column(
                "discord_alert_on_usage",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            columns,
        )
        _add_column(
            "dashboard_settings",
            sa.Column(
                "discord_alert_on_needs_login",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            columns,
        )
        _add_column(
            "dashboard_settings",
            sa.Column(
                "discord_alert_on_plan_downgrade",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            columns,
        )
        _add_column(
            "dashboard_settings",
            sa.Column(
                "discord_alert_on_account_connected",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            columns,
        )

    if not _table_exists(bind, "account_alert_state"):
        op.create_table(
            "account_alert_state",
            sa.Column(
                "account_id",
                sa.String(),
                sa.ForeignKey("accounts.id", ondelete="CASCADE"),
                primary_key=True,
                nullable=False,
            ),
            sa.Column("alert_kind", sa.String(), primary_key=True, nullable=False),
            sa.Column("signature", sa.Text(), nullable=True),
            sa.Column(
                "sent_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()

    if _table_exists(bind, "account_alert_state"):
        op.drop_table("account_alert_state")

    if _table_exists(bind, "dashboard_settings"):
        columns = _columns(bind, "dashboard_settings")
        drop_columns = [
            "discord_alert_on_account_connected",
            "discord_alert_on_plan_downgrade",
            "discord_alert_on_needs_login",
            "discord_alert_on_usage",
            "discord_alert_usage_threshold_pct",
            "discord_webhook_url",
            "discord_alerts_enabled",
        ]
        present = [name for name in drop_columns if name in columns]
        if present:
            with op.batch_alter_table("dashboard_settings") as batch_op:
                for name in present:
                    batch_op.drop_column(name)
