import os
import sys
from logging.config import fileConfig
from urllib.parse import quote

from sqlalchemy import (
    BigInteger,
    Column,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    pool,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

# Import our database models metadata for autogenerate
# Since we use raw SQL, we'll create a minimal metadata reflecting the schema
target_metadata = MetaData(schema="public")

# Styles table
Table(
    "styles",
    target_metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default="gen_random_uuid()"),
    Column("user_id", UUID(as_uuid=True), nullable=False),
    Column("name", Text, nullable=False, server_default="Стиль"),
    Column("css", Text, nullable=False, server_default=""),
    Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default="now()"),
    Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default="now()"),
    UniqueConstraint("user_id", "name", name="styles_user_name_idx"),
    Index("styles_user_updated_idx", "user_id", "updated_at"),
    schema="public",
)

# Decks table
Table(
    "decks",
    target_metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default="gen_random_uuid()"),
    Column("user_id", UUID(as_uuid=True), nullable=False),
    Column("parent_id", UUID(as_uuid=True), nullable=True),
    Column("style_id", UUID(as_uuid=True), nullable=True),
    Column("title", Text, nullable=False, server_default="Моя колода"),
    Column("state", Text, nullable=False, server_default="draft"),
    Column("anki_deck_id", BigInteger, unique=True, nullable=True),
    Column("anki_model_id", BigInteger, unique=True, nullable=True),
    Column("model_name", Text, nullable=False, server_default=""),
    Column("field_names", JSONB, nullable=False, server_default="[]"),
    Column("css", Text, nullable=False, server_default=""),
    Column("templates", JSONB, nullable=False, server_default="[]"),
    Column("styles", JSONB, nullable=False, server_default='{"activeId": "", "items": []}'),
    Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default="now()"),
    Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default="now()"),
    Column("published_at", TIMESTAMP(timezone=True), nullable=True),
    Index("decks_user_id_idx", "user_id"),
    Index("decks_parent_id_idx", "parent_id"),
    Index("decks_state_idx", "user_id", "state"),
    Index("decks_style_id_idx", "style_id"),
    # Unique sibling title index: user_id + COALESCE(parent_id, zero_uuid) + lower(title)
    # Note: COALESCE in index needs special handling, we'll use a raw SQL index in migration
    schema="public",
)

# Notes table
Table(
    "notes",
    target_metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default="gen_random_uuid()"),
    Column("deck_id", UUID(as_uuid=True), nullable=False),
    Column("guid", Text, nullable=False),
    Column("field_values", JSONB, nullable=False, server_default="{}"),
    Column("position", Integer, nullable=False, server_default="0"),
    Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default="now()"),
    Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default="now()"),
    UniqueConstraint("deck_id", "guid", name="notes_deck_id_guid_key"),
    Index("notes_deck_id_idx", "deck_id"),
    Index("notes_updated_idx", "deck_id", "updated_at"),
    schema="public",
)


def get_database_url(allow_dummy: bool = False) -> str:
    """Get database URL from environment, matching db.py logic."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        host = os.getenv("DB_HOST", "").strip()
        port = os.getenv("DB_PORT", "").strip()
        name = os.getenv("DB_NAME", "").strip()
        user = os.getenv("DB_USER", "").strip()
        password = os.getenv("DB_PASSWORD", "")
        if all((host, port, name, user, password)):
            url = (
                f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}"
                f"@{host}:{port}/{name}"
            )
    if not url:
        if allow_dummy:
            # Return a dummy URL for commands that don't need a real connection
            return "postgresql+asyncpg://dummy:dummy@localhost:5432/dummy"
        raise RuntimeError(
            "Database URL not configured. Set DATABASE_URL or DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD"
        )
    # Ensure postgresql:// scheme for asyncpg
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    # Use asyncpg driver
    if not url.startswith("postgresql+asyncpg://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = get_database_url(allow_dummy=True)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema="public",
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table_schema="public",
        # Include schemas in autogenerate
        include_schemas=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in 'online' mode with async engine."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_database_url(allow_dummy=True)

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    import asyncio

    asyncio.run(run_async_migrations())
