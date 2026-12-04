"""0016_bidder_extracted_evidences

Revision ID: 0016_bidder_extracted_evidences
Revises: 0015_phase2_1b2_remediation
Create Date: 2026-12-05

Phase 2.1C: Adds bidder_extracted_evidences table with composite document/submission FK,
provenance & confidence constraints, and strict dual-tenant FORCE ROW LEVEL SECURITY
(bidder org read/write own, procuring org read-only for own tenders, competitors denied).
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0016_bidder_extracted_evidences"
down_revision: Union[str, None] = "0015_phase2_1b2_remediation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
SUPER_ADMIN_EXPR = "COALESCE(current_setting('app.is_super_admin', true), 'false') = 'true'"


def upgrade() -> None:
    op.create_table(
        "bidder_extracted_evidences",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("bid_submission_id", sa.UUID(), nullable=False),
        sa.Column("bidder_document_id", sa.UUID(), nullable=False),
        sa.Column("bidder_organization_id", sa.UUID(), nullable=False),
        sa.Column("source_page_number", sa.Integer(), nullable=False),
        sa.Column("evidence_type", sa.String(length=64), nullable=False),
        sa.Column("claim_summary", sa.Text(), nullable=False),
        sa.Column("extracted_value_json", sa.JSON(), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("source_quote_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("source_document_sha256", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("extraction_status", sa.String(length=32), nullable=False, server_default="EXTRACTED"),
        sa.Column("extraction_method", sa.String(length=32), nullable=False, server_default="LLM_STRUCTURED"),
        sa.Column("model_provider", sa.String(length=64), nullable=True),
        sa.Column("model_version", sa.String(length=128), nullable=True),
        sa.Column("extraction_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_superseded", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bid_submission_id"], ["bid_submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bidder_document_id"], ["bidder_documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bidder_organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["bidder_document_id", "bid_submission_id"],
            ["bidder_documents.id", "bidder_documents.bid_submission_id"],
            name="fk_bidder_evidence_doc_submission",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("source_page_number >= 1", name="ck_bidder_evidence_page_positive"),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_bidder_evidence_confidence_range"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_bidder_extracted_evidences_bid_submission_id"), "bidder_extracted_evidences", ["bid_submission_id"], unique=False)
    op.create_index(op.f("ix_bidder_extracted_evidences_bidder_document_id"), "bidder_extracted_evidences", ["bidder_document_id"], unique=False)
    op.create_index(op.f("ix_bidder_extracted_evidences_bidder_organization_id"), "bidder_extracted_evidences", ["bidder_organization_id"], unique=False)
    op.create_index(op.f("ix_bidder_extracted_evidences_evidence_type"), "bidder_extracted_evidences", ["evidence_type"], unique=False)
    op.create_index(op.f("ix_bidder_extracted_evidences_extraction_status"), "bidder_extracted_evidences", ["extraction_status"], unique=False)
    op.create_index(op.f("ix_bidder_extracted_evidences_is_superseded"), "bidder_extracted_evidences", ["is_superseded"], unique=False)

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE bidder_extracted_evidences ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE bidder_extracted_evidences FORCE ROW LEVEL SECURITY;")

        select_policy = (
            f"{SUPER_ADMIN_EXPR} OR "
            f"bidder_organization_id = {TENANT_ORG_EXPR} OR "
            f"EXISTS ("
            f"SELECT 1 FROM bid_submissions bs JOIN tenders t ON t.id = bs.tender_id "
            f"WHERE bs.id = bidder_extracted_evidences.bid_submission_id AND t.organization_id = {TENANT_ORG_EXPR}"
            f")"
        )
        write_policy = (
            f"{SUPER_ADMIN_EXPR} OR ("
            f"bidder_organization_id = {TENANT_ORG_EXPR} AND EXISTS ("
            f"SELECT 1 FROM bid_submissions bs WHERE bs.id = bidder_extracted_evidences.bid_submission_id "
            f"AND bs.bidder_organization_id = {TENANT_ORG_EXPR}))"
        )
        op.execute(f"CREATE POLICY bidder_extracted_evidences_select_policy ON bidder_extracted_evidences FOR SELECT USING ({select_policy});")
        op.execute(f"CREATE POLICY bidder_extracted_evidences_insert_policy ON bidder_extracted_evidences FOR INSERT WITH CHECK ({write_policy});")
        op.execute(f"CREATE POLICY bidder_extracted_evidences_update_policy ON bidder_extracted_evidences FOR UPDATE USING ({write_policy}) WITH CHECK ({write_policy});")
        op.execute(f"CREATE POLICY bidder_extracted_evidences_delete_policy ON bidder_extracted_evidences FOR DELETE USING ({write_policy});")
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bidguard_app') THEN "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON bidder_extracted_evidences TO bidguard_app; "
            "END IF; END $$;"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for p in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS bidder_extracted_evidences_{p}_policy ON bidder_extracted_evidences;")
        op.execute("ALTER TABLE bidder_extracted_evidences NO FORCE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE bidder_extracted_evidences DISABLE ROW LEVEL SECURITY;")

    op.drop_index(op.f("ix_bidder_extracted_evidences_is_superseded"), table_name="bidder_extracted_evidences")
    op.drop_index(op.f("ix_bidder_extracted_evidences_extraction_status"), table_name="bidder_extracted_evidences")
    op.drop_index(op.f("ix_bidder_extracted_evidences_evidence_type"), table_name="bidder_extracted_evidences")
    op.drop_index(op.f("ix_bidder_extracted_evidences_bidder_organization_id"), table_name="bidder_extracted_evidences")
    op.drop_index(op.f("ix_bidder_extracted_evidences_bidder_document_id"), table_name="bidder_extracted_evidences")
    op.drop_index(op.f("ix_bidder_extracted_evidences_bid_submission_id"), table_name="bidder_extracted_evidences")
    op.drop_table("bidder_extracted_evidences")
