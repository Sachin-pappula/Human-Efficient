from sqlalchemy import create_engine, text, inspect

from app.db.session import Base
import app.models  # noqa: F401
from app.services.schema_service import ensure_runtime_schema, diagnostics


def test_runtime_schema_repairs_missing_upgrade_columns(tmp_path):
    db_path = tmp_path / "legacy.sqlite"
    legacy_engine = create_engine(f"sqlite:///{db_path}", future=True)

    # Simulate a database created by an older project version.
    Base.metadata.create_all(legacy_engine)
    with legacy_engine.begin() as conn:
        conn.execute(text("ALTER TABLE dataset_versions DROP COLUMN noise_source"))
        conn.execute(text("DROP INDEX IF EXISTS ix_review_queue_queue_status"))
        conn.execute(text("ALTER TABLE review_queue DROP COLUMN priority_reason"))
        conn.execute(text("ALTER TABLE review_queue DROP COLUMN queue_status"))
        conn.execute(text("ALTER TABLE review_rounds DROP COLUMN candidate_pool_count"))
        conn.execute(text("ALTER TABLE label_provenance DROP COLUMN decision"))

    before = inspect(legacy_engine)
    assert "noise_source" not in {c["name"] for c in before.get_columns("dataset_versions")}

    report = ensure_runtime_schema(legacy_engine)
    assert report["ready"] is True
    assert "dataset_versions.noise_source" in report["added_columns"]
    assert "review_queue.queue_status" in report["added_columns"]
    assert "review_queue.priority_reason" in report["added_columns"]
    assert "review_rounds.candidate_pool_count" in report["added_columns"]
    assert "label_provenance.decision" in report["added_columns"]

    after = diagnostics(legacy_engine)
    assert after["ready"] is True
    legacy_engine.dispose()
