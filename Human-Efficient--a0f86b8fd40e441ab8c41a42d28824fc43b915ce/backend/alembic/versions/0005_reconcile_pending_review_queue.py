from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone

revision = "0005_reconcile_pending_review_queue"
down_revision = "0004_runtime_schema_sync"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Repair legacy/demo rounds where a completed research round still owns pending UI queue items.

    Older seeded/demo data recorded the completed Phase-9 research round as having 5,000
    reviewed samples while a small 25-item UI review queue was also attached to that same
    round. That made the UI display a contradictory 'completed' round with pending work.

    Preserve the historical round and move only the still-pending queue items into a new
    interactive HITL round. Newer real rounds are unaffected because they normally do not
    have pending queue items attached to a completed round.
    """
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT rr.id, rr.dataset_version_id, rr.round_number, rr.candidate_pool_count
            FROM review_rounds rr
            WHERE rr.status = 'completed'
              AND EXISTS (
                  SELECT 1
                  FROM review_queue rq
                  WHERE rq.review_round_id = rr.id
                    AND COALESCE(rq.queue_status, 'pending') = 'pending'
              )
            ORDER BY rr.created_at ASC
            """
        )
    ).mappings().all()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for row in rows:
        dataset_version_id = row["dataset_version_id"]
        old_round_id = row["id"]
        pending_count = bind.execute(
            sa.text(
                """
                SELECT COUNT(*)
                FROM review_queue
                WHERE review_round_id = :round_id
                  AND COALESCE(queue_status, 'pending') = 'pending'
                """
            ),
            {"round_id": old_round_id},
        ).scalar_one()
        if not pending_count:
            continue

        active_exists = bind.execute(
            sa.text(
                """
                SELECT 1
                FROM review_rounds rr
                WHERE rr.dataset_version_id = :dataset_version_id
                  AND rr.status IN ('active', 'pending')
                  AND EXISTS (
                      SELECT 1
                      FROM review_queue rq
                      WHERE rq.review_round_id = rr.id
                        AND COALESCE(rq.queue_status, 'pending') = 'pending'
                  )
                LIMIT 1
                """
            ),
            {"dataset_version_id": dataset_version_id},
        ).scalar_one_or_none()
        if active_exists:
            continue

        new_round_id = f"{old_round_id}-hitl"
        existing = bind.execute(
            sa.text("SELECT 1 FROM review_rounds WHERE id = :round_id"),
            {"round_id": new_round_id},
        ).scalar_one_or_none()
        if existing:
            continue

        base_number = str(row["round_number"] or "R1")
        hitl_number = f"{base_number}-HITL"
        candidate_pool = int(row["candidate_pool_count"] or pending_count)

        bind.execute(
            sa.text(
                """
                INSERT INTO review_rounds
                    (id, dataset_version_id, round_number, status, selected_count,
                     candidate_pool_count, reviewed_count, corrected_count,
                     kept_count, disagreed_count, created_at)
                VALUES
                    (:id, :dataset_version_id, :round_number, 'active', :selected_count,
                     :candidate_pool_count, 0, 0, 0, 0, :created_at)
                """
            ),
            {
                "id": new_round_id,
                "dataset_version_id": dataset_version_id,
                "round_number": hitl_number,
                "selected_count": int(pending_count),
                "candidate_pool_count": candidate_pool,
                "created_at": now,
            },
        )

        bind.execute(
            sa.text(
                """
                UPDATE review_queue
                SET review_round_id = :new_round_id
                WHERE review_round_id = :old_round_id
                  AND COALESCE(queue_status, 'pending') = 'pending'
                """
            ),
            {"new_round_id": new_round_id, "old_round_id": old_round_id},
        )


def downgrade() -> None:
    # The historical round and its pending queue are intentionally preserved.
    # Reversing the reassignment would reintroduce the legacy inconsistent state.
    pass
