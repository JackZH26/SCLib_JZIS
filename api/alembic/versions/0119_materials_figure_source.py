"""Retain original-figure numerical sources as a distinct claim source kind."""

from alembic import op
from models.materials_source_kinds_v1 import downgrade_statements, upgrade_statements

revision = "0119_materials_figure_source"
down_revision = "0118_google_search"
branch_labels = None
depends_on = None


def upgrade():
    for sql in upgrade_statements():
        op.execute(sql)


def downgrade():
    for sql in downgrade_statements():
        op.execute(sql)
