"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  FileText,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Upload,
  XCircle,
} from "lucide-react";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  StatusIndicator,
} from "@/components/ui/WorkspacePrimitives";
import { useAuth } from "@/context/AuthContext";
import {
  ApiError,
  createBidSubmission,
  enqueueBidderDocumentProcessing,
  enqueueBidderEvidenceExtraction,
  enqueueSubmissionMapping,
  fetchBidderDocumentPages,
  fetchBidderJobStatus,
  fetchSubmissionEvidence,
  fetchSubmissionMappings,
  fetchTenderDetail,
  fetchTenderSubmissions,
  uploadBidderDocument,
  withdrawBidSubmission,
} from "@/lib/api-client";
import type {
  BidSubmissionItem,
  BidderDocumentItem,
  BidderDocumentPageItem,
  BidderExtractedEvidenceItem,
  SubmissionMappingsOverview,
  Tender,
  TenderProcessingJob,
} from "@/lib/types";

const BIDDER_DOC_CATEGORIES = [
  "COMPANY_REGISTRATION",
  "GST_CERTIFICATE",
  "PAN_CARD",
  "UDYAM_MSME",
  "FINANCIAL_STATEMENT",
  "TURNOVER_CERTIFICATE",
  "CA_CERTIFICATE",
  "EXPERIENCE_CERTIFICATE",
  "PURCHASE_ORDER",
  "WORK_COMPLETION",
  "TECHNICAL_SPEC_SHEET",
  "OEM_AUTHORIZATION",
  "BANK_SOLVENCY",
  "EMD_PROOF",
  "POWER_OF_ATTORNEY",
  "DECLARATION",
  "OTHER",
] as const;

