"""Onboarding: client invitations and entity requests

Revision ID: c7f2a914be05
Revises: b4c1e7a90d32
Create Date: 2026-11-29

Two tables for docs/PRODUCT_DIRECTION.md section E. Both are new and
start empty; nothing is backfilled, because there is nothing to
backfill -- every account that exists was created by an operator by
hand, which is the thing this replaces.
"""
from alembic import op
import sqlalchemy as sa

revision = "c7f2a914be05"
down_revision = "b4c1e7a90d32"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "client_invitations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("organisation_name", sa.String(length=255), nullable=True),
        sa.Column("plan", sa.Enum(
            "FREE", "BASIC", "PRO", "POLITICAL_DEFENSE", "CAMPAIGN", "ENTERPRISE",
            name="subscriptionplan",
        ), nullable=True),
        sa.Column("country_code", sa.String(length=10), nullable=False),
        sa.Column("language", sa.String(length=10), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.Enum(
            "pending", "accepted", "revoked", name="invitationstatus",
        ), nullable=False),
        sa.Column("invited_by", sa.String(length=255), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("client_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_client_invitations_email", "client_invitations", ["email"])
    op.create_index(
        "ix_client_invitations_token_hash", "client_invitations",
        ["token_hash"], unique=True,
    )
    op.create_index("ix_client_invitations_status", "client_invitations", ["status"])
    op.create_index(
        "ix_client_invitations_expires_at", "client_invitations", ["expires_at"]
    )
    op.create_index(
        "ix_client_invitations_client_id", "client_invitations", ["client_id"]
    )

    op.create_table(
        "entity_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("client_id", sa.Integer(), nullable=False),
        sa.Column("requested_by_user_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("entity_type", sa.Enum(
            "PERSON", "ORGANIZATION", "LOCATION", "EVENT", "OTHER",
            name="entitytype",
        ), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.Enum(
            "pending", "approved", "declined", name="entityrequeststatus",
        ), nullable=False),
        sa.Column("watchlist_item_id", sa.Integer(), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("decided_by", sa.String(length=255), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"]),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["watchlist_item_id"], ["client_watchlist_items.id"]
        ),
        sa.ForeignKeyConstraint(["entity_id"], ["entities.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in (
        "client_id", "requested_by_user_id", "status", "watchlist_item_id",
        "entity_id", "created_at",
    ):
        op.create_index(f"ix_entity_requests_{column}", "entity_requests", [column])


def downgrade() -> None:
    op.drop_table("entity_requests")
    op.drop_table("client_invitations")
