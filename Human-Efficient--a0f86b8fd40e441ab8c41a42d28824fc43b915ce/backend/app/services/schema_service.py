from __future__ import annotations

from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.schema import Column

from app.db.session import Base, engine
import app.models  # noqa: F401


# Columns that commonly changed between the user's locally installed project versions.
# They are explicitly backfilled with safe values after creation.
SAFE_BACKFILLS: dict[tuple[str, str], Any] = {
    ("review_queue", "queue_status"): "pending",
    ("review_queue", "priority_reason"): "",
    ("review_rounds", "candidate_pool_count"): 0,
    ("label_provenance", "decision"): "CORRECT",
    ("dataset_versions", "noise_source"): "not_available",
    ("sample_evidence", "prediction_source"): "training_set",
    ("sample_evidence", "top_margin"): 0.0,
    ("sample_evidence", "neighbor_support"): 0.0,
    ("sample_evidence", "decision_band"): "review",
}


def _sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("'", "''")
    return f"'{escaped}'"


def _server_default_for(column: Column) -> str | None:
    key = (column.table.name, column.name)
    if key in SAFE_BACKFILLS:
        return _sql_literal(SAFE_BACKFILLS[key])
    if column.nullable:
        return None
    if getattr(column.type, "python_type", None) in (int, float):
        return "0"
    if getattr(column.type, "python_type", None) is bool:
        return "FALSE"
    if "DateTime" in type(column.type).__name__:
        return "CURRENT_TIMESTAMP"
    if getattr(column.type, "python_type", None) is str:
        return "''"
    # For unfamiliar types, adding as nullable is safer than failing startup.
    return None


def _qualified_name(bind, name: str) -> str:
    return bind.dialect.identifier_preparer.quote(name)


def _add_missing_column(bind: Connection, table_name: str, column: Column) -> bool:
    inspector = inspect(bind)
    current = {c["name"] for c in inspector.get_columns(table_name)}
    if column.name in current:
        return False

    type_sql = column.type.compile(dialect=bind.dialect)
    quoted_table = _qualified_name(bind, table_name)
    quoted_column = _qualified_name(bind, column.name)
    ddl = f"ALTER TABLE {quoted_table} ADD COLUMN {quoted_column} {type_sql}"

    default_sql = _server_default_for(column)
    if default_sql is not None:
        ddl += f" DEFAULT {default_sql}"
        # Keep old rows valid, but don't force the runtime to depend on a DB default.
        if column.nullable is False:
            ddl += " NOT NULL"

    bind.execute(text(ddl))
    return True


def ensure_runtime_schema(bind: Connection | Engine | None = None) -> dict[str, Any]:
    """Create missing runtime tables/columns and return a diagnostic report.

    The application has had several local project versions. A database created by an
    earlier version can have the correct Alembic revision but still miss a table or
    column because older revisions relied on SQLAlchemy create_all(). This helper makes
    the runtime self-healing for local development without deleting user data.
    """
    target = bind or engine
    created_tables: list[str] = []
    added_columns: list[str] = []
    errors: list[str] = []

    # Missing tables are safe to create because create_all only creates absent tables.
    try:
        Base.metadata.create_all(bind=target)
    except Exception as exc:  # pragma: no cover
        errors.append(f"create_all: {type(exc).__name__}: {exc}")
        return diagnostics(target, created_tables, added_columns, errors)

    with target.begin() if isinstance(target, Engine) else target.begin() as conn:
        before = set(inspect(conn).get_table_names())
        Base.metadata.create_all(bind=conn)
        after = set(inspect(conn).get_table_names())
        created_tables.extend(sorted(after - before))

        table_names = set(after)
        for table in Base.metadata.sorted_tables:
            if table.name not in table_names:
                continue
            for column in table.columns:
                # Add missing scalar columns. Foreign-key columns are allowed to be nullable
                # during repair; adding an FK constraint to old production-like data is not
                # necessary for this local research application and could make startup fail.
                try:
                    if _add_missing_column(conn, table.name, column):
                        added_columns.append(f"{table.name}.{column.name}")
                except Exception as exc:  # pragma: no cover
                    errors.append(
                        f"add_column {table.name}.{column.name}: {type(exc).__name__}: {exc}"
                    )

        # Backfill known upgrade columns for legacy databases.
        for (table_name, column_name), value in SAFE_BACKFILLS.items():
            if table_name not in table_names:
                continue
            try:
                conn.execute(
                    text(
                        f"UPDATE {_qualified_name(conn, table_name)} "
                        f"SET {_qualified_name(conn, column_name)} = :value "
                        f"WHERE {_qualified_name(conn, column_name)} IS NULL"
                    ),
                    {"value": value},
                )
            except Exception as exc:  # pragma: no cover
                errors.append(
                    f"backfill {table_name}.{column_name}: {type(exc).__name__}: {exc}"
                )

    return diagnostics(target, created_tables, added_columns, errors)


def diagnostics(
    target: Connection | Engine,
    created_tables: list[str] | None = None,
    added_columns: list[str] | None = None,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    bind = target
    inspector = inspect(bind)
    present_tables = set(inspector.get_table_names())
    required_tables = {table.name for table in Base.metadata.sorted_tables}
    missing_tables = sorted(required_tables - present_tables)

    missing_columns: dict[str, list[str]] = {}
    for table in Base.metadata.sorted_tables:
        if table.name not in present_tables:
            continue
        current = {c["name"] for c in inspector.get_columns(table.name)}
        missing = sorted({column.name for column in table.columns} - current)
        if missing:
            missing_columns[table.name] = missing

    return {
        "ready": not missing_tables and not missing_columns and not (errors or []),
        "missing_tables": missing_tables,
        "missing_columns": missing_columns,
        "created_tables": sorted(created_tables or []),
        "added_columns": sorted(added_columns or []),
        "errors": list(errors or []),
    }
