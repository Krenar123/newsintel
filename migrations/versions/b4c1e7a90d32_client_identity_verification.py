"""client identity verification

Three columns on ``clients`` recording whether anybody established that
the account is the figure or office it names.

Deliberately not backfilled. Every existing client comes out of this
migration unverified, including the owner's own demo accounts, because
the alternative is writing "verified" into the column that decides who
may publish a statement in a politician's name on the strength of
nothing but the row already existing. An operator granting it afterwards
takes a minute; a wrong grant is a press release in somebody else's
mouth.

Revision ID: b4c1e7a90d32
Revises: 93364f9f4d01
Create Date: 2026-11-28 22:40:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b4c1e7a90d32'
down_revision: Union[str, None] = '93364f9f4d01'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.add_column(sa.Column(
            'identity_verified_at', sa.DateTime(), nullable=True,
            comment="When an operator established this account is who it says it is",
        ))
        batch_op.add_column(sa.Column('verified_by', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('verification_note', sa.Text(), nullable=True))
        batch_op.create_index(
            batch_op.f('ix_clients_identity_verified_at'),
            ['identity_verified_at'], unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_clients_identity_verified_at'))
        batch_op.drop_column('verification_note')
        batch_op.drop_column('verified_by')
        batch_op.drop_column('identity_verified_at')
