from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import MetaData

# Explicit constraint names. Without them each database invents its own names, and a later
# migration cannot reliably drop or change a constraint (especially on SQLite).
# Never change these patterns once migrations exist: the names are part of the schema.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

db = SQLAlchemy(metadata=MetaData(naming_convention=NAMING_CONVENTION))
