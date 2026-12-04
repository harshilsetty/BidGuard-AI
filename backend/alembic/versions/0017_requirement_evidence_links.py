"""0017_requirement_evidence_links

Revision ID: 0017_requirement_evidence_links
Revises: 0016_bidder_extracted_evidences
Create Date: 2026-12-05

Phase 2.1D: Adds requirement_evidence_links table with partial unique active-link indexes,
status/method/score constraints, and strict dual-tenant FORCE ROW LEVEL SECURITY.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0017_requirement_evidence_links"
down_revision: Union[str, None] = "0016_bidder_extracted_evidences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_ORG_EXPR = "NULLIF(current_setting('app.current_org_id', true), '')::uuid"
SUPER_ADMIN_EXPR = "COALESCE(current_setting('app.is_super_admin', true), 'false') = 'true'"


def upgrade() -> None:
    op.create_table(
        "requirement_evidence_links",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("bid_submission_id", sa.UUID(), nullable=False),
        sa.Column("tender_requirement_id", sa.UUID(), nullable=False),
        sa.Column("bidder_extracted_evidence_id", sa.UUID(), nullable=True),
        sa.Column("bidder_organization_id", sa.UUID(), nullable=False),
        sa.Column("mapping_method", sa.String(length=24), nullable=False, server_default="KEYWORD"),
        sa.Column("relevance_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("mapping_status", sa.String(length=24), nullable=False, server_default="UNMATCHED"),
        sa.Column("is_human_confirmed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("matching_rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_document_id", sa.UUID(), nullable=True),
        sa.Column("source_page_number", sa.Integer(), nullable=True),
        sa.Column("source_quote", sa.Text(), nullable=True),
        sa.Column("source_quote_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("requirement_updated_at_snapshot", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mapping_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_superseded", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_stale", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("invalidation_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bid_submission_id"], ["bid_submissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_requirement_id"], ["tender_requirements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bidder_extracted_evidence_id"], ["bidder_extracted_evidences.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bidder_organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_document_id"], ["bidder_documents.id"], ondelete="SET NULL"),
        sa.CheckConstraint("relevance_score >= 0.0 AND relevance_score <= 1.0", name="ck_req_ev_link_score_range"),
        sa.CheckConstraint("source_page_number IS NULL OR source_page_number >= 1", name="ck_req_ev_link_page_positive"),
        sa.CheckConstraint("mapping_method IN ('SEMANTIC', 'KEYWORD', 'MANUAL')", name="ck_req_ev_link_method"),
        sa.CheckConstraint(
            "mapping_status IN ('MATCHED', 'POTENTIAL_MATCH', 'UNMATCHED', 'NEEDS_REVIEW', 'CONFLICTING')",
            name="ck_req_ev_link_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_requirement_evidence_links_bid_submission_id"), "requirement_evidence_links", ["bid_submission_id"], unique=False)
    op.create_index(op.f("ix_requirement_evidence_links_tender_requirement_id"), "requirement_evidence_links", ["tender_requirement_id"], unique=False)
    op.create_index(op.f("ix_requirement_evidence_links_bidder_extracted_evidence_id"), "requirement_evidence_links", ["bidder_extracted_evidence_id"], unique=False)
    op.create_index(op.f("ix_requirement_evidence_links_bidder_organization_id"), "requirement_evidence_links", ["bidder_organization_id"], unique=False)
    op.create_index(op.f("ix_requirement_evidence_links_mapping_status"), "requirement_evidence_links", ["mapping_status"], unique=False)
    op.create_index(op.f("ix_requirement_evidence_links_is_superseded"), "requirement_evidence_links", ["is_superseded"], unique=False)
    op.create_index(op.f("ix_requirement_evidence_links_is_stale"), "requirement_evidence_links", ["is_stale"], unique=False)
    op.create_index(
        "uq_req_ev_link_active",
        "requirement_evidence_links",
        ["bid_submission_id", "tender_requirement_id", "bidder_extracted_evidence_id"],
        unique=True,
        postgresql_where=sa.text("is_superseded = false AND bidder_extracted_evidence_id IS NOT NULL"),
    )
    op.create_index(
        "uq_req_ev_link_active_unmatched",
        "requirement_evidence_links",
        ["bid_submission_id", "tender_requirement_id"],
        unique=True,
        postgresql_where=sa.text("is_superseded = false AND bidder_extracted_evidence_id IS NULL"),
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE requirement_evidence_links ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE requirement_evidence_links FORCE ROW LEVEL SECURITY;")

        tenant_access = (
            f"{SUPER_ADMIN_EXPR} OR "
            f"bidder_organization_id = {TENANT_ORG_EXPR} OR "
            f"EXISTS ("
            f"SELECT 1 FROM bid_submissions bs JOIN tenders t ON t.id = bs.tender_id "
            f"WHERE bs.id = requirement_evidence_links.bid_submission_id AND t.organization_id = {TENANT_ORG_EXPR}"
            f")"
        )
        op.execute(f"CREATE POLICY requirement_evidence_links_select_policy ON requirement_evidence_links FOR SELECT USING ({tenant_access});")
        op.execute(f"CREATE POLICY requirement_evidence_links_insert_policy ON requirement_evidence_links FOR INSERT WITH CHECK ({tenant_access});")
        op.execute(f"CREATE POLICY requirement_evidence_links_update_policy ON requirement_evidence_links FOR UPDATE USING ({tenant_access}) WITH CHECK ({tenant_access});")
        op.execute(f"CREATE POLICY requirement_evidence_links_delete_policy ON requirement_evidence_links FOR DELETE USING ({tenant_access});")
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bidguard_app') THEN "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON requirement_evidence_links TO bidguard_app; "
            "END IF; END $$;"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for p in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS requirement_evidence_links_{p}_policy ON requirement_evidence_links;")
        op.execute("ALTER TABLE requirement_evidence_links NO FORCE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE requirement_evidence_links DISABLE ROW LEVEL SECURITY;")

    op.drop_index("uq_req_ev_link_active_unmatched", table_name="requirement_evidence_links")
    op.drop_index("uq_req_ev_link_active", table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_is_stale"), table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_is_superseded"), table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_mapping_status"), table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_bidder_organization_id"), table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_bidder_extracted_evidence_id"), table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_tender_requirement_id"), table_name="requirement_evidence_links")
    op.drop_index(op.f("ix_requirement_evidence_links_bid_submission_id"), table_name="requirement_evidence_links")
    op.drop_table("requirement_evidence_links")
