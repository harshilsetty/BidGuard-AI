"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  fetchTenderConflicts,
  fetchTenderDetail,
  fetchTenderDocuments,
  fetchTenderLensReviewQueue,
  fetchTenderReadiness,
  fetchTenderRequirements,
  fetchTenderReviewWorkload,
} from "@/lib/api-client";
import { createReadinessController, type ReadinessState } from "@/lib/readiness-state";
import type {
  ReviewQueueItem,
  ReviewWorkloadSummary,
  Tender,
  TenderDocument,
} from "@/lib/types";
import { useAuth } from "@/context/AuthContext";
import { TenderDocumentsPanel } from "@/components/TenderDocumentsPanel";
import { TenderRequirementsPanel } from "@/components/TenderRequirementsPanel";
import { TenderConflictsPanel } from "@/components/TenderConflictsPanel";
import { TenderReviewWorkspace } from "@/components/TenderReviewWorkspace";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  StatusIndicator,
} from "@/components/ui/WorkspacePrimitives";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  Calendar,
  ChevronRight,
  ClipboardCheck,
  FileCheck2,
  FileText,
  GitCompare,
  Layers,
  LayoutDashboard,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";

export type WorkspaceTab =
  | "overview"
  | "readiness"
  | "documents"
  | "requirements"
  | "conflicts"
  | "evidence"
  | "review";

const WORKSPACE_TABS: Array<{
  id: WorkspaceTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "readiness", label: "Readiness", icon: ShieldAlert },
  { id: "documents", label: "Documents & Processing", icon: FileText },
  { id: "requirements", label: "Requirements & Provenance", icon: Layers },
  { id: "conflicts", label: "Conflicts", icon: GitCompare },
  { id: "evidence", label: "Evidence Mappings", icon: FileCheck2 },
  { id: "review", label: "Human Review", icon: ClipboardCheck },
];

function deriveProcessingState(
  tender: Tender | null,
  docs: TenderDocument[],
  workload: ReviewWorkloadSummary | null
): { label: string; variant: "green" | "amber" | "red" | "blue" | "neutral" } {
  const hasFailed =
    tender?.extraction_status === "FAILED" ||
    docs.some((d) => d.processing_status === "FAILED");
  if (hasFailed) return { label: "Failed", variant: "red" };

  const isProcessing =
    tender?.extraction_status === "EXTRACTING" ||
    docs.some((d) =>
      ["QUEUED", "PROCESSING", "RUNNING", "RETRY_WAIT"].includes(d.processing_status)
    );
  if (isProcessing) return { label: "Processing", variant: "amber" };

  if ((workload?.pending_count ?? 0) > 0 || (workload?.needs_clarification_count ?? 0) > 0) {
    return { label: "Requires attention", variant: "amber" };
  }

  if (
    tender?.extraction_status === "READY" ||
    (docs.length > 0 && docs.every((d) => d.processing_status === "READY"))
  ) {
    return { label: "Completed", variant: "green" };
  }

  return { label: "Not started", variant: "neutral" };
}

