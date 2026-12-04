"""0014_bid_submissions_and_documents

Revision ID: 0014_bid_submissions_and_documents
Revises: 0013_human_review_decisions
Create Date: 2026-12-04

Creates bid_submissions, bidder_documents, and bidder_document_pages tables,
extends tender_processing_jobs for BIDDER_PAGE_EXTRACTION, and enables
dual-tenant PostgreSQL FORCE ROW LEVEL SECURITY.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0014_bid_submissions"
down_revision: Union[str, None] = "0013_human_review_decisions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
SUPER_ADMIN_EXPR = "COALESCE(current_setting('app.is_super_admin', true), 'false') = 'true'"


def upgrade() -> None:
    op.create_table(
        "bid_submissions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tender_id", sa.UUID(), nullable=False),
        sa.Column("bidder_organization_id", sa.UUID(), nullable=False),
        sa.Column("procuring_organization_id", sa.UUID(), nullable=False),
        sa.Column("submission_reference", sa.String(length=64), nullable=False),
        sa.Column("submission_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_submission_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="DRAFT"),
        sa.Column("created_by_user_id", sa.UUID(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bidder_organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["procuring_organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supersedes_submission_id"], ["bid_submissions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tender_id", "submission_reference", name="uq_bid_submission_tender_ref"),
        sa.UniqueConstraint("tender_id", "bidder_organization_id", "submission_version", name="uq_bid_submission_tender_org_version"),
        sa.CheckConstraint("submission_version >= 1", name="ck_bid_submission_version_positive"),
    )
    op.create_index(op.f("ix_bid_submissions_tender_id"), "bid_submissions", ["tender_id"], unique=False)
    op.create_index(op.f("ix_bid_submissions_bidder_organization_id"), "bid_submissions", ["bidder_organization_id"], unique=False)
    op.create_index(op.f("ix_bid_submissions_procuring_organization_id"), "bid_submissions", ["procuring_organization_id"], unique=False)
    op.create_index(op.f("ix_bid_submissions_supersedes_submission_id"), "bid_submissions", ["supersedes_submission_id"], unique=False)
    op.create_index(op.f("ix_bid_submissions_status"), "bid_submissions", ["status"], unique=False)

    op.create_table(
        "bidder_documents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("bid_submission_id", sa.UUID(), nullable=False),
        sa.Column("bidder_organization_id", sa.UUID(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False, server_default="application/pdf"),
        sa.Column("document_category", sa.String(length=64), nullable=False, server_default="OTHER"),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="UPLOADED"),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uploaded_by_user_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bid_submission_id"], ["bid_submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bidder_organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bid_submission_id", "sha256_hash", name="uq_bidder_doc_submission_sha256"),
        sa.CheckConstraint("file_size_bytes > 0", name="ck_bidder_doc_size_positive"),
        sa.CheckConstraint("page_count >= 0", name="ck_bidder_doc_pages_non_negative"),
    )
    op.create_index(op.f("ix_bidder_documents_bid_submission_id"), "bidder_documents", ["bid_submission_id"], unique=False)
    op.create_index(op.f("ix_bidder_documents_bidder_organization_id"), "bidder_documents", ["bidder_organization_id"], unique=False)
    op.create_index(op.f("ix_bidder_documents_sha256_hash"), "bidder_documents", ["sha256_hash"], unique=False)
    op.create_index(op.f("ix_bidder_documents_processing_status"), "bidder_documents", ["processing_status"], unique=False)

    op.create_table(
        "bidder_document_pages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("bidder_document_id", sa.UUID(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("extraction_method", sa.String(length=32), nullable=False, server_default="PYMUPDF"),
        sa.Column("extraction_status", sa.String(length=32), nullable=False, server_default="SUCCEEDED"),
        sa.Column("ocr_confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bidder_document_id"], ["bidder_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bidder_document_id", "page_number", name="uq_bidder_doc_page_number"),
        sa.CheckConstraint("page_number >= 1", name="ck_bidder_doc_page_number_positive"),
    )
    op.create_index(op.f("ix_bidder_document_pages_bidder_document_id"), "bidder_document_pages", ["bidder_document_id"], unique=False)

    # Extend tender_processing_jobs safely for bidder document jobs
    op.alter_column("tender_processing_jobs", "tender_document_id", existing_type=sa.UUID(), nullable=True)
    op.add_column("tender_processing_jobs", sa.Column("bid_submission_id", sa.UUID(), nullable=True))
    op.add_column("tender_processing_jobs", sa.Column("bidder_document_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_processing_jobs_bid_submission_id",
        "tender_processing_jobs",
        "bid_submissions",
        ["bid_submission_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_processing_jobs_bidder_document_id",
        "tender_processing_jobs",
        "bidder_documents",
        ["bidder_document_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_tender_processing_jobs_bid_submission_id"), "tender_processing_jobs", ["bid_submission_id"], unique=False)
    op.create_index(op.f("ix_tender_processing_jobs_bidder_document_id"), "tender_processing_jobs", ["bidder_document_id"], unique=False)
    op.create_check_constraint(
        "ck_processing_job_document_target",
        "tender_processing_jobs",
        "(tender_document_id IS NOT NULL) OR (bidder_document_id IS NOT NULL)",
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # bid_submissions: SELECT for bidder or procuring org; WRITE for bidder org only
        op.execute("ALTER TABLE bid_submissions ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE bid_submissions FORCE ROW LEVEL SECURITY;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_select_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_insert_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_update_policy ON bid_submissions;")
        op.execute("DROP POLICY IF EXISTS bid_submissions_delete_policy ON bid_submissions;")
        op.execute(
            f"CREATE POLICY bid_submissions_select_policy ON bid_submissions FOR SELECT USING ("
            f"{SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR} "
            f"OR procuring_organization_id = {TENANT_ORG_EXPR});"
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
        op.execute(
            f"CREATE POLICY bid_submissions_delete_policy ON bid_submissions FOR DELETE "
            f"USING ({SUPER_ADMIN_EXPR} OR bidder_organization_id = {TENANT_ORG_EXPR});"
        )

        # bidder_documents: SELECT for bidder or procuring org; WRITE for bidder org only
        op.execute("ALTER TABLE bidder_documents ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE bidder_documents FORCE ROW LEVEL SECURITY;")
        op.execute("DROP POLICY IF EXISTS bidder_documents_select_policy ON bidder_documents;")
        op.execute("DROP POLICY IF EXISTS bidder_documents_insert_policy ON bidder_documents;")
        op.execute("DROP POLICY IF EXISTS bidder_documents_update_policy ON bidder_documents;")
        op.execute("DROP POLICY IF EXISTS bidder_documents_delete_policy ON bidder_documents;")
        doc_select = (
            f"{SUPER_ADMIN_EXPR} OR EXISTS ("
            f"SELECT 1 FROM bid_submissions bs WHERE bs.id = bidder_documents.bid_submission_id "
            f"AND (bs.bidder_organization_id = {TENANT_ORG_EXPR} OR bs.procuring_organization_id = {TENANT_ORG_EXPR}))"
        )
        doc_write = (
            f"{SUPER_ADMIN_EXPR} OR (bidder_organization_id = {TENANT_ORG_EXPR} AND EXISTS ("
            f"SELECT 1 FROM bid_submissions bs WHERE bs.id = bidder_documents.bid_submission_id "
            f"AND bs.bidder_organization_id = {TENANT_ORG_EXPR}))"
        )
        op.execute(f"CREATE POLICY bidder_documents_select_policy ON bidder_documents FOR SELECT USING ({doc_select});")
        op.execute(f"CREATE POLICY bidder_documents_insert_policy ON bidder_documents FOR INSERT WITH CHECK ({doc_write});")
        op.execute(f"CREATE POLICY bidder_documents_update_policy ON bidder_documents FOR UPDATE USING ({doc_write}) WITH CHECK ({doc_write});")
        op.execute(f"CREATE POLICY bidder_documents_delete_policy ON bidder_documents FOR DELETE USING ({doc_write});")

        # bidder_document_pages: SELECT for bidder or procuring org; WRITE for bidder org only
        op.execute("ALTER TABLE bidder_document_pages ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE bidder_document_pages FORCE ROW LEVEL SECURITY;")
        op.execute("DROP POLICY IF EXISTS bidder_document_pages_select_policy ON bidder_document_pages;")
        op.execute("DROP POLICY IF EXISTS bidder_document_pages_insert_policy ON bidder_document_pages;")
        op.execute("DROP POLICY IF EXISTS bidder_document_pages_update_policy ON bidder_document_pages;")
        op.execute("DROP POLICY IF EXISTS bidder_document_pages_delete_policy ON bidder_document_pages;")
        page_select = (
            f"{SUPER_ADMIN_EXPR} OR EXISTS ("
            f"SELECT 1 FROM bidder_documents bd JOIN bid_submissions bs ON bs.id = bd.bid_submission_id "
            f"WHERE bd.id = bidder_document_pages.bidder_document_id "
            f"AND (bs.bidder_organization_id = {TENANT_ORG_EXPR} OR bs.procuring_organization_id = {TENANT_ORG_EXPR}))"
        )
        page_write = (
            f"{SUPER_ADMIN_EXPR} OR EXISTS ("
            f"SELECT 1 FROM bidder_documents bd JOIN bid_submissions bs ON bs.id = bd.bid_submission_id "
            f"WHERE bd.id = bidder_document_pages.bidder_document_id "
            f"AND bs.bidder_organization_id = {TENANT_ORG_EXPR})"
        )
        op.execute(f"CREATE POLICY bidder_document_pages_select_policy ON bidder_document_pages FOR SELECT USING ({page_select});")
        op.execute(f"CREATE POLICY bidder_document_pages_insert_policy ON bidder_document_pages FOR INSERT WITH CHECK ({page_write});")
        op.execute(f"CREATE POLICY bidder_document_pages_update_policy ON bidder_document_pages FOR UPDATE USING ({page_write}) WITH CHECK ({page_write});")
        op.execute(f"CREATE POLICY bidder_document_pages_delete_policy ON bidder_document_pages FOR DELETE USING ({page_write});")

        # Update tender_processing_jobs RLS to allow bidder org jobs cleanly while preserving TenderLens isolation
        op.execute("DROP POLICY IF EXISTS tenant_isolation_tender_processing_jobs ON tender_processing_jobs;")
        job_policy = (
            f"{SUPER_ADMIN_EXPR} OR "
            f"(bid_submission_id IS NULL AND EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = tender_processing_jobs.tender_id "
            f"AND t.organization_id = {TENANT_ORG_EXPR})) OR "
            f"(bid_submission_id IS NOT NULL AND EXISTS ("
            f"SELECT 1 FROM bid_submissions bs WHERE bs.id = tender_processing_jobs.bid_submission_id "
            f"AND (bs.bidder_organization_id = {TENANT_ORG_EXPR} OR bs.procuring_organization_id = {TENANT_ORG_EXPR})))"
        )
        op.execute(
            f"CREATE POLICY tenant_isolation_tender_processing_jobs ON tender_processing_jobs "
            f"USING ({job_policy}) WITH CHECK ({job_policy});"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS tenant_isolation_tender_processing_jobs ON tender_processing_jobs;")
        tender_only_job_policy = (
            f"{SUPER_ADMIN_EXPR} OR EXISTS ("
            f"SELECT 1 FROM tenders t WHERE t.id = tender_processing_jobs.tender_id "
            f"AND t.organization_id = {TENANT_ORG_EXPR})"
        )
        op.execute(
            f"CREATE POLICY tenant_isolation_tender_processing_jobs ON tender_processing_jobs "
            f"USING ({tender_only_job_policy}) WITH CHECK ({tender_only_job_policy});"
        )
        for tbl in ("bidder_document_pages", "bidder_documents", "bid_submissions"):
            for op_name in ("select", "insert", "update", "delete"):
                op.execute(f"DROP POLICY IF EXISTS {tbl}_{op_name}_policy ON {tbl};")
            op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")

    op.drop_constraint("ck_processing_job_document_target", "tender_processing_jobs", type_="check")
    op.drop_index(op.f("ix_tender_processing_jobs_bidder_document_id"), table_name="tender_processing_jobs")
    op.drop_index(op.f("ix_tender_processing_jobs_bid_submission_id"), table_name="tender_processing_jobs")
    op.drop_constraint("fk_processing_jobs_bidder_document_id", "tender_processing_jobs", type_="foreignkey")
    op.drop_constraint("fk_processing_jobs_bid_submission_id", "tender_processing_jobs", type_="foreignkey")
    op.drop_column("tender_processing_jobs", "bidder_document_id")
    op.drop_column("tender_processing_jobs", "bid_submission_id")
    op.alter_column("tender_processing_jobs", "tender_document_id", existing_type=sa.UUID(), nullable=False)

    op.drop_index(op.f("ix_bidder_document_pages_bidder_document_id"), table_name="bidder_document_pages")
    op.drop_table("bidder_document_pages")

    op.drop_index(op.f("ix_bidder_documents_processing_status"), table_name="bidder_documents")
    op.drop_index(op.f("ix_bidder_documents_sha256_hash"), table_name="bidder_documents")
    op.drop_index(op.f("ix_bidder_documents_bidder_organization_id"), table_name="bidder_documents")
    op.drop_index(op.f("ix_bidder_documents_bid_submission_id"), table_name="bidder_documents")
    op.drop_table("bidder_documents")

    op.drop_index(op.f("ix_bid_submissions_status"), table_name="bid_submissions")
    op.drop_index(op.f("ix_bid_submissions_supersedes_submission_id"), table_name="bid_submissions")
    op.drop_index(op.f("ix_bid_submissions_procuring_organization_id"), table_name="bid_submissions")
    op.drop_index(op.f("ix_bid_submissions_bidder_organization_id"), table_name="bid_submissions")
    op.drop_index(op.f("ix_bid_submissions_tender_id"), table_name="bid_submissions")
    op.drop_table("bid_submissions")
