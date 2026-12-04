"""0015_phase2_1b2_remediation

Revision ID: 0015_phase2_1b2_remediation
Revises: 0014_bid_submissions
Create Date: 2026-12-05

Remediates Phase 2.1B.1 audit findings:
- P1-1: Separate tender_publications table (leaving tenders schema intact for Golden Demo) + read-only published tender RLS
- P1-2: Trusted tender-join bid_submissions SELECT policy & split tender_processing_jobs policies
- P2-1: Mutually exclusive XOR ck_processing_job_document_target & composite FK to bidder_documents
- P2-2: Self-supersession check & partial unique active submission index
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0015_phase2_1b2_remediation"
down_revision: Union[str, None] = "0014_bid_submissions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
SUPER_ADMIN_EXPR = "COALESCE(current_setting('app.is_super_admin', true), 'false') = 'true'"


def upgrade() -> None:
    # P1-1: Dedicated tender_publications table (zero schema changes to tenders)
    op.create_table(
        "tender_publications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tender_id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("is_published_for_bidding", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submission_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submission_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eligible_bidder_org_ids", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tender_id", name="uq_tender_publications_tender_id"),
    )
    op.create_index(op.f("ix_tender_publications_tender_id"), "tender_publications", ["tender_id"], unique=True)
    op.create_index(op.f("ix_tender_publications_organization_id"), "tender_publications", ["organization_id"], unique=False)
    op.create_index(op.f("ix_tender_publications_is_published_for_bidding"), "tender_publications", ["is_published_for_bidding"], unique=False)

    # P2-2: Self-supersession check & partial unique active-submission index
    op.create_check_constraint(
        "ck_bid_submission_no_self_supersede",
        "bid_submissions",
        "supersedes_submission_id IS NULL OR supersedes_submission_id <> id",
    )
    op.create_index(
        "uq_bid_submission_active_tender_org",
        "bid_submissions",
        ["tender_id", "bidder_organization_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('WITHDRAWN', 'SUPERSEDED')"),
    )

    # P2-1: Composite FK target + XOR check constraint on tender_processing_jobs
    op.create_unique_constraint("uq_bidder_doc_id_submission", "bidder_documents", ["id", "bid_submission_id"])
    op.drop_constraint("ck_processing_job_document_target", "tender_processing_jobs", type_="check")
    op.create_check_constraint(
        "ck_processing_job_document_target",
        "tender_processing_jobs",
        "((tender_document_id IS NOT NULL AND bidder_document_id IS NULL) OR "
        "(tender_document_id IS NULL AND bidder_document_id IS NOT NULL))",
    )
    op.create_foreign_key(
        "fk_processing_jobs_bidder_doc_submission",
        "tender_processing_jobs",
        "bidder_documents",
        ["bidder_document_id", "bid_submission_id"],
        ["id", "bid_submission_id"],
        ondelete="CASCADE",
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # tender_publications RLS: SELECT uses denormalized organization_id (breaks circular recursion with tenders_select_policy)
        op.execute("ALTER TABLE tender_publications ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE tender_publications FORCE ROW LEVEL SECURITY;")
        op.execute("DROP POLICY IF EXISTS tender_publications_select_policy ON tender_publications;")
        op.execute("DROP POLICY IF EXISTS tender_publications_write_policy ON tender_publications;")
        pub_owner = (
            f"(organization_id = {TENANT_ORG_EXPR} AND "
            f"EXISTS (SELECT 1 FROM tenders t WHERE t.id = tender_publications.tender_id AND t.organization_id = {TENANT_ORG_EXPR}))"
        )
        op.execute(
            f"CREATE POLICY tender_publications_select_policy ON tender_publications FOR SELECT USING ("
            f"{SUPER_ADMIN_EXPR} OR is_published_for_bidding = true OR organization_id = {TENANT_ORG_EXPR});"
        )
        op.execute(
            f"CREATE POLICY tender_publications_insert_policy ON tender_publications FOR INSERT WITH CHECK ({SUPER_ADMIN_EXPR} OR {pub_owner});"
        )
        op.execute(
            f"CREATE POLICY tender_publications_update_policy ON tender_publications FOR UPDATE USING ({SUPER_ADMIN_EXPR} OR {pub_owner}) WITH CHECK ({SUPER_ADMIN_EXPR} OR {pub_owner});"
        )
        op.execute(
            f"CREATE POLICY tender_publications_delete_policy ON tender_publications FOR DELETE USING ({SUPER_ADMIN_EXPR} OR {pub_owner});"
        )

        # P1-1: Split tenders RLS (SELECT includes published tenders via tender_publications; WRITE remains procuring org only)
        op.execute("DROP POLICY IF EXISTS tenant_isolation_tenders ON tenders;")
        op.execute("DROP POLICY IF EXISTS tenders_select_policy ON tenders;")
        op.execute("DROP POLICY IF EXISTS tenders_insert_policy ON tenders;")
        op.execute("DROP POLICY IF EXISTS tenders_update_policy ON tenders;")
        op.execute("DROP POLICY IF EXISTS tenders_delete_policy ON tenders;")
        op.execute(
            f"CREATE POLICY tenders_select_policy ON tenders FOR SELECT USING ("
            f"{SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR} OR EXISTS ("
            f"SELECT 1 FROM tender_publications tp WHERE tp.tender_id = tenders.id AND tp.is_published_for_bidding = true));"
        )
        op.execute(
            f"CREATE POLICY tenders_insert_policy ON tenders FOR INSERT WITH CHECK ("
            f"{SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR});"
        )
        op.execute(
            f"CREATE POLICY tenders_update_policy ON tenders FOR UPDATE "
            f"USING ({SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR}) "
            f"WITH CHECK ({SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR});"
        )
        op.execute(
            f"CREATE POLICY tenders_delete_policy ON tenders FOR DELETE "
            f"USING ({SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR});"
        )

        # P1-2A: Derive procuring-org SELECT authority from tenders.organization_id
        op.execute("DROP POLICY IF EXISTS bid_submissions_select_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_insert_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_update_policy ON bid_submissions;")
        op.execute(
            f"CREATE POLICY bid_submissions_select_policy ON bid_submissions FOR SELECT USING ("
            f"{SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR} OR EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = bid_submissions.tender_id AND t.organization_id = {TENANT_ORG_EXPR}));"
        )
        op.execute(
            f"CREATE POLICY bid_submissions_insert_policy ON bid_submissions FOR INSERT WITH CHECK ("
            f"{SUPER_ADMIN_EXPR} OR (bidder_organization_id = {TENANT_ORG_EXPR} AND EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = bid_submissions.tender_id AND t.organization_id = bid_submissions.procuring_organization_id)));"
        )
        op.execute(
            f"CREATE POLICY bid_submissions_update_policy ON bid_submissions FOR UPDATE "
            f"USING ({SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR}) "
            f"WITH CHECK ({SUPER_ADMIN_EXPR} OR (bidder_organization_id = {TENANT_ORG_EXPR} AND EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = bid_submissions.tender_id AND t.organization_id = bid_submissions.procuring_organization_id)));"
        )

        # P1-2B: Split tender_processing_jobs FOR ALL into operation-specific policies
        op.execute("DROP POLICY IF EXISTS tenant_isolation_tender_processing_jobs ON tender_processing_jobs;")
        op.execute("DROP POLICY IF EXISTS tender_processing_jobs_select_policy ON tender_processing_jobs;")
        op.execute("DROP POLICY IF EXISTS tender_processing_jobs_insert_policy ON tender_processing_jobs;")
        op.execute("DROP POLICY IF EXISTS tender_processing_jobs_update_policy ON tender_processing_jobs;")
        op.execute("DROP POLICY IF EXISTS tender_processing_jobs_delete_policy ON tender_processing_jobs;")

        job_select = (
            f"{SUPER_ADMIN_EXPR} OR "
            f"(bid_submission_id IS NULL AND EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = tender_processing_jobs.tender_id AND t.organization_id = {TENANT_ORG_EXPR})) OR "
            f"(bid_submission_id IS NOT NULL AND EXISTS ("
            f"SELECT 1 FROM bid_submissions bs JOIN tenders t ON t.id = bs.tender_id "
            f"WHERE bs.id = tender_processing_jobs.bid_submission_id "
            f"AND (bs.bidder_organization_id = {TENANT_ORG_EXPR} OR t.organization_id = {TENANT_ORG_EXPR})))"
        )
        job_write = (
            f"{SUPER_ADMIN_EXPR} OR "
            f"(bid_submission_id IS NULL AND EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = tender_processing_jobs.tender_id AND t.organization_id = {TENANT_ORG_EXPR})) OR "
            f"(bid_submission_id IS NOT NULL AND EXISTS ("
            f"SELECT 1 FROM bid_submissions bs WHERE bs.id = tender_processing_jobs.bid_submission_id "
            f"AND bs.bidder_organization_id = {TENANT_ORG_EXPR}))"
        )
        op.execute(f"CREATE POLICY tender_processing_jobs_select_policy ON tender_processing_jobs FOR SELECT USING ({job_select});")
        op.execute(f"CREATE POLICY tender_processing_jobs_insert_policy ON tender_processing_jobs FOR INSERT WITH CHECK ({job_write});")
        op.execute(f"CREATE POLICY tender_processing_jobs_update_policy ON tender_processing_jobs FOR UPDATE USING ({job_write}) WITH CHECK ({job_write});")
        op.execute(f"CREATE POLICY tender_processing_jobs_delete_policy ON tender_processing_jobs FOR DELETE USING ({job_write});")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for p in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS tender_processing_jobs_{p}_policy ON tender_processing_jobs;")
        job_policy = (
            f"{SUPER_ADMIN_EXPR} OR "
            f"(bid_submission_id IS NULL AND EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = tender_processing_jobs.tender_id AND t.organization_id = {TENANT_ORG_EXPR})) OR "
            f"(bid_submission_id IS NOT NULL AND EXISTS ("
            f"SELECT 1 FROM bid_submissions bs WHERE bs.id = tender_processing_jobs.bid_submission_id "
            f"AND (bs.bidder_organization_id = {TENANT_ORG_EXPR} OR bs.procuring_organization_id = {TENANT_ORG_EXPR})))"
        )
        op.execute(
            f"CREATE POLICY tenant_isolation_tender_processing_jobs ON tender_processing_jobs "
            f"USING ({job_policy}) WITH CHECK ({job_policy});"
        )

        op.execute("DROP POLICY IF EXISTS bid_submissions_select_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_insert_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_update_policy ON bid_submissions;")
        op.execute(
            f"CREATE POLICY bid_submissions_select_policy ON bid_submissions FOR SELECT USING ("
            f"{SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR} OR procuring_organization_id = {TENANT_ORG_EXPR});"
        )
        op.execute(
            f"CREATE POLICY bid_submissions_insert_policy ON bid_submissions FOR INSERT WITH CHECK ("
            f"{SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR});"
        )
        op.execute(
            f"CREATE POLICY bid_submissions_update_policy ON bid_submissions FOR UPDATE "
            f"USING ({SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR}) "
            f"WITH CHECK ({SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR});"
        )

        for p in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS tenders_{p}_policy ON tenders;")
        op.execute(
            f"CREATE POLICY tenant_isolation_tenders ON tenders "
            f"USING ({SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR}) "
            f"WITH CHECK ({SUPER_ADMIN_EXPR} OR organization_id = {TENANT_ORG_EXPR});"
        )

        for p in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS tender_publications_{p}_policy ON tender_publications;")
        op.execute("ALTER TABLE tender_publications NO FORCE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE tender_publications DISABLE ROW LEVEL SECURITY;")

    op.drop_constraint("fk_processing_jobs_bidder_doc_submission", "tender_processing_jobs", type_="foreignkey")
    op.drop_constraint("ck_processing_job_document_target", "tender_processing_jobs", type_="check")
    op.create_check_constraint(
        "ck_processing_job_document_target",
        "tender_processing_jobs",
        "(tender_document_id IS NOT NULL) OR (bidder_document_id IS NOT NULL)",
    )
    op.drop_constraint("uq_bidder_doc_id_submission", "bidder_documents", type_="unique")

    op.drop_index("uq_bid_submission_active_tender_org", table_name="bid_submissions")
    op.drop_constraint("ck_bid_submission_no_self_supersede", "bid_submissions", type_="check")

    op.drop_index(op.f("ix_tender_publications_is_published_for_bidding"), table_name="tender_publications")
    op.drop_index(op.f("ix_tender_publications_tender_id"), table_name="tender_publications")
    op.drop_table("tender_publications")
