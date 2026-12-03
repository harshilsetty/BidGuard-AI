"use client";

import { Suspense, use } from "react";
import { TenderLensWorkspace } from "@/components/TenderLensWorkspace";
import { LoadingState } from "@/components/ui/WorkspacePrimitives";

export default function TenderWorkspacePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);

  return (
    <Suspense fallback={<LoadingState message="Loading TenderLens Workspace..." />}>
      <TenderLensWorkspace tenderId={id} />
    </Suspense>
  );
}

