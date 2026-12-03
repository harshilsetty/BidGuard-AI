import type { TenderReadinessResponse } from "./types";

export type ReadinessLoadStatus = "loading" | "success" | "error";

export interface ReadinessState {
  status: ReadinessLoadStatus;
  data: TenderReadinessResponse | null;
  error: string | null;
}

export function classifyReadinessError(err: unknown): string {
  const status =
    typeof err === "object" && err !== null && "status" in err
      ? Number((err as { status?: unknown }).status)
      : NaN;

  if (status === 0) {
    return "Unable to reach the server. Check your network connection and retry.";
  }
  if (status === 401) {
    return "Your session has expired. Please sign in again to view tender readiness.";
  }
  if (status === 403) {
    return "You do not have permission to view tender intelligence readiness.";
  }
  if (status === 404) {
    return "Tender not found or you do not have access to this organization.";
  }
  if (Number.isFinite(status) && status >= 500) {
    return "The readiness service encountered a server error. Please retry.";
  }
  return "Failed to load tender intelligence readiness.";
}

export function createReadinessController(
  fetcher: (tenderId: string) => Promise<TenderReadinessResponse>
) {
  let activeRequestId = 0;
  let disposed = false;

  return {
    async load(
      tenderId: string,
      onState: (state: ReadinessState) => void
    ): Promise<void> {
      const requestId = ++activeRequestId;
      onState({ status: "loading", data: null, error: null });
      try {
        const data = await fetcher(tenderId);
        if (disposed || requestId !== activeRequestId) {
          return;
        }
        onState({ status: "success", data, error: null });
      } catch (err) {
        if (disposed || requestId !== activeRequestId) {
          return;
        }
        onState({
          status: "error",
          data: null,
          error: classifyReadinessError(err),
        });
      }
    },
    dispose(): void {
      disposed = true;
    },
  };
}
