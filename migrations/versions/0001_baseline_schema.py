"""baseline schema

The schema as it was when migrations were introduced.

Databases created before Alembic (by the old create-on-startup code) already contain
these tables, some of them without the columns added later. This migration therefore
*adopts* them instead of failing: tables that exist are left alone, and the few columns
that older versions lacked are added. On a brand-new database it simply creates
everything. Either way the result is the same schema.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Columns that "items" gained over time; old databases may miss them.
ITEM_COLUMNS_ADDED_LATER = [
    ("image_url", sa.String()),
    ("image_key", sa.String()),
    ("sort_order", sa.Integer()),
    ("discount_type", sa.String()),
    ("discount_value", sa.Float()),
    ("discount_starts_at", sa.DateTime()),
    ("discount_ends_at", sa.DateTime()),
]


def _create_restaurants():
    op.create_table(
        "restaurants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restaurants")),
    )


def _create_audit_logs():
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("restaurant_id", sa.Integer(), nullable=True),
        sa.Column("owner_email", sa.String(), nullable=True),
        sa.Column("action_type", sa.String(), nullable=False),
        sa.Column("object_type", sa.String(), nullable=False),
        sa.Column("object_id", sa.String(), nullable=True),
        sa.Column("object_name", sa.String(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_audit_logs_restaurant_id_restaurants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(op.f("ix_audit_logs_created_at"), "audit_logs", ["created_at"])
    op.create_index(op.f("ix_audit_logs_restaurant_id"), "audit_logs", ["restaurant_id"])


def _create_categories():
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("restaurant_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_categories_restaurant_id_restaurants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
    )


def _create_menu_views():
    op.create_table(
        "menu_views",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("restaurant_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_menu_views_restaurant_id_restaurants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_views")),
    )
    op.create_index(op.f("ix_menu_views_created_at"), "menu_views", ["created_at"])
    op.create_index(op.f("ix_menu_views_restaurant_id"), "menu_views", ["restaurant_id"])


def _create_owners():
    op.create_table(
        "owners",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("restaurant_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_owners_restaurant_id_restaurants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_owners")),
        sa.UniqueConstraint("email", name=op.f("uq_owners_email")),
    )


def _create_subcategories():
    op.create_table(
        "subcategories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_subcategories_category_id_categories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subcategories")),
    )


def _create_items():
    op.create_table(
        "items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("price", sa.Float(), nullable=True),
        sa.Column("is_available", sa.Boolean(), nullable=False),
        sa.Column("image_key", sa.String(), nullable=True),
        sa.Column("image_url", sa.String(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=True),
        sa.Column("discount_type", sa.String(), nullable=True),
        sa.Column("discount_value", sa.Float(), nullable=True),
        sa.Column("discount_starts_at", sa.DateTime(), nullable=True),
        sa.Column("discount_ends_at", sa.DateTime(), nullable=True),
        sa.Column("subcategory_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["subcategory_id"],
            ["subcategories.id"],
            name=op.f("fk_items_subcategory_id_subcategories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_items")),
    )


# Parents before children (foreign keys).
TABLES = [
    ("restaurants", _create_restaurants),
    ("audit_logs", _create_audit_logs),
    ("categories", _create_categories),
    ("menu_views", _create_menu_views),
    ("owners", _create_owners),
    ("subcategories", _create_subcategories),
    ("items", _create_items),
]


# Frozen copy of the naming rules the models use (see models/db.py): a migration must not
# change meaning when application code changes later.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
OWNERS_EMAIL_UNIQUE = "uq_owners_email"


def _name_owners_email_constraint(inspector):
    """Old databases have an unnamed (SQLite) or auto-named (PostgreSQL) unique constraint on
    owners.email. It already enforces uniqueness, but under another name than the models use,
    which would show up as a permanent difference. Give it the standard name."""
    current = [
        constraint
        for constraint in inspector.get_unique_constraints("owners")
        if constraint["column_names"] == ["email"]
    ]
    if not current or current[0]["name"] == OWNERS_EMAIL_UNIQUE:
        return
    if op.get_bind().dialect.name == "sqlite":
        # SQLite cannot rename a constraint: rebuild the table, naming constraints by rule.
        with op.batch_alter_table(
            "owners", recreate="always", naming_convention=NAMING_CONVENTION
        ):
            pass
    else:
        op.execute(
            sa.text(f'ALTER TABLE owners RENAME CONSTRAINT "{current[0]["name"]}" TO {OWNERS_EMAIL_UNIQUE}')
        )


def upgrade():
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names())

    for name, create in TABLES:
        if name not in existing:
            create()

    # Adopted from a database made before migrations existed: fix what differs.
    if "items" in existing:
        have = {column["name"] for column in inspector.get_columns("items")}
        with op.batch_alter_table("items") as batch:
            for column_name, column_type in ITEM_COLUMNS_ADDED_LATER:
                if column_name not in have:
                    batch.add_column(sa.Column(column_name, column_type, nullable=True))
    if "owners" in existing:
        _name_owners_email_constraint(inspector)


def downgrade():
    # Going back to "before the baseline" means an empty database: this DELETES ALL DATA.
    for name, _ in reversed(TABLES):
        op.drop_table(name)
