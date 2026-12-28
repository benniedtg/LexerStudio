import { Suspense } from "react";

import { Viewer } from "@/components/Viewer";

export default function DocumentPage({ params, searchParams }: PageProps<"/documents/[id]">) {
  // The document id is only known at request time, so the viewer waits for it inside Suspense.
  return (
    <Suspense fallback={<p className="p-6 text-sm text-ink-muted">Loading…</p>}>
      <DocumentViewer params={params} searchParams={searchParams} />
    </Suspense>
  );
}

/** The document's latest result, or an older one of its own (`?result=`, from the history). */
async function DocumentViewer({ params, searchParams }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  const { result } = await searchParams;
  if (typeof result !== "string") return <Viewer id={id} />;
  return <Viewer key={result} id={id} pinned={{ parseResultId: result, extractionId: null }} standalone />;
}
