"""
The new database is built only by Alembic (start.sh runs `alembic upgrade head` and
nothing else), while every other test builds its tables with create_all. This is the
check that the migrations still produce exactly what the models describe.
"""
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect
from sqlmodel import SQLModel

import app.models  # noqa: F401

BACKEND_DIR = Path(__file__).resolve().parent.parent


def migrate_empty_database(database_path: Path):
    engine = create_engine(f"sqlite:///{database_path}")
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    return engine


def test_migrations_build_the_schema_the_models_describe(tmp_path):
    engine = migrate_empty_database(tmp_path / "migrated.db")

    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), SQLModel.metadata)

    assert differences == []


def test_inspection_photos_store_their_public_url(tmp_path):
    engine = migrate_empty_database(tmp_path / "migrated.db")

    columns = {column["name"] for column in inspect(engine).get_columns("inspection_photo")}

    assert "public_url" in columns
    assert "image_path" not in columns