export function TenderLensWorkspace({ tenderId }: { tenderId: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { organizationName } = useAuth();

  const rawTab = (searchParams.get("tab") || "overview").toLowerCase();
  const activeTab: WorkspaceTab = WORKSPACE_TABS.some((t) => t.id === rawTab)
    ? (rawTab as WorkspaceTab)
    : "overview";

  const [tender, setTender] = useState<Tender | null>(null);
  const [documents, setDocuments] = useState<TenderDocument[]>([]);
  const [reqTotal, setReqTotal] = useState<number>(0);
  const [conflictTotal, setConflictTotal] = useState<number>(0);
  const [workload, setWorkload] = useState<ReviewWorkloadSummary | null>(null);
  const [readinessState, setReadinessState] = useState<ReadinessState>({
    status: "loading",
    data: null,
    error: null,
  });
  const readinessControllerRef = useRef(createReadinessController(fetchTenderReadiness));
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  const [evidenceItems, setEvidenceItems] = useState<ReviewQueueItem[]>([]);
  const [evidenceTotal, setEvidenceTotal] = useState(0);
  const [evidenceStatusFilter, setEvidenceStatusFilter] = useState("ALL");
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);

  const setTab = (tab: WorkspaceTab) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("tab", tab);
    router.replace(`${pathname}?${params.toString()}`, { scroll: false });
  };

  const loadReadiness = useCallback(async () => {
    await readinessControllerRef.current.load(tenderId, setReadinessState);
  }, [tenderId]);

  const loadOverview = useCallback(async () => {
    setOverviewLoading(true);
    setOverviewError(null);
    try {
      const [tenderRes, docsRes, reqsRes, confRes, wlRes] = await Promise.all([
        fetchTenderDetail(tenderId),
        fetchTenderDocuments(tenderId),
        fetchTenderRequirements(tenderId, { limit: 1, offset: 0 }),
        fetchTenderConflicts(tenderId, 1, 0),
        fetchTenderReviewWorkload(tenderId).catch(() => null),
      ]);
      setTender(tenderRes);
      setDocuments(docsRes);
      setReqTotal(reqsRes.total);
      setConflictTotal(confRes.total);
      setWorkload(wlRes);
    } catch (err: any) {
      setOverviewError(err?.message || "Failed to load TenderLens workspace overview.");
    } finally {
      setOverviewLoading(false);
    }
  }, [tenderId]);

  const loadEvidenceTab = useCallback(async () => {
    if (activeTab !== "evidence") return;
    setEvidenceLoading(true);
    setEvidenceError(null);
    try {
      const res = await fetchTenderLensReviewQueue(tenderId, {
        object_type: "EVIDENCE",
        status: evidenceStatusFilter !== "ALL" ? evidenceStatusFilter : undefined,
        limit: 50,
        offset: 0,
      });
      setEvidenceItems(res.items);
      setEvidenceTotal(res.total);
    } catch (err: any) {
      setEvidenceError(err?.message || "Failed to load evidence mappings.");
    } finally {
      setEvidenceLoading(false);
    }
  }, [tenderId, activeTab, evidenceStatusFilter]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    loadReadiness();
  }, [loadReadiness]);

  useEffect(() => {
    const controller = readinessControllerRef.current;
    return () => {
      controller.dispose();
    };
  }, []);

  useEffect(() => {
    loadEvidenceTab();
  }, [loadEvidenceTab]);

  const processingBadge = deriveProcessingState(tender, documents, workload);
  const activeTabMeta = WORKSPACE_TABS.find((t) => t.id === activeTab) || WORKSPACE_TABS[0];

  return (
    <div className="space-y-5">
      {/* Breadcrumb & Header */}
      <div className="bg-white border border-[#E9EEF5] rounded-xl p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <nav aria-label="Breadcrumb" className="flex items-center space-x-1.5 text-xs text-[#6B7C93]">
            <Link href="/" className="hover:text-[#0F2D5B] inline-flex items-center">
              <ArrowLeft className="w-3.5 h-3.5 mr-1" /> Dashboard
            </Link>
            <ChevronRight className="w-3.5 h-3.5" />
            <span className="text-[#101C32] font-medium truncate max-w-[240px]">
              {tender?.title || "Tender"}
            </span>
            <ChevronRight className="w-3.5 h-3.5" />
            <span className="text-[#1769AA] font-semibold">TenderLens · {activeTabMeta.label}</span>
          </nav>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={loadOverview}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#F8FAFC] hover:bg-[#EAF2FA] border border-[#E9EEF5] text-[#101C32] inline-flex items-center space-x-1.5"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh Summary</span>
            </button>
            <Link
              href={`/tenders/${tenderId}/clauses`}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white hover:bg-[#F8FAFC] border border-[#E9EEF5] text-[#2B3A55]"
            >
              Legacy Clauses View
            </Link>
            <Link
              href={`/tenders/${tenderId}/submissions`}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white hover:bg-[#F8FAFC] border border-[#E9EEF5] text-[#0F2D5B]"
            >
              Bid Submissions
            </Link>
            <Link
              href={`/tenders/${tenderId}/bidders`}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#101C32] hover:opacity-90 text-white inline-flex items-center space-x-1"
            >
              <span>Bidders &amp; Evaluation</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>

        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl font-bold text-[#0F2D5B]">
                {tender?.title || "TenderLens Workspace"}
              </h1>
              <StatusIndicator label={processingBadge.label} variant={processingBadge.variant} />
            </div>
            <div className="flex flex-wrap items-center gap-4 text-xs text-[#6B7C93]">
              <span className="font-mono">ID: {tenderId.slice(0, 8)}</span>
              {organizationName && (
                <span className="inline-flex items-center space-x-1">
                  <Building2 className="w-3.5 h-3.5" />
                  <span>{organizationName}</span>
                </span>
              )}
              {tender?.created_at && (
                <span className="inline-flex items-center space-x-1">
                  <Calendar className="w-3.5 h-3.5" />
                  <span>Created {new Date(tender.created_at).toLocaleDateString()}</span>
                </span>
              )}
              {tender?.gem_tender_id && <span>GeM Ref: {tender.gem_tender_id}</span>}
            </div>
          </div>
        </div>

        {/* Unified Tab Navigation */}
        <div
          role="tablist"
          aria-label="TenderLens Workspace Sections"
          className="flex flex-wrap gap-1.5 pt-2 border-t border-[#E9EEF5]"
        >
          {WORKSPACE_TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => setTab(tab.id)}
                className={`px-3 py-2 rounded-lg text-xs font-semibold inline-flex items-center space-x-1.5 transition ${
                  isActive
                    ? "bg-[#101C32] text-white shadow-xs"
                    : "bg-[#F8FAFC] text-[#2B3A55] hover:bg-[#EAF2FA] border border-[#E9EEF5]"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Tab Content */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          {overviewLoading ? (
            <LoadingState message="Loading authoritative tender overview..." />
          ) : overviewError ? (
            <ErrorState message={overviewError} onRetry={loadOverview} />
          ) : (
            <>
              <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl flex items-start space-x-2.5 text-xs text-amber-900">
                <ShieldAlert className="w-4 h-4 text-[#D99A35] flex-shrink-0 mt-0.5" />
                <div>
                  <strong>Decision-Support Governance:</strong> Completing document processing or AI
                  requirement extraction does not constitute procurement approval or bidder eligibility.
                  Authorized human reviewers own every confirmation, conflict resolution, and evidence sign-off.
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <button
                  type="button"
                  onClick={() => setTab("documents")}
                  className="text-left bg-white border border-[#E9EEF5] rounded-xl p-4 hover:border-[#1769AA] transition shadow-2xs"
                >
                  <p className="text-xs text-[#6B7C93] font-medium">Source Documents</p>
                  <p className="text-2xl font-bold text-[#101C32] mt-1">{documents.length}</p>
                  <p className="text-[11px] text-[#2B3A55] mt-1">
                    Ready: {documents.filter((d) => d.processing_status === "READY").length} · Failed:{" "}
                    {documents.filter((d) => d.processing_status === "FAILED").length}
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => setTab("requirements")}
                  className="text-left bg-white border border-[#E9EEF5] rounded-xl p-4 hover:border-[#1769AA] transition shadow-2xs"
                >
                  <p className="text-xs text-[#6B7C93] font-medium">Extracted Requirements</p>
                  <p className="text-2xl font-bold text-[#101C32] mt-1">{reqTotal}</p>
                  <p className="text-[11px] text-[#2B3A55] mt-1">
                    Extraction status: {tender?.extraction_status || "UNKNOWN"}
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => setTab("conflicts")}
                  className="text-left bg-white border border-[#E9EEF5] rounded-xl p-4 hover:border-[#1769AA] transition shadow-2xs"
                >
                  <p className="text-xs text-[#6B7C93] font-medium">Cross-Document Conflicts</p>
                  <p className="text-2xl font-bold text-[#101C32] mt-1">{conflictTotal}</p>
                  <p className="text-[11px] text-[#2B3A55] mt-1">
                    Evidence mappings: {workload?.evidence_count ?? 0}
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => setTab("review")}
                  className="text-left bg-white border border-[#E9EEF5] rounded-xl p-4 hover:border-[#1769AA] transition shadow-2xs"
                >
                  <p className="text-xs text-[#6B7C93] font-medium">Human Review Queue</p>
                  <p className="text-2xl font-bold text-[#101C32] mt-1">
                    {workload?.pending_count ?? 0} pending
                  </p>
                  <p className="text-[11px] text-[#2B3A55] mt-1">
                    Confirmed: {workload?.confirmed_count ?? 0} · Rejected:{" "}
                    {workload?.rejected_count ?? 0} · Unassigned: {workload?.unassigned_count ?? 0}
                  </p>
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {activeTab === "readiness" && (
        <div className="space-y-4">
          {readinessState.status === "loading" ? (
            <LoadingState message="Calculating deterministic Tender Intelligence Readiness..." />
          ) : readinessState.status === "error" || !readinessState.data ? (
            <ErrorState
              message={readinessState.error || "Failed to load tender intelligence readiness."}
              onRetry={loadReadiness}
            />
          ) : (
            (() => {
              const readiness = readinessState.data;
              return (
            <>
              <div className="bg-white border border-[#E9EEF5] rounded-xl p-5 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h2 className="text-sm font-bold text-[#101C32]">{readiness.label}</h2>
                    <StatusIndicator
                      label={readiness.overall_status}
                      variant={
                        readiness.overall_status === "READY_FOR_REVIEW"
                          ? "green"
                          : readiness.overall_status === "BLOCKED"
                          ? "red"
                          : readiness.overall_status === "NOT_STARTED"
                          ? "neutral"
                          : "amber"
                      }
                    />
                  </div>
                  <p className="text-xs text-[#6B7C93] mt-1">
                    Operational workflow assessment only (rules {readiness.rules_version} · assessed{" "}
                    {new Date(readiness.assessed_at).toLocaleString()}). Does not assess bidder
                    eligibility, compliance, or legal approval.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={loadReadiness}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#F8FAFC] hover:bg-[#EAF2FA] border border-[#E9EEF5] text-[#101C32] inline-flex items-center space-x-1.5 self-start"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Recalculate</span>
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[
                  { dim: readiness.extraction_completeness, tab: "documents" as WorkspaceTab },
                  { dim: readiness.requirement_review, tab: "requirements" as WorkspaceTab },
                  { dim: readiness.evidence_coverage, tab: "evidence" as WorkspaceTab },
                  { dim: readiness.conflict_and_milestones, tab: "conflicts" as WorkspaceTab },
                ].map(({ dim, tab }) => (
                  <div
                    key={dim.dimension}
                    className="bg-white border border-[#E9EEF5] rounded-xl p-4 shadow-2xs space-y-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-xs font-bold text-[#101C32]">{dim.label}</h3>
                      <div className="flex items-center gap-2">
                        <span
                          className="text-xs font-mono font-semibold text-[#1769AA]"
                          title={
                            dim.dimension === "EVIDENCE_COVERAGE"
                              ? "Confirmed mappings among currently mapped expectations"
                              : undefined
                          }
                        >
                          {dim.completion_pct !== null
                            ? dim.dimension === "EVIDENCE_COVERAGE"
                              ? `${dim.completion_pct}% mapped confirmed`
                              : `${dim.completion_pct}%`
                            : "N/A"}
                        </span>
                        <StatusIndicator
                          label={dim.status}
                          variant={
                            dim.status === "COMPLETE"
                              ? "green"
                              : dim.status === "BLOCKED"
                              ? "red"
                              : dim.status === "NOT_STARTED" || dim.status === "NOT_APPLICABLE"
                              ? "neutral"
                              : "amber"
                          }
                        />
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-[11px] text-[#2B3A55]">
                      {Object.entries(dim.counts).map(([k, v]) => (
                        <span key={k} className="px-2 py-0.5 rounded bg-[#F8FAFC] border border-[#E9EEF5]">
                          {k.replace(/_/g, " ")}: <strong>{v}</strong>
                        </span>
                      ))}
                    </div>
                    {dim.incomplete_reasons.map((r, i) => (
                      <p key={i} className="text-[11px] text-[#DC3545]">
                        • {r}
                      </p>
                    ))}
                    {dim.warnings.map((w, i) => (
                      <p key={i} className="text-[11px] text-[#D99A35]">
                        ! {w}
                      </p>
                    ))}
                    <button
                      type="button"
                      onClick={() => setTab(tab)}
                      className="text-[11px] font-semibold text-[#1769AA] hover:underline"
                    >
                      Open {tab} →
                    </button>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="bg-white border border-[#E9EEF5] rounded-xl p-4 space-y-2">
                  <h3 className="text-xs font-bold text-[#101C32]">
                    Important Tender Dates ({readiness.important_dates.length})
                  </h3>
                  {readiness.important_dates.length === 0 ? (
                    <p className="text-xs text-[#6B7C93]">NOT_AVAILABLE — no DATE requirements extracted.</p>
                  ) : (
                    <ul className="space-y-1.5 text-xs">
                      {readiness.important_dates.map((d, idx) => (
                        <li key={idx} className="flex flex-wrap justify-between gap-2 border-b border-[#F1F5F9] pb-1">
                          <span>
                            <strong>{d.label}:</strong> {d.extracted_value} ({d.source_document_name} p.
                            {d.source_page_number})
                          </span>
                          <StatusIndicator
                            label={d.verification_status}
                            variant={d.verification_status === "VERIFIED" ? "green" : "amber"}
                          />
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="bg-white border border-[#E9EEF5] rounded-xl p-4 space-y-2">
                  <h3 className="text-xs font-bold text-[#101C32]">
                    Actionable Intelligence Checklist ({readiness.checklist.length})
                  </h3>
                  {readiness.checklist.length === 0 ? (
                    <p className="text-xs text-[#16856B]">No outstanding tender-intelligence actions.</p>
                  ) : (
                    <ul className="space-y-1.5 text-xs">
                      {readiness.checklist.map((item) => (
                        <li key={item.key} className="flex items-center justify-between gap-2">
                          <span className="text-[#2B3A55]">• {item.title}</span>
                          <button
                            type="button"
                            onClick={() => setTab(item.target_tab as WorkspaceTab)}
                            className="px-2 py-0.5 rounded bg-[#EAF2FA] text-[#1769AA] text-[11px] font-semibold hover:opacity-90"
                          >
                            Go to {item.target_tab}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </>
              );
            })()
          )}
        </div>
      )}

      {activeTab === "documents" && <TenderDocumentsPanel tenderId={tenderId} />}

      {activeTab === "requirements" && <TenderRequirementsPanel tenderId={tenderId} />}

      {activeTab === "conflicts" && (
        <div className="space-y-3">
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setTab("requirements")}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-[#E9EEF5] text-[#2B3A55] hover:bg-[#F8FAFC]"
            >
              Inspect Source Requirements
            </button>
            <button
              type="button"
              onClick={() => setTab("review")}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1769AA] text-white hover:opacity-90"
            >
              Review &amp; Resolve in Human Review
            </button>
          </div>
          <TenderConflictsPanel tenderId={tenderId} />
        </div>
      )}

      {activeTab === "evidence" && (
        <section className="bg-white border border-[#E9EEF5] rounded-xl shadow-xs overflow-hidden">
          <div className="px-5 py-4 bg-[#101C32] text-white flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold">
                Expected Bidder Evidence Mappings ({evidenceTotal})
              </h2>
              <p className="text-xs text-[#EAF2FA]/80 mt-0.5">
                A confirmed evidence mapping defines expected documentation—never proof of bidder document authenticity.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={evidenceStatusFilter}
                onChange={(e) => setEvidenceStatusFilter(e.target.value)}
                aria-label="Filter evidence mappings by status"
                className="bg-white text-[#101C32] rounded-lg px-2.5 py-1.5 text-xs"
              >
                <option value="ALL">All Statuses</option>
                <option value="SUGGESTED">AI Suggested</option>
                <option value="NEEDS_REVIEW">Needs Review</option>
                <option value="CONFIRMED">Human Confirmed</option>
                <option value="REJECTED">Human Rejected</option>
              </select>
              <button
                type="button"
                onClick={() => setTab("review")}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1769AA] text-white hover:opacity-90"
              >
                Review in Human Review
              </button>
            </div>
          </div>

          {evidenceLoading ? (
            <div className="p-6">
              <LoadingState message="Loading evidence mappings..." />
            </div>
          ) : evidenceError ? (
            <div className="p-6">
              <ErrorState message={evidenceError} onRetry={loadEvidenceTab} />
            </div>
          ) : evidenceItems.length === 0 ? (
            <div className="p-6">
              <EmptyState
                title="No evidence mappings found"
                description="Generate evidence mappings from the Requirements & Provenance tab or adjust your status filter."
              />
            </div>
          ) : (
            <div className="divide-y divide-[#E9EEF5]">
              {evidenceItems.map((ev) => (
                <div key={ev.object_id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold text-[#101C32]">{ev.title}</span>
                      <StatusIndicator
                        label={ev.status}
                        variant={
                          ev.status === "CONFIRMED"
                            ? "green"
                            : ev.status === "REJECTED"
                            ? "red"
                            : ev.status === "NEEDS_REVIEW"
                            ? "amber"
                            : "blue"
                        }
                      />
                      <span className="text-[11px] text-[#6B7C93]">v{ev.review_version}</span>
                    </div>
                    <p className="text-xs text-[#2B3A55]">{ev.summary}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setTab("review")}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#F8FAFC] hover:bg-[#EAF2FA] border border-[#E9EEF5] text-[#1769AA] self-start sm:self-center"
                  >
                    Open in Review
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {activeTab === "review" && <TenderReviewWorkspace tenderId={tenderId} />}
    </div>
  );
}