export default function TenderSubmissionsPage() {
  const params = useParams();
  const tenderId = String(params?.id || "");
  const { user, hasPermission } = useAuth();

  const [tender, setTender] = useState<Tender | null>(null);
  const [submissions, setSubmissions] = useState<BidSubmissionItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docCategory, setDocCategory] = useState<string>("GST_CERTIFICATE");
  const [activeJobs, setActiveJobs] = useState<Record<string, TenderProcessingJob>>({});

  const [inspectDoc, setInspectDoc] = useState<BidderDocumentItem | null>(null);
  const [pages, setPages] = useState<BidderDocumentPageItem[]>([]);
  const [pagesLoading, setPagesLoading] = useState(false);
  const [pagesError, setPagesError] = useState<string | null>(null);
  const [evidences, setEvidences] = useState<BidderExtractedEvidenceItem[]>([]);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);
  const [mappings, setMappings] = useState<SubmissionMappingsOverview | null>(null);
  const [mappingsLoading, setMappingsLoading] = useState(false);
  const [mappingsError, setMappingsError] = useState<string | null>(null);
  const pollTimersRef = useRef<Record<string, ReturnType<typeof setInterval>>>({});

  useEffect(() => {
    const timers = pollTimersRef.current;
    return () => {
      Object.values(timers).forEach((t) => clearInterval(t));
    };
  }, []);

  const loadData = useCallback(async () => {
    if (!tenderId) return;
    setLoading(true);
    setError(null);
    try {
      const [tRes, sRes] = await Promise.all([
        fetchTenderDetail(tenderId),
        fetchTenderSubmissions(tenderId),
      ]);
      setTender(tRes);
      setSubmissions(sRes);
      setSelectedId((prev) =>
        prev && sRes.some((s) => s.id === prev) ? prev : sRes[0]?.id || ""
      );
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Failed to load bid submissions."
      );
    } finally {
      setLoading(false);
    }
  }, [tenderId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const loadEvidence = useCallback(async (submissionId: string) => {
    if (!submissionId) {
      setEvidences([]);
      return;
    }
    setEvidenceLoading(true);
    setEvidenceError(null);
    try {
      const items = await fetchSubmissionEvidence(submissionId);
      setEvidences(items);
    } catch (err) {
      setEvidenceError(
        err instanceof ApiError ? err.detail : "Failed to load extracted evidence."
      );
    } finally {
      setEvidenceLoading(false);
    }
  }, []);

  const loadMappings = useCallback(async (submissionId: string) => {
    if (!submissionId) {
      setMappings(null);
      return;
    }
    setMappingsLoading(true);
    setMappingsError(null);
    try {
      const res = await fetchSubmissionMappings(submissionId);
      setMappings(res);
    } catch (err) {
      setMappingsError(
        err instanceof ApiError ? err.detail : "Failed to load requirement mappings."
      );
    } finally {
      setMappingsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedId) {
      loadEvidence(selectedId);
      loadMappings(selectedId);
    } else {
      setEvidences([]);
      setMappings(null);
    }
  }, [selectedId, loadEvidence, loadMappings]);

  const selectedSubmission = useMemo(
    () => submissions.find((s) => s.id === selectedId) || null,
    [submissions, selectedId]
  );

  const canCreateSubmission = hasPermission("bid_submission:create");
  const isOwningBidder = Boolean(
    selectedSubmission &&
      user?.organization_id &&
      selectedSubmission.bidder_organization_id === user.organization_id
  );
  const canUploadDocs = isOwningBidder && hasPermission("bidder_document:upload");
  const canWithdraw = isOwningBidder && hasPermission("bid_submission:withdraw");

  const activeOwnSubmission = useMemo(
    () =>
      submissions.find(
        (s) =>
          user?.organization_id &&
          s.bidder_organization_id === user.organization_id &&
          s.status !== "WITHDRAWN" &&
          s.status !== "SUPERSEDED"
      ) || null,
    [submissions, user?.organization_id]
  );

  const handleCreateSubmission = async (supersedeId?: string) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const created = await createBidSubmission(
        tenderId,
        supersedeId ? { supersedes_submission_id: supersedeId } : {}
      );
      await loadData();
      setSelectedId(created.id);
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Unable to create bid submission."
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleWithdraw = async () => {
    if (!selectedSubmission) return;
    setActionBusy(true);
    setActionError(null);
    try {
      await withdrawBidSubmission(selectedSubmission.id);
      await loadData();
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Unable to withdraw submission."
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedSubmission || !selectedFile) return;
    setActionBusy(true);
    setActionError(null);
    try {
      await uploadBidderDocument(selectedSubmission.id, selectedFile, docCategory);
      setSelectedFile(null);
      await loadData();
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Failed to upload bidder PDF."
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleProcessDoc = async (doc: BidderDocumentItem) => {
    if (!selectedSubmission) return;
    setActionError(null);
    if (pollTimersRef.current[doc.id]) {
      clearInterval(pollTimersRef.current[doc.id]);
      delete pollTimersRef.current[doc.id];
    }
    try {
      const job = await enqueueBidderDocumentProcessing(selectedSubmission.id, doc.id);
      setActiveJobs((prev) => ({ ...prev, [doc.id]: job }));
      const timer = setInterval(async () => {
        try {
          const latest = await fetchBidderJobStatus(selectedSubmission.id, job.id);
          setActiveJobs((prev) => ({ ...prev, [doc.id]: latest }));
          if (latest.status === "SUCCEEDED" || latest.status === "FAILED") {
            clearInterval(timer);
            delete pollTimersRef.current[doc.id];
            await loadData();
          }
        } catch {
          clearInterval(timer);
          delete pollTimersRef.current[doc.id];
        }
      }, 1500);
      pollTimersRef.current[doc.id] = timer;
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Failed to enqueue page extraction."
      );
    }
  };

  const handleInspectPages = async (doc: BidderDocumentItem) => {
    if (!selectedSubmission) return;
    setInspectDoc(doc);
    setPagesLoading(true);
    setPagesError(null);
    try {
      const res = await fetchBidderDocumentPages(selectedSubmission.id, doc.id);
      setPages(res.items);
    } catch (err) {
      setPagesError(
        err instanceof ApiError ? err.detail : "Failed to load extracted pages."
      );
    } finally {
      setPagesLoading(false);
    }
  };

  const handleRunMapping = async (recalculate = false) => {
    if (!selectedSubmission) return;
    setActionError(null);
    const timerKey = `map:${selectedSubmission.id}`;
    if (pollTimersRef.current[timerKey]) {
      clearInterval(pollTimersRef.current[timerKey]);
      delete pollTimersRef.current[timerKey];
    }
    try {
      const job = await enqueueSubmissionMapping(selectedSubmission.id, recalculate);
      setActiveJobs((prev) => ({ ...prev, [timerKey]: job }));
      const timer = setInterval(async () => {
        try {
          const latest = await fetchBidderJobStatus(selectedSubmission.id, job.id);
          setActiveJobs((prev) => ({ ...prev, [timerKey]: latest }));
          if (latest.status === "SUCCEEDED" || latest.status === "FAILED") {
            clearInterval(timer);
            delete pollTimersRef.current[timerKey];
            await loadMappings(selectedSubmission.id);
          }
        } catch {
          clearInterval(timer);
          delete pollTimersRef.current[timerKey];
        }
      }, 1500);
      pollTimersRef.current[timerKey] = timer;
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Failed to enqueue requirement mapping."
      );
    }
  };

  const handleExtractEvidence = async (doc: BidderDocumentItem) => {
    if (!selectedSubmission) return;
    setActionError(null);
    const timerKey = `ev:${doc.id}`;
    if (pollTimersRef.current[timerKey]) {
      clearInterval(pollTimersRef.current[timerKey]);
      delete pollTimersRef.current[timerKey];
    }
    try {
      const job = await enqueueBidderEvidenceExtraction(selectedSubmission.id, doc.id);
      setActiveJobs((prev) => ({ ...prev, [timerKey]: job }));
      const timer = setInterval(async () => {
        try {
          const latest = await fetchBidderJobStatus(selectedSubmission.id, job.id);
          setActiveJobs((prev) => ({ ...prev, [timerKey]: latest }));
          if (latest.status === "SUCCEEDED" || latest.status === "FAILED") {
            clearInterval(timer);
            delete pollTimersRef.current[timerKey];
            await loadEvidence(selectedSubmission.id);
          }
        } catch {
          clearInterval(timer);
          delete pollTimersRef.current[timerKey];
        }
      }, 1500);
      pollTimersRef.current[timerKey] = timer;
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Failed to enqueue evidence extraction."
      );
    }
  };

  return (
    <div className="max-w-6xl mx-auto p-6 space-y-6">
          <div className="bg-white border border-[#E9EEF5] rounded-2xl p-5 shadow-2xs flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-xs text-[#6B7C93]">
                <Link
                  href={`/tenders/${tenderId}/workspace`}
                  className="inline-flex items-center gap-1 hover:text-[#0F2D5B]"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  <span>Back to TenderLens Workspace</span>
                </Link>
              </div>
              <h1 className="text-xl font-bold text-[#0F2D5B]">
                Bid Submissions — {tender?.title || "Tender"}
              </h1>
              <p className="text-xs text-[#6B7C93]">
                Phase 2.1B Bidder Submission Foundation · Secure PDF Intake &amp; Async Page Extraction
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadData}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#F8FAFC] hover:bg-[#EAF2FA] border border-[#E9EEF5] text-[#101C32] inline-flex items-center gap-1.5"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Refresh</span>
              </button>
              {canCreateSubmission && !activeOwnSubmission && (
                <button
                  type="button"
                  disabled={actionBusy}
                  onClick={() => handleCreateSubmission()}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#0F2D5B] hover:bg-[#163d7a] text-white inline-flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Create Draft Submission</span>
                </button>
              )}
              {canCreateSubmission && activeOwnSubmission && (
                <button
                  type="button"
                  disabled={actionBusy}
                  onClick={() => handleCreateSubmission(activeOwnSubmission.id)}
                  className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1769AA] hover:bg-[#125488] text-white inline-flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>New Version (Supersede v{activeOwnSubmission.submission_version})</span>
                </button>
              )}
            </div>
          </div>

          {loading ? (
            <LoadingState message="Loading bid submissions..." />
          ) : error ? (
            <ErrorState message={error} onRetry={loadData} />
          ) : submissions.length === 0 ? (
            <EmptyState
              title="No bid submissions yet"
              description={
                canCreateSubmission
                  ? "Create a draft submission to begin uploading bidder PDFs."
                  : "No bidder submissions have been created for this tender."
              }
            />
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <div className="bg-white border border-[#E9EEF5] rounded-xl p-4 space-y-2.5">
                <h2 className="text-xs font-bold uppercase tracking-wider text-[#6B7C93]">
                  Submissions ({submissions.length})
                </h2>
                {submissions.map((sub) => (
                  <button
                    key={sub.id}
                    type="button"
                    onClick={() => {
                      setSelectedId(sub.id);
                      setInspectDoc(null);
                      setPages([]);
                    }}
                    className={`w-full text-left p-3 rounded-lg border transition-colors ${
                      sub.id === selectedSubmission?.id
                        ? "border-[#1769AA] bg-[#EAF2FA]/60"
                        : "border-[#E9EEF5] hover:bg-[#F8FAFC]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[#101C32] font-mono">
                        {sub.submission_reference}
                      </span>
                      <StatusIndicator
                        label={sub.status}
                        variant={
                          sub.status === "READY_FOR_ASSESSMENT"
                            ? "green"
                            : sub.status === "PROCESSING_FAILED" || sub.status === "WITHDRAWN"
                            ? "red"
                            : "amber"
                        }
                      />
                    </div>
                    <div className="mt-1 text-[11px] text-[#6B7C93] flex justify-between">
                      <span>Version v{sub.submission_version}</span>
                      <span>{sub.document_count} doc(s)</span>
                    </div>
                  </button>
                ))}
              </div>

              <div className="lg:col-span-2 space-y-5">
                {selectedSubmission && (
                  <>
                    <div className="bg-white border border-[#E9EEF5] rounded-xl p-5 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div>
                          <h2 className="text-sm font-bold text-[#101C32] font-mono">
                            {selectedSubmission.submission_reference} (v{selectedSubmission.submission_version})
                          </h2>
                          <p className="text-xs text-[#6B7C93]">
                            Bidder Org: {selectedSubmission.bidder_organization_id.slice(0, 8)} · Status: {selectedSubmission.status}
                          </p>
                        </div>
                        {canWithdraw &&
                          selectedSubmission.status !== "WITHDRAWN" &&
                          selectedSubmission.status !== "SUPERSEDED" && (
                            <button
                              type="button"
                              disabled={actionBusy}
                              onClick={handleWithdraw}
                              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-red-50 text-red-700 border border-red-200 hover:bg-red-100 inline-flex items-center gap-1.5 disabled:opacity-50"
                            >
                              <XCircle className="w-3.5 h-3.5" />
                              <span>Withdraw Submission</span>
                            </button>
                          )}
                      </div>

                      {actionError && (
                        <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">
                          {actionError}
                        </div>
                      )}

                      {canUploadDocs &&
                        selectedSubmission.status !== "WITHDRAWN" &&
                        selectedSubmission.status !== "SUPERSEDED" && (
                          <form
                            onSubmit={handleUpload}
                            className="p-3.5 rounded-lg bg-[#F8FAFC] border border-[#E9EEF5] flex flex-wrap items-center gap-3"
                          >
                            <select
                              aria-label="Document Category"
                              value={docCategory}
                              onChange={(e) => setDocCategory(e.target.value)}
                              className="px-2.5 py-1.5 rounded-lg border border-[#E9EEF5] bg-white text-xs text-[#101C32]"
                            >
                              {BIDDER_DOC_CATEGORIES.map((cat) => (
                                <option key={cat} value={cat}>
                                  {cat}
                                </option>
                              ))}
                            </select>
                            <input
                              type="file"
                              accept="application/pdf,.pdf"
                              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                              className="text-xs text-[#2B3A55]"
                            />
                            <button
                              type="submit"
                              disabled={actionBusy || !selectedFile}
                              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#0F2D5B] text-white hover:bg-[#163d7a] inline-flex items-center gap-1.5 disabled:opacity-50"
                            >
                              <Upload className="w-3.5 h-3.5" />
                              <span>Upload Bidder PDF</span>
                            </button>
                          </form>
                        )}

                      <div className="space-y-2.5">
                        <h3 className="text-xs font-bold text-[#101C32]">
                          Uploaded Bidder Documents ({selectedSubmission.documents.length})
                        </h3>
                        {selectedSubmission.documents.length === 0 ? (
                          <p className="text-xs text-[#6B7C93]">
                            No documents uploaded to this submission yet.
                          </p>
                        ) : (
                          selectedSubmission.documents.map((doc) => {
                            const job = activeJobs[doc.id];
                            return (
                              <div
                                key={doc.id}
                                className="p-3 rounded-lg border border-[#E9EEF5] flex flex-wrap items-center justify-between gap-3"
                              >
                                <div className="space-y-0.5">
                                  <div className="flex items-center gap-2">
                                    <FileText className="w-4 h-4 text-[#1769AA]" />
                                    <span className="text-xs font-semibold text-[#101C32]">
                                      {doc.original_filename}
                                    </span>
                                    <span className="px-1.5 py-0.5 rounded bg-[#EAF2FA] text-[#1769AA] text-[10px] font-semibold">
                                      {doc.document_category}
                                    </span>
                                    <StatusIndicator
                                      label={job ? `${job.status} (${job.progress_pct}%)` : doc.processing_status}
                                      variant={
                                        doc.processing_status === "READY"
                                          ? "green"
                                          : doc.processing_status === "FAILED"
                                          ? "red"
                                          : "amber"
                                      }
                                    />
                                  </div>
                                  <p className="text-[11px] text-[#6B7C93] font-mono">
                                    SHA-256: {doc.sha256_hash.slice(0, 16)}… · {(doc.file_size_bytes / 1024).toFixed(1)} KB · {doc.page_count} page(s)
                                  </p>
                                  {job?.error_message && (
                                    <p className="text-[11px] text-red-600">{job.error_message}</p>
                                  )}
                                </div>
                                <div className="flex items-center gap-2">
                                  {canUploadDocs && doc.processing_status !== "PROCESSING" && (
                                    <button
                                      type="button"
                                      onClick={() => handleProcessDoc(doc)}
                                      className="px-2.5 py-1 rounded-md text-xs font-semibold bg-[#1769AA] text-white hover:bg-[#125488] inline-flex items-center gap-1"
                                    >
                                      {doc.processing_status === "QUEUED" ? (
                                        <Loader2 className="w-3 h-3 animate-spin" />
                                      ) : (
                                        <Play className="w-3 h-3" />
                                      )}
                                      <span>Process Pages</span>
                                    </button>
                                  )}
                                  {doc.processing_status === "READY" && (
                                    <>
                                      {canUploadDocs && (
                                        <button
                                          type="button"
                                          onClick={() => handleExtractEvidence(doc)}
                                          className="px-2.5 py-1 rounded-md text-xs font-semibold bg-[#0F766E] text-white hover:bg-[#0D5F59] inline-flex items-center gap-1"
                                        >
                                          {activeJobs[`ev:${doc.id}`]?.status === "QUEUED" ||
                                          activeJobs[`ev:${doc.id}`]?.status === "RUNNING" ? (
                                            <Loader2 className="w-3 h-3 animate-spin" />
                                          ) : (
                                            <Play className="w-3 h-3" />
                                          )}
                                          <span>Extract Evidence</span>
                                        </button>
                                      )}
                                      <button
                                        type="button"
                                        onClick={() => handleInspectPages(doc)}
                                        className="px-2.5 py-1 rounded-md text-xs font-semibold bg-[#F8FAFC] border border-[#E9EEF5] text-[#101C32] hover:bg-[#EAF2FA]"
                                      >
                                        Inspect Pages
                                      </button>
                                    </>
                                  )}
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>
                    </div>

                    {inspectDoc && (
                      <div className="bg-white border border-[#E9EEF5] rounded-xl p-5 space-y-3">
                        <h3 className="text-sm font-bold text-[#101C32]">
                          Extracted Pages — {inspectDoc.original_filename}
                        </h3>
                        {pagesLoading ? (
                          <LoadingState message="Loading extracted pages..." />
                        ) : pagesError ? (
                          <ErrorState
                            message={pagesError}
                            onRetry={() => handleInspectPages(inspectDoc)}
                          />
                        ) : pages.length === 0 ? (
                          <p className="text-xs text-[#6B7C93]">No extracted pages found.</p>
                        ) : (
                          <div className="space-y-3 max-h-96 overflow-y-auto">
                            {pages.map((p) => (
                              <div
                                key={p.id}
                                className="p-3 rounded-lg bg-[#F8FAFC] border border-[#E9EEF5] space-y-1"
                              >
                                <div className="flex justify-between text-[11px] font-semibold text-[#1769AA]">
                                  <span>Page {p.page_number}</span>
                                  <span>
                                    {p.extraction_method} · {p.extraction_status}
                                  </span>
                                </div>
                                <pre className="text-xs text-[#2B3A55] whitespace-pre-wrap font-sans">
                                  {p.extracted_text || "(Empty page — no extractable text)"}
                                </pre>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    <div className="bg-white border border-[#E9EEF5] rounded-xl p-5 space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="text-sm font-bold text-[#101C32]">
                          Extracted Evidence Claims ({evidences.length})
                        </h3>
                        <button
                          type="button"
                          onClick={() => loadEvidence(selectedSubmission.id)}
                          className="text-xs font-semibold text-[#1769AA] hover:underline inline-flex items-center gap-1"
                        >
                          <RefreshCw className="w-3 h-3" />
                          <span>Refresh</span>
                        </button>
                      </div>
                      {evidenceLoading ? (
                        <LoadingState message="Loading extracted bidder evidence..." />
                      ) : evidenceError ? (
                        <ErrorState
                          message={evidenceError}
                          onRetry={() => loadEvidence(selectedSubmission.id)}
                        />
                      ) : evidences.length === 0 ? (
                        <p className="text-xs text-[#6B7C93]">
                          No extracted evidence claims yet. Process document pages, then click Extract Evidence.
                        </p>
                      ) : (
                        <div className="space-y-3 max-h-[28rem] overflow-y-auto">
                          {evidences.map((ev) => {
                            const srcDoc = selectedSubmission.documents.find(
                              (d) => d.id === ev.bidder_document_id
                            );
                            return (
                              <div
                                key={ev.id}
                                className="p-3 rounded-lg bg-[#F8FAFC] border border-[#E9EEF5] space-y-1.5"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="px-2 py-0.5 rounded bg-[#EAF2FA] text-[#1769AA] text-[10px] font-bold">
                                      {ev.evidence_type}
                                    </span>
                                    <StatusIndicator
                                      label={ev.extraction_status}
                                      variant={
                                        ev.extraction_status === "EXTRACTED"
                                          ? "green"
                                          : ev.extraction_status === "FAILED" ||
                                            ev.extraction_status === "UNVERIFIED_QUOTE"
                                          ? "red"
                                          : "amber"
                                      }
                                    />
                                    <span className="text-[11px] text-[#6B7C93]">
                                      {ev.source_quote_verified ? "Quote verified" : "Quote unverified"} · Confidence {(ev.confidence * 100).toFixed(0)}%
                                    </span>
                                  </div>
                                  <span className="text-[11px] font-semibold text-[#2B3A55]">
                                    {srcDoc?.original_filename || "Document"} · Page {ev.source_page_number}
                                  </span>
                                </div>
                                <p className="text-xs font-semibold text-[#101C32]">{ev.claim_summary}</p>
                                <blockquote className="text-xs text-[#2B3A55] bg-white border-l-2 border-[#1769AA] pl-2.5 py-1 italic">
                                  “{ev.source_text}”
                                </blockquote>
                                {Object.keys(ev.extracted_value_json || {}).length > 0 && (
                                  <pre className="text-[11px] text-[#4A5A75] bg-white p-2 rounded border border-[#E9EEF5] overflow-x-auto">
                                    {JSON.stringify(ev.extracted_value_json, null, 2)}
                                  </pre>
                                )}
                                {ev.failure_reason && (
                                  <p className="text-[11px] text-amber-700 font-medium">
                                    Note: {ev.failure_reason}
                                  </p>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    <div className="bg-white border border-[#E9EEF5] rounded-xl p-5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-bold text-[#101C32]">
                            Requirement-to-Evidence Mapping
                          </h3>
                          <p className="text-[11px] text-[#6B7C93]">
                            Relevance scores rank candidate evidence only and do not represent compliance determinations.
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          {(canUploadDocs || hasPermission("evaluation:run")) && (
                            <button
                              type="button"
                              onClick={() => handleRunMapping(Boolean(mappings && mappings.groups.length > 0))}
                              className="px-2.5 py-1 rounded-md text-xs font-semibold bg-[#1769AA] text-white hover:bg-[#125488] inline-flex items-center gap-1"
                            >
                              {activeJobs[`map:${selectedSubmission.id}`]?.status === "QUEUED" ||
                              activeJobs[`map:${selectedSubmission.id}`]?.status === "RUNNING" ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Play className="w-3 h-3" />
                              )}
                              <span>{mappings?.groups.length ? "Recalculate Mapping" : "Map Evidence"}</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => loadMappings(selectedSubmission.id)}
                            className="text-xs font-semibold text-[#1769AA] hover:underline inline-flex items-center gap-1"
                          >
                            <RefreshCw className="w-3 h-3" />
                            <span>Refresh</span>
                          </button>
                        </div>
                      </div>

                      {mappingsLoading ? (
                        <LoadingState message="Loading requirement mappings..." />
                      ) : mappingsError ? (
                        <ErrorState
                          message={mappingsError}
                          onRetry={() => loadMappings(selectedSubmission.id)}
                        />
                      ) : !mappings || mappings.total_requirements === 0 ? (
                        <p className="text-xs text-[#6B7C93]">
                          No tender requirements available for mapping yet.
                        </p>
                      ) : (
                        <div className="space-y-3">
                          <div className="flex flex-wrap gap-2 text-[11px]">
                            <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 font-semibold">
                              Matched: {mappings.matched_count}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-700 font-semibold">
                              Potential: {mappings.potential_match_count}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-red-50 text-red-700 font-semibold">
                              Conflicting: {mappings.conflicting_count}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold">
                              Unmatched Reqs: {mappings.unmatched_requirement_count}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold">
                              Unmatched Evidence: {mappings.unmatched_evidence_count}
                            </span>
                            {mappings.semantic_fallback_used && (
                              <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800 font-semibold">
                                Deterministic Keyword Fallback
                              </span>
                            )}
                          </div>

                          <div className="space-y-3 max-h-[30rem] overflow-y-auto">
                            {mappings.groups.map((grp) => (
                              <div
                                key={grp.tender_requirement_id}
                                className="p-3 rounded-lg bg-[#F8FAFC] border border-[#E9EEF5] space-y-2"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-2">
                                    <span className="px-1.5 py-0.5 rounded bg-[#EAF2FA] text-[#1769AA] text-[10px] font-bold">
                                      {grp.requirement_code} · {grp.primary_category}
                                    </span>
                                    <StatusIndicator
                                      label={grp.overall_mapping_status}
                                      variant={
                                        grp.overall_mapping_status === "MATCHED"
                                          ? "green"
                                          : grp.overall_mapping_status === "CONFLICTING" ||
                                            grp.overall_mapping_status === "UNMATCHED"
                                          ? "red"
                                          : "amber"
                                      }
                                    />
                                    {grp.is_stale && (
                                      <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-semibold">
                                        STALE
                                      </span>
                                    )}
                                  </div>
                                </div>
                                <p className="text-xs font-medium text-[#101C32]">
                                  {grp.normalized_statement}
                                </p>

                                {grp.links.length === 0 || grp.overall_mapping_status === "UNMATCHED" ? (
                                  <p className="text-[11px] text-[#6B7C93] italic">
                                    Unmatched requirement — no supporting bidder evidence linked.
                                  </p>
                                ) : (
                                  <div className="space-y-2 pl-2 border-l-2 border-[#CBD5E1]">
                                    {grp.links.map((lnk) => {
                                      const srcDoc = selectedSubmission.documents.find(
                                        (d) => d.id === lnk.source_document_id
                                      );
                                      return (
                                        <div key={lnk.id} className="p-2 rounded bg-white border border-[#E9EEF5] space-y-1">
                                          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                                            <div className="flex flex-wrap items-center gap-1.5">
                                              <span className="font-semibold text-[#101C32]">
                                                {lnk.mapping_status}
                                              </span>
                                              <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-semibold">
                                                {lnk.is_human_confirmed ? "Human Confirmed" : "Automated Suggestion"}
                                              </span>
                                              <span className="text-[#6B7C93]">
                                                Method: {lnk.mapping_method} · Relevance {(lnk.relevance_score * 100).toFixed(0)}%
                                              </span>
                                            </div>
                                            <span className="text-[#2B3A55] font-medium">
                                              {srcDoc?.original_filename || "Document"} · Page {lnk.source_page_number ?? "-"}
                                            </span>
                                          </div>
                                          {lnk.source_quote && (
                                            <blockquote className="text-[11px] text-[#2B3A55] italic">
                                              “{lnk.source_quote}” ({lnk.source_quote_verified ? "Verified quote" : "Unverified"})
                                            </blockquote>
                                          )}
                                          <p className="text-[11px] text-[#4A5A75]">{lnk.matching_rationale}</p>
                                          {lnk.invalidation_reason && (
                                            <p className="text-[11px] text-amber-700 font-medium">
                                              Invalidation: {lnk.invalidation_reason}
                                            </p>
                                          )}
                                        </div>
                                      );
                                    })}
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            </div>
          )}
        </div>
  );
}
