from alembic import op
import sqlalchemy as sa
import math

revision = "0006_review_budget"
down_revision = "0005_reconcile_pending_review_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    rounds = bind.execute(
        sa.text(
            """
            SELECT rr.id, rr.dataset_version_id, dv.sample_count
            FROM review_rounds rr
            JOIN dataset_versions dv ON dv.id = rr.dataset_version_id
            JOIN datasets d ON d.id = dv.dataset_id
            WHERE rr.status IN ('active', 'pending')
              AND rr.reviewed_count = 0
              AND d.id <> 'ds-cifar10'
              AND dv.sample_count <= 1000
            ORDER BY rr.created_at
            """
        )
    ).mappings().all()

    for row in rounds:
        sample_count = int(row["sample_count"] or 0)
        if sample_count <= 0:
            continue
        budget = min(sample_count, max(1, min(500, math.ceil(sample_count * 0.10))))
        queue_rows = bind.execute(
            sa.text(
                """
                SELECT id
                FROM review_queue
                WHERE review_round_id = :round_id
                  AND COALESCE(queue_status, 'pending') = 'pending'
                ORDER BY rank ASC, id ASC
                """
            ),
            {"round_id": row["id"]},
        ).scalars().all()
        if len(queue_rows) <= budget:
            continue

        for queue_id in queue_rows[budget:]:
            bind.execute(
                sa.text("DELETE FROM review_queue WHERE id = :queue_id"),
                {"queue_id": queue_id},
            )

        evidence_count = bind.execute(
            sa.text(
                """
                SELECT COUNT(*)
                FROM sample_evidence se
                JOIN dataset_samples ds ON ds.id = se.sample_id
                WHERE ds.dataset_version_id = :version_id
                """
            ),
            {"version_id": row["dataset_version_id"]},
        ).scalar_one()
        candidate_pool = int(evidence_count or sample_count)

        bind.execute(
            sa.text(
                """
                UPDATE review_rounds
                SET selected_count = :selected_count,
                    candidate_pool_count = :candidate_pool_count,
                    reviewed_count = 0,
                    corrected_count = 0,
                    kept_count = 0,
                    disagreed_count = 0,
                    status = 'active'
                WHERE id = :round_id
                """
            ),
            {
                "selected_count": budget,
                "candidate_pool_count": candidate_pool,
                "round_id": row["id"],
            },
        )


def downgrade() -> None:
    # Queue rows intentionally removed by this safety migration are not recreated.
    pass
