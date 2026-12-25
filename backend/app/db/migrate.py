"""Additive schema upgrade: creates missing tables, nullable columns and indexes.

It never drops, renames or rewrites anything, so it is safe to run on a live database and
safe to run again. Works on PostgreSQL, MySQL and SQLite.
"""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.db.session import Base


def pending_changes(engine: Engine) -> list[tuple[str, str]]:
    """[(description, SQL)] for columns and indexes the database does not have yet."""
    import app.models  # noqa: F401  (registers every table)

    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    quote = engine.dialect.identifier_preparer.quote
    changes = []
    for table in Base.metadata.sorted_tables:
        if table.name not in existing:
            continue
        have = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in have:
                continue
            if not column.nullable:
                raise RuntimeError(
                    f"{table.name}.{column.name} is required and cannot be added automatically."
                )
            kind = column.type.compile(engine.dialect)
            sql = f"ALTER TABLE {quote(table.name)} ADD COLUMN {quote(column.name)} {kind}"
            changes.append((f"add {table.name}.{column.name}", sql))
        indexed = {i["name"] for i in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name not in indexed:
                columns = ", ".join(quote(c.name) for c in index.columns)
                changes.append((
                    f"add index {index.name}",
                    f"CREATE INDEX {quote(index.name)} ON {quote(table.name)} ({columns})",
                ))
    return changes


def upgrade(engine: Engine, dry_run: bool = False) -> list[str]:
    import app.models  # noqa: F401

    missing = [
        t.name for t in Base.metadata.sorted_tables
        if t.name not in set(inspect(engine).get_table_names())
    ]
    done = [f"create table {name}" for name in missing]
    changes = pending_changes(engine)
    if not dry_run:
        Base.metadata.create_all(bind=engine)
        with engine.begin() as connection:
            for _, sql in changes:
                connection.execute(text(sql))
    return done + [description for description, _ in changes]
