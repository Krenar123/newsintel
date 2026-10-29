"""Alembic environment wired to the application's own settings and models."""

from logging.config import fileConfig

from alembic import context

from config import settings
from src.models.database import Base, get_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Base.metadata only knows the models whose modules have been imported, and
# the alert tables live outside src/models. Importing every such module here
# stops autogenerate from quietly leaving tables out of a migration.
import src.processing.alerts  # noqa: F401,E402  (Alert, AlertNotification)

target_metadata = Base.metadata


def _database_url() -> str:
    # -x url=... wins, so a migration can be aimed at another database.
    return context.get_x_argument(as_dictionary=True).get("url") or settings.database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = get_engine(_database_url())
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            # SQLite cannot ALTER in place; batch mode rebuilds the table.
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
